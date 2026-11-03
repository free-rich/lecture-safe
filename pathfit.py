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
    _failed.clear()


_failed = {}   # directory -> time of the last failed listing; not retried for a short while


def _entries(directory):
    key = str(directory)
    if key not in _cache:
        if time.monotonic() - _failed.get(key, -1e9) < 30:
            return None
        for attempt in range(3):
            try:
                _cache[key] = {_nfc(name): name for name in os.listdir(directory)}
                _failed.pop(key, None)
                break
            except FileNotFoundError:
                return None
            except OSError:
                time.sleep(0.3)   # SMB listings fail now and then (EINVAL) and may work a moment later
        else:
            _failed[key] = time.monotonic()
            return None
    return _cache[key]


def fit_existing(path):
    """Return the path with each existing component spelled as the file system lists it."""
    p = Path(path)
    parts = p.parts
    if not parts:
        return p
    # Cheapest first: a spelling that opens directly needs no (flaky) directory listing.
    for text in (str(p), unicodedata.normalize('NFD', str(p)), unicodedata.normalize('NFC', str(p))):
        try:
            os.stat(text)
            return Path(text)
        except OSError:
            pass
    return fit_listed(p)


def fit_listed(path):
    """Like fit_existing but spelled only from directory listings (each component as its parent lists it)."""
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


def resolve(path):
    """Path.resolve() that keeps the caller's spelling and never raises: a share that only knows the other
    Korean spelling answers EINVAL to lstat instead of ENOENT, which makes os.path.realpath raise."""
    try:
        return Path(path).resolve()
    except OSError:
        return Path(os.path.abspath(path))


def list_names(path):
    """os.listdir that tries the folder under each Korean spelling (a share may list only one of them)
    and retries a few times. Returns None when the folder does not exist."""
    p = str(path)
    spellings = list(dict.fromkeys((str(fit_listed(p)), p, unicodedata.normalize('NFD', p), unicodedata.normalize('NFC', p))))
    error = None
    for attempt in range(3):
        for text in spellings:
            try:
                return os.listdir(text)
            except FileNotFoundError:
                continue
            except OSError as exc:
                error = exc
        if error is None:
            return None   # every spelling was reported missing
        time.sleep(0.5)
        error = None
    raise OSError(22, 'Invalid argument', p)


def device_of(path):
    """st_dev of an existing path (any spelling) or None; never raises."""
    try:
        return os.stat(fit_existing(path)).st_dev
    except OSError:
        return None


def make_dirs(path):
    """mkdir -p that never trips over a folder that exists in another spelling. Returns the real path."""
    clear_cache()
    p = Path(path)
    parts = p.parts
    cur = Path(parts[0])
    for part in parts[1:]:
        spellings = list(dict.fromkeys((part, unicodedata.normalize('NFD', part), _nfc(part))))
        found = next((cur / s for s in spellings if _is_dir(cur / s)), None)   # no listing needed
        if found is None:
            entries = _entries(cur)
            real = entries.get(_nfc(part)) if entries is not None else None
            if real is not None:
                found = cur / real
        if found is None:
            error = None
            for s in spellings:
                nxt = cur / s
                try:
                    nxt.mkdir()
                except FileExistsError:
                    pass
                except OSError as exc:   # a share that only accepts the other spelling answers EINVAL
                    error = exc
                    continue
                if _is_dir(nxt):
                    found = nxt
                    break
            if found is None:
                raise error or FileExistsError(f'폴더를 만들 수 없습니다: {cur / part}')
        if not _is_dir(found):
            raise FileExistsError(f'폴더가 아닌 항목이 있습니다: {found}')
        cur = found
    return cur


def _is_dir(path):
    try:
        return os.path.isdir(path)
    except OSError:
        return False
