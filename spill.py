"""When the output drive is full, continue on the drive with the most free space.

Only used for Windows drive letters. The folder structure below the drive is copied unchanged,
for example ``F:\\강의보관\\부동산\\강의`` becomes ``H:\\강의보관\\부동산\\강의``.
"""
import os
import shutil
from pathlib import Path

DEFAULT_DRIVES = ('H', 'J')


def alternates(out, drives=DEFAULT_DRIVES):
    """Same folder on the other allowed drives. Empty when the path has no drive letter."""
    text = str(out)
    if len(text) < 3 or text[1] != ':' or text[2] not in '\\/':
        return []
    own = text[0].upper()
    return [Path(d.upper() + ':' + text[2:]) for d in drives if d.upper() != own]


def free_bytes(path):
    """Free bytes on the drive of ``path`` (nearest existing parent); None when the drive is missing."""
    p = Path(path)
    for candidate in [p, *p.parents]:
        try:
            if candidate.exists():
                return shutil.disk_usage(candidate).free
        except OSError:
            return None
    return None


def by_free_space(paths):
    """Candidates that exist as drives, the one with the most free space first."""
    rated = [(free_bytes(p), p) for p in paths]
    return [p for free, p in sorted(((f, p) for f, p in rated if f is not None), key=lambda x: -x[0])]
