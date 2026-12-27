"""Filesystem operations shared by the two SQLite adapters."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_SQLITE_FAMILY_SUFFIXES = ("", "-journal", "-wal", "-shm")
Family = dict[str, tuple[int, int, int, int, int]]


def family_signatures(path: Path) -> Family:
    signatures: Family = {}
    for suffix in _SQLITE_FAMILY_SUFFIXES:
        member = Path(f"{path}{suffix}")
        try:
            value = member.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(value.st_mode):
            if suffix == "":
                raise ValueError("database identity changed")
            raise ValueError("database sidecar failed custody validation")
        signatures[suffix] = (
            value.st_dev,
            value.st_ino,
            value.st_size,
            value.st_mtime_ns,
            value.st_ctime_ns,
        )
    return signatures


def _copy_family_member(source: Path, destination: Path) -> None:
    if os.name == "nt":
        from .windows_storage import copy_family_member

        copy_family_member(source, destination)
        return
    if not getattr(os, "O_NOFOLLOW", 0):
        raise RuntimeError("DATABASE_SCHEMA_MISMATCH")
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
    try:
        opened = os.fstat(fd)
        named = source.lstat()
        if (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino):
            raise RuntimeError("DATABASE_SCHEMA_MISMATCH")
        with os.fdopen(fd, "rb", closefd=False) as reader, destination.open("xb") as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
        after = os.fstat(fd)
        if opened.st_size != after.st_size or opened.st_mtime_ns != after.st_mtime_ns:
            raise RuntimeError("DATABASE_SCHEMA_MISMATCH")
    finally:
        os.close(fd)


@contextmanager
def recovery_copy(
    source: Path, members: Family, *, directory: Path | None = None
) -> Iterator[Path]:
    """Copy persistent state only. Callers own synchronization and the final signature check."""
    with tempfile.TemporaryDirectory(prefix="thinkroom-schema-preflight-", dir=directory) as tmp:
        copy = Path(tmp) / source.name
        for suffix in members:
            if suffix != "-shm":
                _copy_family_member(Path(f"{source}{suffix}"), Path(f"{copy}{suffix}"))
        yield copy
