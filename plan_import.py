"""Turn a conversion plan CSV (one row per video) into automatic merge plans and saved schedules.

The CSV comes from the folder analysis: batch, category, lecture, source path, minutes,
resolution, output folder. Source and output paths can be remapped per computer, for example
``H:\\`` on Windows becomes ``/Volumes/H/`` on a Mac that reads the shared drive.

Clear continuations (same lecture, back to back, past midnight) are saved as approved merge
groups. Anything doubtful is saved unapproved and waits for a person. Nothing is converted
until a schedule is started.
"""
import csv
import os
import unicodedata
from collections import OrderedDict
from pathlib import Path

import pathfit
from merge_planner import plan_merges

DEVICE_OPTIONS = {
    'pc': dict(encoder='hevc_cq_nvenc', crf=32, preset='p5', strategy='manual'),
    'mac': dict(encoder='hevc_quality_videotoolbox', crf=55, strategy='manual'),
}


def load_rows(csv_path):
    path = Path(csv_path).expanduser()
    if path.suffix.lower() != '.csv' or not path.is_file():
        raise ValueError('변환 계획 CSV 파일을 지정하세요.')
    with open(path, encoding='utf-8-sig', newline='') as handle:
        rows = list(csv.DictReader(handle))
    need = {'배치', '카테고리', '강의', '원본경로', '길이(분)', '해상도', '출력폴더'}
    if not rows or need - set(rows[0]):
        raise ValueError('변환 계획 CSV 형식이 아닙니다. (배치, 강의, 원본경로, 길이(분), 해상도, 출력폴더 열이 필요합니다.)')
    return rows


def map_path(value, pairs):
    for source, target in pairs or []:
        if str(value).lower().startswith(str(source).lower()):
            rest = str(value)[len(source):]
            if '/' in target and '\\' not in target:
                rest = rest.replace('\\', '/')
                target = target.rstrip('/') + '/'
                rest = rest.lstrip('/')
            return target + rest
    return value


def fit_unicode(path):
    """Use the spelling the file system actually accepts for Korean names.

    A Windows share mounted on a Mac can open names only in decomposed (NFD) form while the CSV
    holds composed (NFC) text, so the same file appears missing. Only an existing alternative
    replaces the path; unknown or not-yet-created paths are returned unchanged.
    """
    fitted = str(pathfit.fit_existing(path))
    return fitted if fitted != str(Path(path)) else path


# Sources at or below this video bitrate (kbit/s, 1920x1080 at 30 fps, scaled by pixel count) are not
# re-encoded: a quality-targeted encode would make them larger, as the first real test showed
# (two 1 Mbit/s files grew by 17%). They are copied, or merged without re-encoding.
LOW_BITRATE_KBPS_1080P = 1300
COPY_ENCODER = {'pc': 'hevc_nvenc', 'mac': 'hevc_videotoolbox'}


def is_low_bitrate(size_bytes, seconds, width, height):
    """True when the file is already small. Unknown size or duration is never treated as small."""
    if not size_bytes or not seconds or seconds <= 0:
        return False
    limit = max(350, min(1600, LOW_BITRATE_KBPS_1080P * (width or 1920) * (height or 1080) / (1920 * 1080)))
    return size_bytes * 8 / seconds / 1000 <= limit


def _size(text):
    try:
        w, h = str(text).lower().split('x')
        w, h = int(w), int(h)
        return (w, h) if w and h else (None, None)
    except ValueError:
        return None, None


DRIVE_PRIORITY = 'EFHIJK'
SKIP_NAMES = ('.ds_store', 'thumbs.db', 'desktop.ini')


def is_junk(path):
    """macOS resource forks (``._name``) and folder metadata are not videos; converting them only fails."""
    name = Path(str(path).replace('\\', '/')).name.lower()
    return name.startswith('._') or name in SKIP_NAMES


def _drive_rank(path):
    letter = str(path)[:1].upper()
    return DRIVE_PRIORITY.index(letter) if str(path)[1:2] == ':' and letter in DRIVE_PRIORITY else len(DRIVE_PRIORITY)


def dedupe_copies(rows, key_path):
    """Keep one row per file name for rows that share an output folder (the same recording copied to several drives).

    The copy on the earliest drive in DRIVE_PRIORITY wins. Returns (kept rows, dropped rows).
    """
    best = OrderedDict()
    for row in rows:
        name = Path(str(key_path(row)).replace('\\', '/')).name.casefold()
        old = best.get(name)
        if old is None or _drive_rank(key_path(row)) < _drive_rank(key_path(old)):
            best[name] = row
    kept_ids = {id(r) for r in best.values()}
    return [r for r in rows if id(r) in kept_ids], [r for r in rows if id(r) not in kept_ids]


def build(rows, batches=None, path_map=None, config=None):
    """Return {'clusters': [...], 'summary': {...}} without touching any file."""
    pathfit.clear_cache()
    wanted = {int(b) for b in batches} if batches else None
    by_lecture = OrderedDict()
    for row in rows:
        batch = int(row['배치'])
        if wanted is not None and batch not in wanted:
            continue
        if is_junk(row['원본경로']):
            continue
        out = map_path(row['출력폴더'], path_map)
        if path_map:
            out = fit_unicode(out)
        by_lecture.setdefault((batch, out), dict(category=row['카테고리'], lecture=row['강의'], rows=[]))['rows'].append(row)
    clusters = []
    for (batch, out), group in by_lecture.items():
        group['rows'], _ = dedupe_copies(group['rows'], lambda r: r['원본경로'])
        items = []
        low_of = {}
        for row in group['rows']:
            width, height = _size(row['해상도'])
            try:
                minutes = float(row['길이(분)'] or 0)
            except ValueError:
                minutes = 0.0
            source = (fit_unicode if path_map else str)(map_path(row['원본경로'], path_map))
            try:
                size = float(row.get('크기MB') or 0) * 1048576
            except ValueError:
                size = 0.0
            low_of[source] = is_low_bitrate(size, minutes * 60, width, height)
            items.append(dict(path=source, duration=minutes * 60, width=width, height=height))
        for c in plan_merges(items, config):
            file_low = {f: low_of.get(f, False) for f in c['files']}
            clusters.append(dict(c, batch=batch, category=group['category'], lecture=group['lecture'], output=out,
                                 file_low=file_low, low=bool(file_low) and all(file_low.values())))
    return {'clusters': clusters, 'summary': summarize(clusters)}


def decide(plan, decisions):
    """Apply the person's checkbox choices. decisions: {cluster key: 'merge' | 'split'}.

    'split' turns a planned merge into separate files; 'merge' approves a cluster that was
    left for review. Unknown keys are ignored; unlisted clusters keep the automatic result.
    """
    decisions = decisions or {}
    clusters = []
    for c in plan['clusters']:
        choice = decisions.get(c['key'])
        if choice == 'split' and c['merge']:
            for path in c['files']:
                clusters.append(dict(c, key=c['key'] + ':' + str(abs(hash(path)) % 10**6), files=[path], merge=False, status='single', reasons=[],
                                     file_low={path: c.get('file_low', {}).get(path, False)}, low=c.get('file_low', {}).get(path, False),
                                     review_reasons=[], text='사용자가 병합 해제', gaps_min=[], midnight=False))
            continue
        if choice == 'merge' and c['status'] == 'review':
            c = dict(c, status='auto', text=(c['text'] + ' · 사용자가 병합 승인').strip(' ·'))
        clusters.append(c)
    return {'clusters': clusters, 'summary': summarize(clusters)}


def summarize(clusters):
    return dict(files=sum(len(c['files']) for c in clusters), outputs=len(clusters),
                auto_merges=sum(1 for c in clusters if c['status'] == 'auto'),
                review_merges=sum(1 for c in clusters if c['status'] == 'review'),
                singles=sum(1 for c in clusters if c['status'] == 'single'),
                midnight=sum(1 for c in clusters if c['midnight']),
                merged_files=sum(len(c['files']) for c in clusters if c['merge']),
                low_copy=sum(1 for c in clusters if c.get('low')))


def public(plan, limit=3000):
    """JSON friendly view for the browser; review items first."""
    def row(c):
        return dict(key=c['key'], batch=c['batch'], category=c['category'], lecture=c['lecture'], status=c['status'], files=len(c['files']),
                    names=[Path(p.replace('\\', '/')).name for p in c['files']][:8], hours=c['hours'], low=c.get('low', False),
                    text=(c['text'] + (' · 이미 작은 파일: 재인코딩 없이 복사' if c.get('low') else '')).strip(' ·'),
                    start=c['start'].isoformat(sep=' ', timespec='minutes') if c['start'] else None,
                    end=c['end'].isoformat(sep=' ', timespec='minutes') if c['end'] else None, midnight=c['midnight'])
    review = [row(c) for c in plan['clusters'] if c['status'] == 'review']
    auto = [row(c) for c in plan['clusters'] if c['status'] == 'auto']
    return dict(summary=plan['summary'], review=review[:limit], auto=auto[:limit], truncated=len(review) > limit or len(auto) > limit)


def apply(scheduler, plan, device='pc', audio_mode='mono', options=None, run_now=False, tail_policy='auto'):
    """Save library groups and one manual schedule per batch. Returns what was created."""
    if device not in DEVICE_OPTIONS:
        raise ValueError('장비는 pc 또는 mac으로 지정하세요.')
    opts = dict(DEVICE_OPTIONS[device], audio_mode=audio_mode, **(options or {}))
    copy_opts = dict(encoder=COPY_ENCODER[device], strategy='copy', audio_mode='preserve')   # keeps original streams
    per_batch = OrderedDict()
    singles = OrderedDict()
    for c in plan['clusters']:
        if c['status'] == 'single':
            singles.setdefault((c['batch'], c['output'], bool(c.get('low'))), []).append(c)
        else:
            per_batch.setdefault(c['batch'], []).append(('merge', c))
    for (batch, out, low), items in singles.items():
        per_batch.setdefault(batch, []).append(('single', (out, items, low)))
    created = dict(schedules=[], groups=0, approved_merges=0, review_merges=0, single_files=0, copied_groups=0, skipped_registered=0)
    registered = registered_paths(scheduler)
    for batch in list(per_batch):
        kept = []
        for kind, payload in per_batch[batch]:
            files = payload['files'] if kind == 'merge' else [p for item in payload[1] for p in item['files']]
            if any(_norm(f) in registered for f in files):
                created['skipped_registered'] += len(files)      # a file is registered once; a person resolves partial overlaps
                continue
            kept.append((kind, payload))
        if kept:
            per_batch[batch] = kept
        else:
            del per_batch[batch]
    made_groups, made_schedules = [], []
    try:
        _apply_batches(scheduler, per_batch, created, opts, copy_opts, tail_policy, run_now, made_groups, made_schedules)
    except Exception:
        for sid in made_schedules:
            try:
                scheduler.action('remove', sid=sid)
            except Exception:
                pass
        for gid in made_groups:
            try:
                scheduler.library.remove(gid)
            except Exception:
                pass
        raise
    return created


def registered_paths(scheduler):
    """Paths of every library group that a schedule still references (these must not be registered twice)."""
    used = {gid for s in scheduler.data.get('schedules', []) for gid in s.get('group_ids', [])}
    return {_norm(r['path']) for g in scheduler.data.get('library', []) if g['id'] in used for r in g['files']}


def _norm(path):
    return unicodedata.normalize('NFC', str(path)).replace('/', '\\').lower()


def _apply_batches(scheduler, per_batch, created, opts, copy_opts, tail_policy, run_now, made_groups, made_schedules):
    for batch in sorted(per_batch):
        ids, outputs = [], []
        for kind, payload in per_batch[batch]:
            if kind == 'merge':
                c = payload
                label = c['start'].strftime('%Y-%m-%d') if c['start'] else 'merge'
                group = scheduler.library.save(name=f"{c['lecture']} · {label} 병합 {len(c['files'])}개" + (' · 복사' if c.get('low') else ''), files=c['files'], merge=True,
                                               approved=c['status'] == 'auto', options=copy_opts if c.get('low') else opts, output=c['output'], tail_policy=tail_policy)
                created['copied_groups'] += 1 if c.get('low') else 0
                created['approved_merges' if c['status'] == 'auto' else 'review_merges'] += 1
                outputs.append(c['output'])
            else:
                out, items, low = payload
                files = [p for item in items for p in item['files']]
                group = scheduler.library.save(name=f"{items[0]['lecture']} · 개별 {len(files)}개" + (' · 복사' if low else ''), files=files, merge=False,
                                               approved=False, options=copy_opts if low else opts, output=out, tail_policy=tail_policy)
                created['copied_groups'] += 1 if low else 0
                created['single_files'] += len(files)
                outputs.append(out)
            ids.append(group['id'])
            made_groups.append(group['id'])
            created['groups'] += 1
        root = os.path.commonpath([str(Path(o)) for o in outputs]) if outputs else ''
        # Group options are complete; schedule-level options are merged underneath them, so keeping
        # opts here would leak a CQ/q:v value into copy groups (hevc_videotoolbox rejects crf 55).
        schedule = scheduler.create(name=f'배치 {batch}', group_ids=ids, output=root, options={}, mode='manual',
                                    preserve_tree=False, run_now=run_now is True, tail_policy=tail_policy)
        made_schedules.append(schedule['id'])
        created['schedules'].append(schedule['id'])
