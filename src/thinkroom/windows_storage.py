"""Windows file custody for a single user's local NTFS notebook and Skills.

This module is only imported on Windows. No service, Linux bridge, privilege
change or automatic repair of an existing object's permissions is involved.
"""

from __future__ import annotations

import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

import ntsecuritycon
import pywintypes
import win32api
import win32con as con
import win32event
import win32file as wf
import win32security as security

_OPEN_REPARSE_POINT = 0x00200000
_READ_ATTRIBUTES = 0x80
# Metadata access alone does not participate in Windows sharing checks.
# FILE_TRAVERSE and FILE_READ_DATA make a conflicting rename fail while pinned.
_TRAVERSE = 0x20
_READ_DATA = 0x01
_SHARING = con.FILE_SHARE_READ | con.FILE_SHARE_WRITE
_SEC = security.OWNER_SECURITY_INFORMATION | security.DACL_SECURITY_INFORMATION


def _owner() -> Any:
    token = security.OpenProcessToken(win32api.GetCurrentProcess(), con.TOKEN_QUERY)
    try:
        return security.GetTokenInformation(token, security.TokenUser)[0]
    finally:
        token.Close()


_USER = _owner()
# LocalSystem, Administrators and OWNER RIGHTS. The current user must own the object.
_ALLOWED = {security.ConvertSidToStringSid(_USER), "S-1-5-18", "S-1-5-32-544", "S-1-3-4"}


# Public Skills may be readable by a host sandbox. Never allow it to write,
# delete, change ownership or change the ACL. Private notebooks permit no readers.
_SKILL_READ = ntsecuritycon.FILE_GENERIC_READ | ntsecuritycon.FILE_GENERIC_EXECUTE


def _acl(handle: Any, *, skill: bool) -> None:
    desc = security.GetSecurityInfo(handle, security.SE_FILE_OBJECT, _SEC)
    dacl = desc.GetSecurityDescriptorDacl()
    if desc.GetSecurityDescriptorOwner() != _USER or dacl is None or not dacl.GetAceCount():
        raise ValueError("the local object must be privately owned")
    for i in range(dacl.GetAceCount()):
        ace = dacl.GetAce(i)
        if ace[0][0] != con.ACCESS_ALLOWED_ACE_TYPE:
            raise ValueError("unsupported local access rule")
        if security.ConvertSidToStringSid(ace[2]) not in _ALLOWED:
            if skill and not ace[1] & ~_SKILL_READ:
                continue
            raise ValueError("access outside the private directory boundary")


def plain(path: Path, directory: bool = False) -> os.stat_result:
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not kind(info.st_mode)
        or getattr(info, "st_file_attributes", con.FILE_ATTRIBUTE_REPARSE_POINT)
        & con.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("reparse points and special files are not supported")
    if not directory and info.st_nlink != 1:
        raise ValueError("a private file must have exactly one name")
    return info


def check_path(path: Path) -> None:
    """Reject ambiguous names and network paths before any filesystem lookup."""
    if (
        not path.is_absolute()
        or len(path.drive) != 2
        or not path.drive[0].isascii()
        or not path.drive[0].isalpha()
    ):
        raise ValueError("only absolute local drive paths are supported")
    for part in path.parts[1:]:
        reserved = getattr(os.path, "isreserved", None)
        device = reserved(part) if reserved else Path(part).is_reserved()
        if (
            device
            or part.endswith((" ", "."))
            or any(ch in '<>:"|?*' or ord(ch) < 32 for ch in part)
        ):
            raise ValueError("unsafe path component")
    try:
        if (
            wf.GetDriveType(path.anchor) != 3
            or win32api.GetVolumeInformation(path.anchor)[-1] != "NTFS"
        ):
            raise ValueError("a fixed local NTFS volume is required")
    except pywintypes.error as exc:
        raise OSError("cannot establish a local NTFS volume") from exc


@contextmanager
def guard(
    path: Path,
    *,
    directory: bool = False,
    access: int = 0,
    create: bool = False,
    private: bool = True,
    sharing: int = _SHARING,
    skill: bool = False,
) -> Iterator[tuple[Any, int, int]]:
    """Pin the named file or directory without following reparse points or sharing delete."""
    flags = _OPEN_REPARSE_POINT | (con.FILE_FLAG_BACKUP_SEMANTICS if directory else 0)
    if not create:
        plain(path, directory)
    try:
        handle = wf.CreateFile(
            str(path),
            access
            | _READ_ATTRIBUTES
            | (_TRAVERSE if directory else _READ_DATA)
            | (con.READ_CONTROL if private else 0),
            sharing,
            None,
            con.CREATE_NEW if create else con.OPEN_EXISTING,
            flags,
            None,
        )
        try:
            rec = wf.GetFileInformationByHandle(handle)
            if (
                rec[0] & con.FILE_ATTRIBUTE_REPARSE_POINT
                or bool(rec[0] & con.FILE_ATTRIBUTE_DIRECTORY) != directory
            ):
                raise ValueError("unsafe local object")
            if not directory and rec[7] != 1:
                raise ValueError("multiple file links are not permitted")
            if private:
                _acl(handle, skill=skill)
            info = plain(path, directory)
            index = ((rec[8] & 0xFFFFFFFF) << 32) | (rec[9] & 0xFFFFFFFF)
            if info.st_ino != index or not index:
                raise ValueError("local object changed")
            yield handle, rec[4] & 0xFFFFFFFF, index
        finally:
            handle.Close()
    except pywintypes.error as exc:
        raise OSError("Windows could not establish local file custody") from exc


def pin_parents(directory: Path, stack: ExitStack) -> None:
    check_path(directory)
    if directory == directory.parent:
        raise ValueError("a volume root is not a private directory")
    for parent in reversed(directory.parents):
        if parent != parent.parent:
            stack.enter_context(guard(parent, directory=True, private=False))


def prepare_directory(directory: Path) -> None:
    with ExitStack() as stack:
        pin_parents(directory, stack)
        try:
            plain(directory, True)
        except FileNotFoundError:
            directory.mkdir(mode=0o700, exist_ok=True)
        with guard(directory, directory=True):
            pass


def _assert_database_path_custody(path: Path) -> None:
    with ExitStack() as stack:
        pin_parents(path.parent, stack)
        stack.enter_context(guard(path.parent, directory=True))
        try:
            plain(path)
        except FileNotFoundError:
            return
        stack.enter_context(guard(path))


def _assert_database_sidecar_custody(path: Path) -> None:
    for suffix in ("-journal", "-shm", "-wal"):
        member = Path(str(path) + suffix)
        try:
            plain(member)
        except FileNotFoundError:
            continue
        with guard(member):
            pass


def _reserve_database_path(path: Path) -> tuple[int, int]:
    try:
        plain(path)
    except FileNotFoundError:
        create = True
    else:
        create = False
    with guard(path, create=create):
        st = plain(path)
        if st.st_size:
            raise ValueError("database appeared during creation")
        return st.st_dev, st.st_ino


@contextmanager
def directory_lock(directory: Path, purpose: str) -> Iterator[None]:
    """Use the same NTFS identity across drive and spelling aliases and Windows sessions."""
    with ExitStack() as stack:
        pin_parents(directory, stack)
        _, serial, index = stack.enter_context(
            guard(directory, directory=True, skill=purpose == "Skills")
        )
        name = f"Global\\Thinkroom.{purpose}.1.{serial:08x}.{index:016x}"
        try:
            mutex = win32event.CreateMutex(None, False, name)
            try:
                status = win32event.WaitForSingleObject(mutex, 5000)
                if status not in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
                    raise TimeoutError("local directory is busy")
                try:
                    if plain(directory, True).st_ino != index:
                        raise ValueError("directory identity changed")
                    yield
                finally:
                    win32event.ReleaseMutex(mutex)
            finally:
                mutex.Close()
        except pywintypes.error as exc:
            raise OSError("Windows could not serialize local access") from exc


@contextmanager
def notebook_lock(directory: Path) -> Iterator[None]:
    try:
        with directory_lock(directory, "Local"):
            yield
    except TimeoutError as exc:
        raise sqlite3.OperationalError("notebook is busy") from exc


def copy_family_member(source: Path, destination: Path) -> None:
    with guard(source, access=con.GENERIC_READ) as (handle, _, index):
        before = plain(source)
        with destination.open("xb") as output:
            while True:
                code, data = wf.ReadFile(handle, 1024 * 1024)
                if code:
                    raise OSError("SQLite snapshot read failed")
                if not data:
                    break
                output.write(data)
        after = plain(source)
        if (index, before.st_size, before.st_mtime_ns) != (
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
        ):
            raise RuntimeError("SQLite snapshot changed")
