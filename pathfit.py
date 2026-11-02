"""Find or create folders whose Korean names exist under another Unicode spelling.

A Windows share mounted on a Mac lists Korean names decomposed (NFD) and often refuses the
composed (NFC) spelling used in the plan CSV. Which spelling works can even change with the
client's name cache, so a path that opened a minute ago may fail later. The only dependable
source is the folder listing: each component is taken from the listing entry whose NFC form
matches. Directory listings are cached per call sequence; ``clear_cache`` forgets them.
Components that are not listed (or folders that cannot be listed) keep the caller's spelling,
so ordinary file systems behave exactly as before.
"""
import os
import time
import unicodedata
from pathlib import Path

_cache = {}


def _nfc(text):
    return unicodedata.normalize('NFC', text)


def clear_cache():
    _cache.clear()


def _entries(directory):
    key = str(directory)
    if key not in _cache:
        for attempt in range(8):
            try:
                _cache[key] = {_nfc(name): name for name in os.listdir(directory)}
                break
            except FileNotFoundError:
                return None
            except OSError:
                time.sleep(0.4)   # SMB listings fail now and then (EINVAL) and work a moment later
        else:
            return None   # a failed listing is never cached
    return _cache[key]


def fit_existing(path):
    """Return the path with each existing component spelled as the file system lists it."""
    p = Path(path)
    parts = p.parts
    if not parts:
        return p
    cur = Path(parts[0])
    for i, part in enumerate(parts[1:], 1):
        entries = _entries(cur)
        real = entries.get(_nfc(part)) if entries is not None else None
        if real is None:
            return cur.joinpath(*parts[i:])
        cur = cur / real
    return cur


def make_dirs(path):
    """mkdir -p that never trips over a folder that exists in another spelling. Returns the real path."""
    clear_cache()
    p = Path(path)
    parts = p.parts
    cur = Path(parts[0])
    for part in parts[1:]:
        entries = _entries(cur)
        real = entries.get(_nfc(part)) if entries is not None else None
        if real is None:
            nxt = cur / part
            try:
                nxt.mkdir()
            except FileExistsError:
                pass
            _cache.pop(str(cur), None)
            entries = _entries(cur)
            real = entries.get(_nfc(part)) if entries is not None else None
            if real is None:
                if not nxt.is_dir():
                    raise FileExistsError(f'폴더를 만들 수 없습니다: {nxt}')
                real = part   # e.g. a case-insensitive match the listing spelling cannot express
        nxt = cur / real
        if not nxt.is_dir():
            raise FileExistsError(f'폴더가 아닌 항목이 있습니다: {nxt}')
        cur = nxt
    return cur
