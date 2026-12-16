"""Recognize recovery material on a private copy before trusting SQLite's result."""

from __future__ import annotations

import sqlite3
import struct
from pathlib import Path

# https://sqlite.org/fileformat.html#walformat
_WAL_MAGIC = {0x377F0682, 0x377F0683}
_ROLLBACK_MAGIC = bytes.fromhex("d9d505f920a163d7")
_INVALID = "notebook recovery journal is inconsistent"


def _wal_checksum(data: bytes, order: str, state: tuple[int, int]) -> tuple[int, int]:
    first, second = state
    for x, y in struct.iter_unpack(order, data):
        first = (first + x + second) & 0xFFFFFFFF
        second = (second + y + first) & 0xFFFFFFFF
    return first, second


def _older_generation(current: bytes, salt: bytes, previous: bytes, age: int) -> int:
    """Check a transition to the unused part of a recycled WAL (SQLite format §4.4)."""
    # Each reset increments salt-1 modulo 2**32 and randomizes salt-2.
    # A longer write can overwrite an entire generation. The checkpoint
    # counter is local to the writer, so it cannot bound the age of a suffix.
    distance = (int.from_bytes(current[:4], "big") - int.from_bytes(salt[:4], "big")) & 0xFFFFFFFF
    if not age < distance < 2**31 or salt[4:] == previous[4:]:
        raise ValueError(_INVALID)
    return distance


def _last_wal_commit(wal: Path, page_size: int) -> int:
    """Validate the current chain, including its uncommitted frames, before recovery."""
    with wal.open("rb") as stream:
        header = stream.read(32)
        if not header:
            return 0
        if len(header) != 32:
            raise ValueError(_INVALID)
        magic, version, size = struct.unpack_from(">III", header)
        if magic not in _WAL_MAGIC or version != 3007000 or size != page_size:
            raise ValueError(_INVALID)
        order = "<II" if magic == 0x377F0682 else ">II"
        state = _wal_checksum(header[:24], order, (0, 0))
        if state != struct.unpack_from(">II", header, 24):
            raise ValueError(_INVALID)
        stride = 24 + size
        frames, extra = divmod(wal.stat().st_size - len(header), stride)
        if extra:
            raise ValueError(_INVALID)
        current = salt = header[16:24]
        age = committed = 0
        for index in range(1, frames + 1):
            frame = stream.read(24)
            body = stream.read(size)
            if len(frame) != 24 or len(body) != size:
                raise ValueError(_INVALID)
            stored = struct.unpack_from(">II", frame, 16)
            expected = _wal_checksum(frame[:8] + body, order, state)
            if frame[8:16] != salt:
                # Salts are outside the checksum. A frame still on the same
                # checksum chain with changed salts could hide a real commit.
                if index == 1 or not any(header[12:16]) or expected == stored:
                    raise ValueError(_INVALID)
                age = _older_generation(current, frame[8:16], salt, age)
                salt = frame[8:16]
            elif expected != stored:
                raise ValueError(_INVALID)
            # The old chain's prefix has been overwritten. Resume checking
            # from its first surviving frame, never counting old commits.
            state = stored
            if age == 0 and int.from_bytes(frame[4:8], "big"):
                committed = index
        return committed


def _check_rollback(journal: Path, page_size: int) -> None:
    """Check each hot segment before SQLite can discard a damaged rollback journal."""
    length = journal.stat().st_size
    offset = 0
    with journal.open("rb") as stream:
        while offset < length:
            stream.seek(offset)
            header = stream.read(28)
            if header[:8] == bytes(8):  # The last segment has not been marked hot.
                return
            if len(header) != 28 or header[:8] != _ROLLBACK_MAGIC:
                raise ValueError(_INVALID)
            count, nonce, original, sector, size = struct.unpack_from(">5I", header, 8)
            if size != page_size or not 512 <= sector <= 65536 or sector & (sector - 1):
                raise ValueError(_INVALID)
            available = (length - offset - sector) // (size + 8)
            if count == 0xFFFFFFFF:
                count = available
            if count < 1 or count > available:
                raise ValueError(_INVALID)
            stream.seek(offset + sector)
            for _ in range(count):
                record = stream.read(size + 8)
                number = int.from_bytes(record[:4], "big")
                checksum = (nonce + sum(record[4:-4][-200:0:-200])) & 0xFFFFFFFF
                if (
                    len(record) != size + 8
                    or not 1 <= number <= original
                    or checksum != int.from_bytes(record[-4:], "big")
                ):
                    raise ValueError(_INVALID)
            offset = ((stream.tell() + sector - 1) // sector) * sector


def inspect_journals(snapshot: Path, sidecars: set[str]) -> int | None:
    """Return the last marked WAL commit, or None for rollback mode."""
    with snapshot.open("rb") as stream:
        header = stream.read(20)
    if len(header) != 20 or header[:16] != b"SQLite format 3\x00":
        raise ValueError(_INVALID)
    size = int.from_bytes(header[16:18], "big")
    if size == 1:
        size = 65536
    if not 512 <= size <= 65536 or size & (size - 1):
        raise ValueError(_INVALID)
    if sidecars == {"-journal"}:
        _check_rollback(Path(f"{snapshot}-journal"), size)
        return None
    if "-wal" not in sidecars or "-journal" in sidecars or header[18:] != b"\x02\x02":
        raise ValueError(_INVALID)
    return _last_wal_commit(Path(f"{snapshot}-wal"), size)


def check_recovery(db: sqlite3.Connection, last_commit: int | None) -> None:
    """Run only on a disposable snapshot, never on the live notebook."""
    if last_commit is not None:
        # SQLite can silently ignore a damaged WAL suffix and expose an older,
        # internally consistent database. Uncommitted trailing frames are legal.
        busy, frames, applied = db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        if busy or frames != last_commit or applied != last_commit:
            raise ValueError(_INVALID)
    if db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
        raise ValueError(_INVALID)
