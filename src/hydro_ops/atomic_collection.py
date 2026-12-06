"""Atomic directory exchange on Linux; fail closed if unsupported by the filesystem."""
import ctypes
import os
import tempfile
import uuid
from pathlib import Path


def exchange_directories(staged: Path, published: Path):
    """Swap directories atomically, retaining the old publication at staged."""
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError as exc:
        raise RuntimeError('Atomic directory exchange is unavailable; publication unchanged') from exc
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(staged), -100, os.fsencode(published), 2) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(published))


def switch_publication(staged: Path, published: Path):
    """Switch an absent/symlink publication; legacy directories require exchange support."""
    if published.exists() and not published.is_symlink():
        exchange_directories(staged, published)
        return
    fd, name = tempfile.mkstemp(prefix='.publication-link-', dir=published.parent)
    os.close(fd)
    temporary = Path(name)
    temporary.unlink()  # Only the empty file created above, never publication data.
    temporary.symlink_to(staged.name, target_is_directory=True)
    os.replace(temporary, published)


def migrate_directory(published: Path):
    """One-time migration under the caller's lock; brief gap, rollback on error."""
    if published.is_symlink():
        return published.resolve()
    version = published.parent/('.'+published.name+'-legacy-'+uuid.uuid4().hex)
    pointer = published.parent/('.'+published.name+'-link-'+uuid.uuid4().hex)
    pointer.symlink_to(version.name, target_is_directory=True)
    os.rename(published, version)
    try:
        os.replace(pointer, published)
    except BaseException:
        os.rename(version, published)
        raise
    return version
