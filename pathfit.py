"""Find or create folders whose Korean names exist under another Unicode spelling.

A Windows share mounted on a Mac lists Korean names decomposed (NFD) and then refuses the
composed (NFC) spelling used in the plan CSV, so existing folders look missing and creating them
fails with "File exists". These helpers keep an existing spelling, otherwise use the existing
entry whose NFC form matches, and create missing folders one level at a time with the real
parent. On file systems without the problem they behave like ordinary path checks.
"""
import os
import unicodedata
from pathlib import Path


def _same(a, b):
    return unicodedata.normalize('NFC', a) == unicodedata.normalize('NFC', b)


def fit_existing(path):
    """Return the path with each existing component in the spelling the file system accepts."""
    p = Path(path)
    try:
        if p.exists():
            return p
        parts = p.parts
        if not parts:
            return p
        cur = Path(parts[0])
        for i, part in enumerate(parts[1:], 1):
            nxt = cur / part
            if nxt.exists():
                cur = nxt
                continue
            hit = next((n for n in os.listdir(cur) if _same(n, part)), None)
            if hit is None:
                return cur.joinpath(*parts[i:])
            cur = cur / hit
        return cur
    except (OSError, ValueError):
        return p


def make_dirs(path):
    """mkdir -p that never trips over a folder that exists in another spelling. Returns the real path."""
    p = fit_existing(path)
    if p.is_dir():
        return p
    parts = p.parts
    cur = Path(parts[0])
    for part in parts[1:]:
        nxt = cur / part
        if not nxt.is_dir():
            try:
                nxt.mkdir()
            except FileExistsError:
                pass
            nxt = fit_existing(nxt)
            if not nxt.is_dir():
                raise FileExistsError(f'폴더를 만들 수 없습니다: {nxt}')
        cur = nxt
    return cur
