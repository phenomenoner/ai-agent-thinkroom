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
