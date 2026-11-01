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
    try:
        if os.path.exists(path):
            return path
        for form in ('NFD', 'NFC'):
            alt = unicodedata.normalize(form, path)
            if alt != path and os.path.exists(alt):
                return alt
    except (OSError, ValueError):
        pass
    return path


def _size(text):
    try:
        w, h = str(text).lower().split('x')
        w, h = int(w), int(h)
        return (w, h) if w and h else (None, None)
    except ValueError:
        return None, None


def build(rows, batches=None, path_map=None, config=None):
    """Return {'clusters': [...], 'summary': {...}} without touching any file."""
    wanted = {int(b) for b in batches} if batches else None
    by_lecture = OrderedDict()
    for row in rows:
        batch = int(row['배치'])
        if wanted is not None and batch not in wanted:
            continue
        out = map_path(row['출력폴더'], path_map)
        if path_map:
            out = fit_unicode(out)
        by_lecture.setdefault((batch, out), dict(category=row['카테고리'], lecture=row['강의'], rows=[]))['rows'].append(row)
    clusters = []
    for (batch, out), group in by_lecture.items():
        items = []
        for row in group['rows']:
            width, height = _size(row['해상도'])
            try:
                minutes = float(row['길이(분)'] or 0)
            except ValueError:
                minutes = 0.0
            items.append(dict(path=(fit_unicode if path_map else str)(map_path(row['원본경로'], path_map)), duration=minutes * 60, width=width, height=height))
        for c in plan_merges(items, config):
            clusters.append(dict(c, batch=batch, category=group['category'], lecture=group['lecture'], output=out))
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
                merged_files=sum(len(c['files']) for c in clusters if c['merge']))


def public(plan, limit=3000):
    """JSON friendly view for the browser; review items first."""
    def row(c):
        return dict(key=c['key'], batch=c['batch'], category=c['category'], lecture=c['lecture'], status=c['status'], files=len(c['files']),
                    names=[Path(p.replace('\\', '/')).name for p in c['files']][:8], text=c['text'], hours=c['hours'],
                    start=c['start'].isoformat(sep=' ', timespec='minutes') if c['start'] else None,
                    end=c['end'].isoformat(sep=' ', timespec='minutes') if c['end'] else None, midnight=c['midnight'])
    review = [row(c) for c in plan['clusters'] if c['status'] == 'review']
    auto = [row(c) for c in plan['clusters'] if c['status'] == 'auto']
    return dict(summary=plan['summary'], review=review[:limit], auto=auto[:limit], truncated=len(review) > limit or len(auto) > limit)


def apply(scheduler, plan, device='pc', audio_mode='mono', options=None):
    """Save library groups and one manual schedule per batch. Returns what was created."""
    if device not in DEVICE_OPTIONS:
        raise ValueError('장비는 pc 또는 mac으로 지정하세요.')
    opts = dict(DEVICE_OPTIONS[device], audio_mode=audio_mode, **(options or {}))
    per_batch = OrderedDict()
    singles = OrderedDict()
    for c in plan['clusters']:
        if c['status'] == 'single':
            singles.setdefault((c['batch'], c['output']), []).append(c)
        else:
            per_batch.setdefault(c['batch'], []).append(('merge', c))
    for (batch, out), items in singles.items():
        per_batch.setdefault(batch, []).append(('single', (out, items)))
    created = dict(schedules=[], groups=0, approved_merges=0, review_merges=0, single_files=0)
    for batch in sorted(per_batch):
        ids, outputs = [], []
        for kind, payload in per_batch[batch]:
            if kind == 'merge':
                c = payload
                label = c['start'].strftime('%Y-%m-%d') if c['start'] else 'merge'
                group = scheduler.library.save(name=f"{c['lecture']} · {label} 병합 {len(c['files'])}개", files=c['files'], merge=True,
                                               approved=c['status'] == 'auto', options=opts, output=c['output'])
                created['approved_merges' if c['status'] == 'auto' else 'review_merges'] += 1
                outputs.append(c['output'])
            else:
                out, items = payload
                files = [p for item in items for p in item['files']]
                group = scheduler.library.save(name=f"{items[0]['lecture']} · 개별 {len(files)}개", files=files, merge=False,
                                               approved=False, options=opts, output=out)
                created['single_files'] += len(files)
                outputs.append(out)
            ids.append(group['id'])
            created['groups'] += 1
        root = os.path.commonpath([str(Path(o)) for o in outputs]) if outputs else ''
        schedule = scheduler.create(name=f'배치 {batch}', group_ids=ids, output=root, options=opts, mode='manual',
                                    preserve_tree=False)
        created['schedules'].append(schedule['id'])
    return created
