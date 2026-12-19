"""Custody of local SQLite files and their sidecars."""

from __future__ import annotations

import os
import stat
from pathlib import Path

_DATABASE_SIDECAR_SUFFIXES = ("-journal", "-wal", "-shm")


def _assert_database_path_custody(path: Path) -> None:
    if not hasattr(os, "geteuid"):
        raise RuntimeError("secure SQLite pathname custody is unavailable on this platform")
    effective_uid = os.geteuid()
    try:
        immediate_parent = path.parent.lstat()
    except FileNotFoundError:
        raise ValueError("database parent must already exist") from None
    if immediate_parent.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        if immediate_parent.st_mode & stat.S_ISVTX:
            raise ValueError("database directory is writable by untrusted principals")
        raise ValueError("database ancestor is writable by untrusted principals")
    current = path.parent
    while True:
        try:
            value = current.lstat()
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISDIR(value.st_mode):
                raise ValueError("database ancestor is not a directory")
            writable_by_others = value.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
            trusted_sticky_owner = value.st_mode & stat.S_ISVTX and value.st_uid in {
                0,
                effective_uid,
            }
            if writable_by_others and not trusted_sticky_owner:
                raise ValueError("database ancestor is writable by untrusted principals")
            if value.st_uid not in {0, effective_uid}:
                raise ValueError("database ancestor is owned by an untrusted principal")
        parent = current.parent
        if parent == current:
            break
        current = parent

    try:
        value = path.lstat()
    except FileNotFoundError:
        return
    if value.st_uid != effective_uid:
        raise ValueError("database is owned by an untrusted principal")
    if value.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ValueError("database is writable by untrusted principals")


def _assert_database_sidecar_custody(path: Path) -> None:
    effective_uid = os.geteuid()
    for suffix in _DATABASE_SIDECAR_SUFFIXES:
        sidecar = Path(f"{path}{suffix}")
        try:
            value = sidecar.lstat()
        except FileNotFoundError:
            continue
        if (
            not stat.S_ISREG(value.st_mode)
            or value.st_uid != effective_uid
            or value.st_nlink != 1
            or value.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
        ):
            raise ValueError("database sidecar failed custody validation")


def _reserve_database_path(path: Path) -> tuple[int, int]:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow or not hasattr(os, "geteuid"):
        raise RuntimeError("secure SQLite pathname reservation is unavailable")
    try:
        fd = os.open(
            path,
            os.O_RDWR | os.O_CREAT | nofollow | getattr(os, "O_CLOEXEC", 0),
            0o600,
        )
    except OSError as exc:
        raise ValueError("database path may not contain symlink or unsafe identity") from exc
    try:
        opened = os.fstat(fd)
        named = path.lstat()
        if (
            not stat.S_ISREG(opened.st_mode)
            or opened.st_uid != os.geteuid()
            or opened.st_nlink != 1
            or opened.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
            or (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino)
        ):
            raise ValueError("database path failed custody validation")
        return opened.st_dev, opened.st_ino
    finally:
        os.close(fd)


def _assert_database_identity_token(path: Path, expected: tuple[int, int]) -> None:
    try:
        current = path.lstat()
    except OSError as exc:
        raise ValueError("database identity changed") from exc
    if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != expected:
        raise ValueError("database identity changed")


def canonical_database_path(path: str) -> str:
    raw_absolute = os.path.abspath(path)
    if os.name != "nt" and raw_absolute.startswith("//"):
        raw_absolute = "/" + raw_absolute.lstrip("/")
    absolute = Path(raw_absolute)
    try:
        resolved = absolute.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ValueError("database path cannot be resolved safely") from exc
    if os.path.normcase(str(absolute)) != os.path.normcase(str(resolved)):
        raise ValueError("database path may not contain symlink")
    try:
        info = absolute.lstat()
    except FileNotFoundError:
        return str(absolute)
    except OSError as exc:
        raise ValueError("database path cannot be inspected safely") from exc
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("database path must be a regular file")
    if info.st_nlink != 1:
        raise ValueError("database has multiple filesystem names")
    return str(absolute)
