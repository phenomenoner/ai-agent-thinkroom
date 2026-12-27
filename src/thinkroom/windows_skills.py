"""NTFS operations for the shared managed Skills transaction.

Keep the original open without write or delete sharing until the exact bytes
have been checked and moved. Publish by handle without replacing any new name.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

import win32con as con
import win32file as wf

from .skills import _Snapshot
from .windows_storage import check_path, directory_lock, guard, plain


def _rename(handle: Any, target: Path) -> None:
    wf.SetFileInformationByHandle(
        handle,
        wf.FileRenameInfo,
        {"ReplaceIfExists": False, "RootDirectory": None, "FileName": str(target)},
    )


def _discard(handle: Any) -> None:
    wf.SetFileInformationByHandle(handle, wf.FileDispositionInfo, True)


def _read(handle: Any, path: Path) -> _Snapshot:
    pos = plain(path)
    if pos.st_size > 1024 * 1024:
        raise ValueError("oversized managed file")
    code, data = wf.ReadFile(handle, pos.st_size) if pos.st_size else (0, b"")
    if code or len(data) != pos.st_size:
        raise OSError("incomplete managed file read")
    return _Snapshot(data, (pos.st_dev, pos.st_ino))


@contextmanager
def _checked(path: Path, expected: _Snapshot) -> Iterator[Any]:
    with guard(
        path, skill=True, access=con.GENERIC_READ | con.DELETE, sharing=con.FILE_SHARE_READ
    ) as (h, _, _):
        if _read(h, path) != expected:
            raise ValueError("target path changed during mutation")
        yield h


def _sibling(path: Path) -> Path:
    return path.with_name(".thinkroom-" + secrets.token_hex(16))


class WindowsTree:
    def __init__(self, root: Path, *, create: bool):
        check_path(root)
        self.root = root
        self._stack = ExitStack()
        self._pinned: dict[Path, tuple[int, int]] = {}
        self._created: dict[Path, tuple[int, int]] = {}
        try:
            for directory in (*reversed(root.parents), root):
                if directory != directory.parent:
                    self._directory(directory, create=create, private=directory == root)
            self._stack.enter_context(directory_lock(root, "Skills"))
        except BaseException:
            self.rollback_created_directories()
            raise

    def _directory(self, path: Path, *, create: bool, private: bool = True) -> None:
        if path in self._pinned:
            return
        created = False
        try:
            plain(path, True)
        except FileNotFoundError:
            if not create:
                raise
            try:
                path.mkdir(mode=0o777 if self.root in path.parents else 0o700)
                created = True
            except FileExistsError:
                pass
        self._stack.enter_context(
            guard(path, skill=True, directory=True, private=private or created)
        )
        state = plain(path, True)
        self._pinned[path] = (state.st_dev, state.st_ino)
        if created:
            self._created[path] = self._pinned[path]

    def _member(self, relative: str, *, create: bool = False) -> Path:
        name = Path(relative)
        if name.anchor or ".." in name.parts or not name.name:
            raise ValueError("unsafe managed path")
        path = self.root / name
        check_path(path)
        for parent in reversed(name.parents):
            if parent.parts:
                self._directory(self.root / parent, create=create)
        return path

    def snapshot(self, relative: str, *, create: bool = False) -> _Snapshot:
        path = self._member(relative, create=create)
        try:
            plain(path)
        except FileNotFoundError:
            return _Snapshot(None, None)
        with guard(path, skill=True, access=con.GENERIC_READ, sharing=con.FILE_SHARE_READ) as (
            handle,
            _,
            _,
        ):
            return _read(handle, path)

    def publish(self, relative: str, data: bytes, before: _Snapshot) -> _Snapshot:
        path = self._member(relative)
        stage = _sibling(path)
        with guard(
            stage,
            skill=True,
            create=True,
            access=con.GENERIC_WRITE | con.DELETE,
            sharing=con.FILE_SHARE_READ,
        ) as (h, _, _):
            try:
                code, size = wf.WriteFile(h, data)
                if code or size != len(data):
                    raise OSError("incomplete managed file write")
                wf.FlushFileBuffers(h)
                pos = plain(stage)
                result = _Snapshot(data, (pos.st_dev, pos.st_ino))
                if before.data is None:
                    _rename(h, path)
                else:
                    with _checked(path, before) as original:
                        backup = _sibling(path)
                        _rename(original, backup)
                        try:
                            _rename(h, path)
                            try:
                                _discard(original)
                            except BaseException:
                                _rename(h, stage)
                                raise
                        except BaseException:
                            # Never overwrite a competing edit. If restoration fails the old
                            # bytes stay in the private directory under the backup name.
                            _rename(original, path)
                            raise
                return result
            except BaseException:
                _discard(h)
                raise

    def remove(self, relative: str, snapshot: _Snapshot) -> None:
        with _checked(self._member(relative), snapshot) as h:
            _discard(h)

    def restore(self, relative: str, original: _Snapshot) -> None:
        assert original.data is not None
        self.publish(relative, original.data, _Snapshot(None, None))

    def rollback(self, relative: str, installed: _Snapshot, original: _Snapshot) -> None:
        if original.data is None:
            self.remove(relative, installed)
        else:
            self.publish(relative, original.data, installed)

    def verify(self) -> None:
        for path, expected in self._pinned.items():
            with guard(
                path,
                directory=True,
                private=path == self.root or self.root in path.parents,
                skill=True,
            ):
                pos = plain(path, True)
                if (pos.st_dev, pos.st_ino) != expected:
                    raise ValueError("target path changed during mutation")

    def rollback_created_directories(self) -> None:
        self.close()
        failed = None
        for path, expected in reversed(self._created.items()):
            try:
                with guard(path, skill=True, directory=True, access=con.DELETE) as (h, _, _):
                    pos = plain(path, True)
                    if (pos.st_dev, pos.st_ino) != expected:
                        raise ValueError("a newly created directory changed")
                    _discard(h)
            except (OSError, ValueError) as exc:
                failed = exc
        if failed is not None:
            raise RuntimeError("failed to roll back created Skills directory") from failed

    def close(self) -> None:
        self._stack.close()
