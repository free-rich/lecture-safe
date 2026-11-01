"""Automatic merge planning for split lecture recordings.

Pure functions, no I/O. A file's start time comes from the date and time written in its
name (OBS style ``2022-12-18 20-36-53``). Its end time is the start plus the real source
duration, so a recording that continues past midnight is recognised as the same lecture.

Result per cluster:
  single  - one file, converted on its own
  auto    - clear continuation of the same lecture, merge is planned without asking
  review  - possible continuation that needs a person (overlap, long gap, different
            format, no time of day, very long result)
Originals are never touched; the merged result is still fully decoded and checked.
"""
import hashlib
import re
from datetime import datetime, timedelta
from pathlib import Path

NAME_TIME = re.compile(r'(?<!\d)(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})(?:[ T_-]+(\d{2})[-_.:]?(\d{2})(?:[-_.:]?(\d{2}))?)?(?!\d)')

DEFAULTS = {
    'contiguous_gap_min': 15,    # next file starts at most this long after the previous one ended
    'overlap_tolerance_min': 3,  # next file starts at most this long before the previous one ended
    'same_day_break_min': 120,   # a break inside one calendar day that is still one lecture
    'max_hours': 12,             # a merged result longer than this is left for a person
}

REASON_TEXT = {
    'continuous': '앞 파일이 끝나자마자 이어서 시작',
    'midnight': '자정을 넘어 이어지는 녹화',
    'break': '같은 날짜의 짧은 휴식 뒤 이어서 시작',
    'overlap': '앞 파일과 시간이 겹침 (중복 녹화 가능성)',
    'long_gap': '같은 날짜지만 간격이 김',
    'no_time': '시작 시각이 없어 연속성을 확인할 수 없음',
    'format': '해상도·코덱이 서로 다름',
    'too_long': '병합 결과가 너무 김',
    'no_duration': '재생시간을 확인하지 못함',
}


def parse_start(path):
    """Return (datetime or None, has_time). Date-only names count as midnight without a time."""
    match = NAME_TIME.search(Path(str(path).replace('\\', '/')).stem)
    if not match:
        return None, False
    y, mo, d, h, mi, s = match.groups()
    try:
        if h is None:
            return datetime(int(y), int(mo), int(d)), False
        return datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0)), True
    except ValueError:
        return None, False


def _format_key(row):
    return (row.get('width'), row.get('height'), row.get('codec'))


def plan_merges(rows, config=None):
    """rows: dicts with path, duration (seconds) and optional width, height, codec.

    Returns clusters ordered by start time. Files without a parsable date are singles.
    """
    cfg = dict(DEFAULTS, **(config or {}))
    dated, clusters = [], []
    for row in rows:
        start, has_time = parse_start(row['path'])
        if start is None:
            clusters.append(_cluster([dict(row, start=None, has_time=False)], [], [], cfg))
        else:
            dated.append(dict(row, start=start, has_time=has_time))
    dated.sort(key=lambda r: (r['start'], str(r['path']).casefold()))
    current, flags, gaps = [], [], []
    for row in dated:
        if not current:
            current = [row]
            continue
        prev = current[-1]
        relation, gap = _relate(prev, row, cfg)
        if relation is None:
            clusters.append(_cluster(current, flags, gaps, cfg))
            current, flags, gaps = [row], [], []
            continue
        current.append(row)
        gaps.append(None if gap is None else round(gap, 1))
        flags.append(relation)
    if current:
        clusters.append(_cluster(current, flags, gaps, cfg))
    clusters.sort(key=lambda c: (c['start'] is None, c['start'] or datetime.min, c['files'][0]))
    return clusters


def _relate(prev, row, cfg):
    """Return (relation, gap_minutes). relation None means a separate lecture."""
    same_day = row['start'].date() == prev['start'].date()
    usable = (prev['has_time'] and row['has_time'] and (prev.get('duration') or 0) > 0)
    if not usable:
        if same_day:
            return ('no_duration' if prev['has_time'] and row['has_time'] else 'no_time'), None
        return None, None
    end = prev['start'] + timedelta(seconds=prev['duration'])
    gap = (row['start'] - end).total_seconds() / 60
    if gap < -cfg['overlap_tolerance_min']:
        return 'overlap', gap
    if gap <= cfg['contiguous_gap_min']:
        crossed = end.date() > prev['start'].date() or row['start'].date() != prev['start'].date()
        return ('midnight' if crossed else 'continuous'), gap
    if same_day:
        return ('break' if gap <= cfg['same_day_break_min'] else 'long_gap'), gap
    return None, gap


def _cluster(files, relations, gaps, cfg):
    reasons = list(dict.fromkeys(relations))
    review = [r for r in reasons if r in ('overlap', 'long_gap', 'no_time', 'no_duration')]
    if len(files) > 1:
        if len({_format_key(f) for f in files}) > 1:
            review.append('format'); reasons.append('format')
        total = sum((f.get('duration') or 0) for f in files)
        if total > cfg['max_hours'] * 3600:
            review.append('too_long'); reasons.append('too_long')
    start = files[0]['start']
    last = files[-1]
    end = (last['start'] + timedelta(seconds=last.get('duration') or 0)) if last['start'] else None
    status = 'single' if len(files) == 1 else ('review' if review else 'auto')
    return {
        'key': hashlib.sha1('\n'.join(str(f['path']) for f in files).encode('utf-8')).hexdigest()[:12],
        'files': [f['path'] for f in files],
        'merge': len(files) > 1,
        'status': status,
        'reasons': reasons,
        'review_reasons': list(dict.fromkeys(review)),
        'text': ' · '.join(REASON_TEXT[r] for r in dict.fromkeys(reasons)) if reasons else '',
        'gaps_min': gaps,
        'start': start,
        'end': end,
        'midnight': 'midnight' in reasons,
        'hours': round(sum((f.get('duration') or 0) for f in files) / 3600, 2),
    }
