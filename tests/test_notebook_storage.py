"""Storage admission must precede any recovery of an unrecognized SQLite family."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from contextlib import closing
from hashlib import sha256
from pathlib import Path

import pytest

from thinkroom.local import LocalResearch

QUESTION = "Should we change queue capacity?"
NAME = "agent-rooms.sqlite3"


def snapshot(directory: Path):
    return {
        p.name: (p.stat().st_size, sha256(p.read_bytes()).hexdigest()) for p in directory.iterdir()
    }


def crash_writer(path: Path, statements: str):
    # A normal close may recover the very state these regressions must exercise.
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import os,sqlite3,sys\n"
            "db = sqlite3.connect(sys.argv[1])\n"
            "db.executescript(sys.argv[2])\n"
            "os._exit(0)\n",
            str(path),
            statements,
        ],
        check=True,
    )


@pytest.mark.parametrize("mode", ["wal", "delete"])
def test_opening_foreign_database_never_recovers_its_journal(tmp_path, mode):
    path = tmp_path / NAME
    if mode == "wal":
        crash_writer(
            path,
            "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;"
            "CREATE TABLE notes(body TEXT); INSERT INTO notes VALUES ('private');",
        )
        assert Path(f"{path}-wal").stat().st_size > 32
    else:
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE notes(body BLOB)")
            db.executemany("INSERT INTO notes VALUES (zeroblob(8192))", [()] * 64)
            db.commit()
        crash_writer(
            path,
            "PRAGMA cache_size=2; BEGIN IMMEDIATE; UPDATE notes SET body=randomblob(8192);",
        )
        assert Path(f"{path}-journal").read_bytes()[:8] == bytes.fromhex("d9d505f920a163d7")
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match="compatible"):
        LocalResearch(tmp_path)
    assert snapshot(tmp_path) == before


def test_foreign_commit_in_wal_cannot_be_checkpointed_by_an_existing_client(tmp_path):
    client = LocalResearch(tmp_path)
    job = client.research(QUESTION)["job_id"]
    crash_writer(
        client.path,
        "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0; PRAGMA user_version=77;",
    )
    # The main file alone still has the right application ID and version.
    with closing(sqlite3.connect(client.path.as_uri() + "?immutable=1", uri=True)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
    before = snapshot(tmp_path)
    assert NAME + "-wal" in before
    assert not client.ready()
    assert snapshot(tmp_path) == before
    for operation in (
        client.list,
        lambda: client.brief(job),
        lambda: client.inspect(job, section="sources"),
        lambda: client.research(QUESTION),
        lambda: client.cancel(job),
        lambda: LocalResearch(tmp_path),
    ):
        with pytest.raises(ValueError, match="compatible"):
            operation()
        assert snapshot(tmp_path) == before


@pytest.mark.parametrize("suffix", ["-wal", "-journal", "-shm"])
@pytest.mark.parametrize("empty", [False, True])
def test_orphaned_journal_never_initializes_a_notebook(tmp_path, suffix, empty):
    if empty:
        (tmp_path / NAME).touch(mode=0o600)
    (tmp_path / (NAME + suffix)).write_bytes(b"existing file")
    before = snapshot(tmp_path)
    with pytest.raises(ValueError):
        LocalResearch(tmp_path)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("mode", ["wal", "delete"])
def test_interrupted_notebook_recovers_the_last_commit_and_exact_replay(tmp_path, mode):
    path = tmp_path / NAME
    path.touch(mode=0o600)
    client = LocalResearch(tmp_path)
    job = client.research(QUESTION, idempotency_key="first")["job_id"]
    if mode == "wal":
        crash_writer(
            path,
            "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;"
            "UPDATE rooms SET idempotency_key='committed';",
        )
        assert Path(f"{path}-wal").stat().st_size > 32
        key = "committed"
    else:
        crash_writer(
            path,
            "PRAGMA cache_size=2; BEGIN IMMEDIATE; UPDATE rooms SET payload=zeroblob(900000);"
            "UPDATE rooms SET idempotency_key='not committed';",
        )
        assert Path(f"{path}-journal").read_bytes()[:8] == bytes.fromhex("d9d505f920a163d7")
        key = "first"
    reopened = LocalResearch(tmp_path)
    assert reopened.research(QUESTION, idempotency_key=key)["job_id"] == job
    assert client.ready() and client.brief(job)["job_id"] == job


@pytest.mark.parametrize("suffixes", [("-shm",), ("-journal", "-wal")])
def test_ambiguous_sidecars_are_not_recovered_even_with_recognized_main_file(tmp_path, suffixes):
    client = LocalResearch(tmp_path)
    for suffix in suffixes:
        Path(f"{client.path}{suffix}").write_bytes(b"not an identified notebook transaction")
    before = snapshot(tmp_path)
    assert client.ready() is False
    with pytest.raises(ValueError):
        LocalResearch(tmp_path)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("suffix", ["-wal", "-journal"])
def test_unrecognized_journal_beside_valid_notebook_is_preserved(tmp_path, suffix):
    client = LocalResearch(tmp_path)
    Path(f"{client.path}{suffix}").write_bytes(b"an unrelated file on this filesystem")
    before = snapshot(tmp_path)
    assert client.ready() is False
    with pytest.raises(ValueError):
        client.research(QUESTION)
    assert snapshot(tmp_path) == before


def test_probe_fails_closed_if_recovery_copy_is_unavailable(tmp_path, monkeypatch):
    from thinkroom import sqlite_files

    client = LocalResearch(tmp_path)
    crash_writer(client.path, "PRAGMA journal_mode=WAL; PRAGMA user_version=1;")
    before = snapshot(tmp_path)
    assert NAME + "-wal" in before

    def unavailable(*args):
        raise RuntimeError("DATABASE_SCHEMA_MISMATCH")

    monkeypatch.setattr(sqlite_files, "_copy_family_member", unavailable)
    assert not client.ready()
    assert snapshot(tmp_path) == before


def leave_committed_wal(path: Path):
    crash_writer(
        path,
        "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;"
        "UPDATE rooms SET idempotency_key='acknowledged';",
    )
    wal = Path(f"{path}-wal")
    assert wal.stat().st_size > 32
    return wal


def leave_recycled_wal(path: Path, generations: int) -> Path:
    statements = ["PRAGMA journal_mode=WAL;", "PRAGMA wal_autocheckpoint=0;"]
    for n in range(generations, 0, -1):
        statements.extend(
            f"UPDATE rooms SET idempotency_key='cycle-{n}-{i}';" for i in range(4 * n)
        )
        statements.append("PRAGMA wal_checkpoint(RESTART);")
    statements.append("UPDATE rooms SET idempotency_key='acknowledged';")
    crash_writer(path, "".join(statements))
    wal = Path(f"{path}-wal")
    data = wal.read_bytes()
    stride = 24 + int.from_bytes(data[8:12], "big")
    salts = [data[i + 8 : i + 16] for i in range(32, len(data), stride)]
    assert salts[0] == data[16:24] and len(set(salts)) == generations + 1
    assert salts[-1] != salts[0]
    return wal


@pytest.mark.parametrize("generations", [1, 3])
def test_recycled_wal_keeps_committed_work_after_restart(tmp_path, generations):
    client = LocalResearch(tmp_path)
    job = client.research(QUESTION, idempotency_key="initial")["job_id"]
    leave_recycled_wal(client.path, generations)
    before = snapshot(tmp_path)
    assert client.ready()
    assert client.brief(job)["job_id"] == job
    assert LocalResearch(tmp_path).brief(job)["job_id"] == job
    assert snapshot(tmp_path) == before
    assert client.research(QUESTION, idempotency_key="acknowledged")["job_id"] == job
    assert LocalResearch(tmp_path).brief(job)["job_id"] == job


@pytest.mark.parametrize("damage", ["salt", "payload", "marker", "reentry", "unknown"])
def test_recycled_wal_refuses_ambiguous_commit_or_suffix(tmp_path, damage):
    client = LocalResearch(tmp_path)
    job = client.research(QUESTION, idempotency_key="initial")["job_id"]
    wal = leave_recycled_wal(client.path, 1)
    data = bytearray(wal.read_bytes())
    stride = int.from_bytes(data[8:12], "big") + 24
    tail = next(i for i in range(32, len(data), stride) if data[i + 8 : i + 16] != data[16:24])
    commit = tail - stride
    assert any(data[commit + 4 : commit + 8])
    if damage == "salt":
        # The frame checksum excludes the salt. Do not hide a commit by
        # changing just that field to look like an already checkpointed page.
        data[commit + 8 : commit + 16] = data[tail + 8 : tail + 16]
    elif damage == "payload":
        data[commit + 24] ^= 1
    elif damage == "marker":
        data[commit + 4 : commit + 8] = bytes(4)
    elif damage == "reentry":
        data[-stride + 8 : -stride + 16] = data[16:24]
    else:
        data[commit + 12] ^= 1
    wal.write_bytes(data)
    before = snapshot(tmp_path)
    assert not client.ready()
    for op in (
        lambda: client.brief(job),
        lambda: LocalResearch(tmp_path),
        lambda: client.cancel(job),
    ):
        with pytest.raises(ValueError):
            op()
        assert snapshot(tmp_path) == before


def leave_rollback(path: Path):
    crash_writer(
        path,
        "PRAGMA cache_size=2; BEGIN IMMEDIATE;UPDATE rooms SET payload=zeroblob(900000);",
    )
    journal = Path(f"{path}-journal")
    assert journal.read_bytes()[:8] == bytes.fromhex("d9d505f920a163d7")
    return journal


@pytest.mark.parametrize("mode", ["wal", "delete"])
def test_read_only_calls_leave_recoverable_originals_for_the_next_writer(tmp_path, mode):
    client = LocalResearch(tmp_path)
    job = client.research(QUESTION, idempotency_key="initial")["job_id"]
    if mode == "wal":
        leave_committed_wal(client.path)
        key = "acknowledged"
    else:
        leave_rollback(client.path)
        key = "initial"
    before = snapshot(tmp_path)
    assert client.ready()
    assert client.brief(job)["job_id"] == job
    assert LocalResearch(tmp_path).brief(job)["job_id"] == job
    assert snapshot(tmp_path) == before
    assert client.research(QUESTION, idempotency_key=key)["job_id"] == job


@pytest.mark.parametrize(
    ("kind", "offset"),
    [
        ("wal", 10),  # Page size
        ("wal", 24),  # Header checksum
        ("wal", 64),  # First frame payload
        ("wal", -1),  # Last frame payload
        ("journal", 24),  # Page size
        ("journal", 8),  # Claimed record count
        ("journal", 12),  # Checksum nonce
    ],
)
def test_damaged_recovery_material_cannot_silently_revert_a_notebook(tmp_path, kind, offset):
    client = LocalResearch(tmp_path)
    job = client.research(QUESTION, idempotency_key="initial")["job_id"]
    side = leave_committed_wal(client.path) if kind == "wal" else leave_rollback(client.path)
    data = bytearray(side.read_bytes())
    data[offset] ^= 1
    side.write_bytes(data)
    before = snapshot(tmp_path)
    assert not client.ready()
    for op in (
        lambda: client.brief(job),
        client.list,
        lambda: client.cancel(job),
        lambda: client.research(QUESTION),
        lambda: LocalResearch(tmp_path),
    ):
        with pytest.raises((ValueError, sqlite3.DatabaseError)):
            op()
        assert snapshot(tmp_path) == before


@pytest.mark.parametrize("commit", [True, False])
def test_wal_can_contain_complete_uncommitted_frames_after_the_last_commit(tmp_path, commit):
    client = LocalResearch(tmp_path)
    job = client.research(QUESTION, idempotency_key="initial")["job_id"]
    prefix = "UPDATE rooms SET idempotency_key='acknowledged';" if commit else ""
    crash_writer(
        client.path,
        "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;"
        + prefix
        + "PRAGMA cache_size=2; BEGIN IMMEDIATE; UPDATE rooms SET payload=zeroblob(900000);",
    )
    assert Path(f"{client.path}-wal").stat().st_size > 500000
    key = "acknowledged" if commit else "initial"
    assert client.research(QUESTION, idempotency_key=key)["job_id"] == job


def test_corrupted_commit_marker_cannot_turn_a_commit_into_an_uncommitted_tail(tmp_path):
    client = LocalResearch(tmp_path)
    client.research(QUESTION, idempotency_key="initial")
    wal = leave_committed_wal(client.path)
    data = bytearray(wal.read_bytes())
    stride = int.from_bytes(data[8:12], "big") + 24
    assert any(data[-stride + 4 : -stride + 8])
    data[-stride + 4 : -stride + 8] = bytes(4)
    wal.write_bytes(data)
    before = snapshot(tmp_path)
    assert not client.ready()
    with pytest.raises(ValueError):
        client.research(QUESTION)
    assert snapshot(tmp_path) == before
