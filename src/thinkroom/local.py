"""Private local notebook adapter. Each tool call owns one short SQLite transaction."""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal

from .agent_views import Relationship, Row, Section, brief, inspect_page
from .rooms import (
    BranchReport,
    Critique,
    Decision,
    Failure,
    Room,
    RoomError,
    fingerprint,
    revisit_request,
)
from .schemas import JobState, PerspectiveV1, ResearchDetail, ResearchRequest, Source
from .service import (
    _assert_database_identity_token,
    _assert_database_path_custody,
    _assert_database_sidecar_custody,
    _reserve_database_path,
    canonical_database_path,
)

_MAX_ROOM_BYTES = 10_000_000
_APPLICATION_ID = 0x54485231  # THR1
_SCHEMA = """CREATE TABLE rooms (
 job_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, question TEXT NOT NULL,
 state TEXT NOT NULL, idempotency_key TEXT UNIQUE, request_hash TEXT NOT NULL,
 payload TEXT NOT NULL
)"""


class NotebookOpenError(RuntimeError):
    """A content-free startup error for stdio clients."""


def open_notebook(directory: Path) -> LocalResearch:
    try:
        return LocalResearch(directory)
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        raise NotebookOpenError(
            "LOCAL_STORAGE_UNAVAILABLE. Use a private Linux directory (0700) owned by "
            "the current user. Check the existing notebook format and file permissions."
        ) from None


class LocalResearch:
    """Caller-operated research. Does not consult service settings or run providers."""

    def __init__(self, directory: Path):
        # Use the same path protections as the service, but never its queue or database.
        self.path = Path(canonical_database_path(str(directory / "agent-rooms.sqlite3")))
        if not self.path.parent.exists():
            self.path.parent.mkdir(mode=0o700, exist_ok=True)
        self._check_directory()
        self.identity = _reserve_database_path(self.path)
        with self._connection(write=True, initialize=True):
            pass

    def ready(self) -> bool:
        """Observe the same custody and format requirements as an actual read."""
        try:
            with self._connection():
                return True
        except (OSError, ValueError, sqlite3.Error):
            return False

    def _check_directory(self) -> None:
        _assert_database_path_custody(self.path)
        parent = self.path.parent.stat()
        if parent.st_uid != os.geteuid() or parent.st_mode & 0o077:
            raise ValueError("local research requires a private directory (mode 0700)")

    def _check_custody(self) -> None:
        self._check_directory()
        _assert_database_sidecar_custody(self.path)
        _assert_database_identity_token(self.path, self.identity)
        if self.path.lstat().st_nlink != 1:
            raise ValueError("database has multiple filesystem names")

    @staticmethod
    def _check_schema(db: sqlite3.Connection) -> None:
        if (
            db.execute("PRAGMA application_id").fetchone()[0] != _APPLICATION_ID
            or db.execute("PRAGMA user_version").fetchone()[0] != 1
        ):
            raise ValueError("not a compatible Thinkroom local notebook")
        schema = db.execute(
            "SELECT sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' LIMIT 2"
        ).fetchall()
        if len(schema) != 1 or schema[0][0] != _SCHEMA:
            raise ValueError("not a compatible Thinkroom local notebook")

    @contextmanager
    def _connection(
        self, *, write: bool = False, initialize: bool = False
    ) -> Iterator[sqlite3.Connection]:
        self._check_custody()
        # Never recreate a vanished file. Only a zero-byte reservation can be
        # initialized, and only under the same writer lock as the schema check.
        uri = self.path.as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            self._check_custody()
            if (
                initialize
                and not self.path.stat().st_size
                and db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone() is None
            ):
                db.execute(_SCHEMA)
                db.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
                db.execute("PRAGMA user_version = 1")
            self._check_schema(db)
            yield db
            self._check_custody()

    @staticmethod
    def _read(db: sqlite3.Connection, job_id: str) -> Room:
        row = db.execute("SELECT payload FROM rooms WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            raise RoomError("NOT_FOUND")
        return Room.model_validate_json(row["payload"])

    def _parent(self, db: sqlite3.Connection, room: Room) -> ResearchDetail | None:
        d = room.detail
        if d.request.parent_job_id and d.state == JobState.SUCCEEDED:
            return self._read(db, d.request.parent_job_id).detail
        return None

    def _brief(self, db: sqlite3.Connection, room: Room) -> Row:
        return brief(room.detail, local=True, basis=room.basis, parent=self._parent(db, room))

    @staticmethod
    def _serialize(room: Room) -> str:
        data = room.model_dump_json()
        if len(data.encode()) > _MAX_ROOM_BYTES:
            raise RoomError("ROOM_LIMIT")
        return data

    def _open(
        self,
        db: sqlite3.Connection,
        request: ResearchRequest,
        lenses: list[str] | None,
        idempotency_key: str | None,
        inherited: list[PerspectiveV1] | None = None,
    ) -> Row:
        room = Room.open(request, lenses, inherited=inherited)
        d = room.detail
        digest = fingerprint(
            {
                "request": request.model_dump(mode="json"),
                "lenses": [p.model_dump(mode="json") for p in d.perspectives],
            }
        )
        if idempotency_key is not None:
            if not re.fullmatch(r"[!-~]{1,128}", idempotency_key):
                raise RoomError("INVALID_IDEMPOTENCY_KEY")
            row = db.execute(
                "SELECT job_id,request_hash FROM rooms WHERE idempotency_key=?", (idempotency_key,)
            ).fetchone()
            if row:
                if row["request_hash"] != digest:
                    raise RoomError("IDEMPOTENCY_CONFLICT")
                return self._brief(db, self._read(db, row["job_id"]))
        db.execute(
            "INSERT INTO rooms VALUES (?,?,?,?,?,?,?)",
            (
                d.job_id,
                d.created_at.isoformat(),
                request.question,
                d.state.value,
                idempotency_key,
                digest,
                self._serialize(room),
            ),
        )
        return self._brief(db, room)

    def research(
        self,
        question: str,
        context: str | None = None,
        domain: Literal["generic", "coding", "trading"] = "generic",
        branch_count: int | None = None,
        lenses: list[str] | None = None,
        sources: list[Source] | None = None,
        idempotency_key: str | None = None,
    ) -> Row:
        if branch_count is None:
            branch_count = len(lenses) if lenses is not None else 3
        req = ResearchRequest(
            question=question,
            context=context,
            domain=domain,
            branch_count=branch_count,
            sources=sources or [],
        )
        with self._connection(write=True) as db:
            return self._open(db, req, lenses, idempotency_key)

    def revisit(
        self, job_id: str, sources: list[Source], idempotency_key: str | None = None
    ) -> Row:
        with self._connection(write=True) as db:
            parent = self._read(db, job_id).detail
            request = revisit_request(parent, sources)
            return self._open(db, request, None, idempotency_key, inherited=parent.perspectives)

    def _update(self, job_id: str, update: Callable[[Room], None]) -> Row:
        with self._connection(write=True) as db:
            room = self._read(db, job_id)
            before = (room.detail.state, len(room.receipts))
            update(room)
            if before != (room.detail.state, len(room.receipts)):
                db.execute(
                    "UPDATE rooms SET state=?,payload=? WHERE job_id=?",
                    (room.detail.state.value, self._serialize(room), job_id),
                )
            return self._brief(db, room)

    def branch(self, job_id: str, branch_id: str, report: BranchReport | Failure) -> Row:
        return self._update(job_id, lambda room: room.branch(branch_id, report))

    def critique(self, job_id: str, review: Critique) -> Row:
        return self._update(job_id, lambda room: room.critique(review))

    def decide(self, job_id: str, proposal: Decision) -> Row:
        return self._update(job_id, lambda room: room.decide(proposal))

    def cancel(self, job_id: str) -> Row:
        return self._update(job_id, Room.cancel)

    def brief(self, job_id: str) -> Row:
        with self._connection() as db:
            return self._brief(db, self._read(db, job_id))

    def inspect(
        self,
        job_id: str,
        section: Section,
        branch_id: str | None = None,
        evidence_id: str | None = None,
        source_id: str | None = None,
        relationship: Relationship | None = None,
        offset: int = 0,
        limit: int = 5,
    ) -> Row:
        with self._connection() as db:
            room = self._read(db, job_id)
            return inspect_page(
                room.detail,
                local=True,
                basis=room.basis,
                parent=self._parent(db, room),
                section=section,
                branch_id=branch_id,
                evidence_id=evidence_id,
                source_id=source_id,
                relationship=relationship,
                offset=offset,
                limit=limit,
            )

    def list(self, limit: int = 20, cursor: str | None = None) -> Row:
        if not 1 <= limit <= 100:
            raise RoomError("INVALID_ARGUMENT")
        with self._connection() as db:
            params: tuple[str, ...] = ()
            condition = ""
            if cursor is not None:
                row = db.execute(
                    "SELECT created_at FROM rooms WHERE job_id=?", (cursor,)
                ).fetchone()
                if not row:
                    raise RoomError("INVALID_CURSOR")
                condition = "WHERE (created_at,job_id)<(?,?)"
                params = (row["created_at"], cursor)
            rows = db.execute(
                f"SELECT job_id, state, created_at, substr(question,1,160) AS question FROM rooms {condition} ORDER BY created_at DESC,job_id DESC LIMIT ?",
                (*params, limit + 1),
            ).fetchall()
        return {
            "items": [dict(row) for row in rows[:limit]],
            "next_cursor": rows[limit - 1]["job_id"] if len(rows) > limit else None,
        }
