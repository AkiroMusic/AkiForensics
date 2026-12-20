"""SQLite-backed immutable case revisions with idempotent mutations.

Design: every mutation produces a new full CaseSnapshot at
revision = expected_revision + 1. Request fingerprints are computed by the
caller from client commands before server-generated IDs, so duplicate
retries return the original revision even after the head advanced.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from .models import (CaseMode, CaseSnapshot, CaseStatus, CaseSummary,
                     JobState)

DB_NAME = "workbench.sqlite3"


class StoreError(RuntimeError):
    pass


class StaleRevision(StoreError):
    def __init__(self, current: int):
        super().__init__(f"stale revision: current head is {current}")
        self.current = current


class RequestPayloadMismatch(StoreError):
    pass


class CaseNotFound(StoreError):
    pass


_SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    head_revision INTEGER NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    display_name TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_revisions (
    case_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (case_id, revision)
);
CREATE TABLE IF NOT EXISTS mutation_receipts (
    case_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY (case_id, request_id)
);
CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    media_type TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    kind TEXT NOT NULL,
    parent_artifact_id TEXT,
    rel_path TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    case_id TEXT NOT NULL,
    task_id TEXT,
    state TEXT NOT NULL,
    stage TEXT,
    error TEXT,
    result_revision INTEGER,
    request_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS consent_receipts (
    consent_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exports (
    export_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    snapshot_sha256 TEXT NOT NULL,
    state TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS provider_profiles (
    profile_id TEXT PRIMARY KEY,
    base_url TEXT NOT NULL,
    model_id TEXT NOT NULL,
    text_capability TEXT NOT NULL,
    image_capability TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def connect(data_dir: Path) -> sqlite3.Connection:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(data_dir / DB_NAME, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


class CaseStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    # -- creation ---------------------------------------------------------
    def create_case(self, case_id: uuid.UUID, snapshot: CaseSnapshot,
                    mode: CaseMode, request_id: uuid.UUID,
                    payload_sha256: str) -> CaseSnapshot:
        if snapshot.case_id != case_id or snapshot.revision != 0:
            raise ValueError("initial snapshot must be this case at revision 0")
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                existing = self._receipt(conn, case_id, request_id)
                if existing is not None:
                    if existing["payload_sha256"] != payload_sha256:
                        raise RequestPayloadMismatch(
                            "request_id reused with a different payload")
                    return self._load(conn, case_id, existing["revision"])
                conn.execute(
                    "INSERT INTO cases(case_id, head_revision, mode, status,"
                    " display_name, updated_at) VALUES (?,?,?,?,?,?)",
                    (str(case_id), 0, mode, snapshot.status,
                     snapshot.source.display_name,
                     snapshot.updated_at.isoformat()))
                self._insert_revision(conn, snapshot)
                self._record_receipt(conn, case_id, request_id,
                                     payload_sha256, 0)
            return snapshot
        finally:
            conn.close()

    # -- mutation ---------------------------------------------------------
    def commit(self, case_id: uuid.UUID, expected_revision: int,
               request_id: uuid.UUID, payload_sha256: str,
               next_snapshot: CaseSnapshot) -> CaseSnapshot:
        if next_snapshot.case_id != case_id:
            raise ValueError("snapshot belongs to a different case")
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                existing = self._receipt(conn, case_id, request_id)
                if existing is not None:
                    if existing["payload_sha256"] != payload_sha256:
                        raise RequestPayloadMismatch(
                            "request_id reused with a different payload")
                    return self._load(conn, case_id, existing["revision"])
                row = conn.execute(
                    "SELECT head_revision FROM cases WHERE case_id=?",
                    (str(case_id),)).fetchone()
                if row is None:
                    raise CaseNotFound(str(case_id))
                head = row["head_revision"]
                if head != expected_revision:
                    raise StaleRevision(head)
                if next_snapshot.revision != expected_revision + 1:
                    raise ValueError(
                        "snapshot revision must be expected_revision + 1")
                self._insert_revision(conn, next_snapshot)
                conn.execute(
                    "UPDATE cases SET head_revision=?, status=?, updated_at=?"
                    " WHERE case_id=?",
                    (next_snapshot.revision, next_snapshot.status,
                     next_snapshot.updated_at.isoformat(), str(case_id)))
                self._record_receipt(conn, case_id, request_id,
                                     payload_sha256, next_snapshot.revision)
            return next_snapshot
        finally:
            conn.close()

    # -- reads ------------------------------------------------------------
    def get(self, case_id: uuid.UUID, revision: int | None = None) -> CaseSnapshot:
        conn = connect(self.data_dir)
        try:
            if revision is None:
                row = conn.execute(
                    "SELECT head_revision FROM cases WHERE case_id=?",
                    (str(case_id),)).fetchone()
                if row is None:
                    raise CaseNotFound(str(case_id))
                revision = row["head_revision"]
            return self._load(conn, case_id, revision)
        finally:
            conn.close()

    def list_cases(self) -> list[CaseSummary]:
        conn = connect(self.data_dir)
        try:
            rows = conn.execute(
                "SELECT c.case_id, c.head_revision, c.mode, c.status,"
                " c.display_name, c.updated_at,"
                " (SELECT state FROM jobs j WHERE j.case_id=c.case_id"
                "  ORDER BY j.updated_at DESC LIMIT 1) AS job_state"
                " FROM cases c ORDER BY c.updated_at DESC").fetchall()
            out = []
            for row in rows:
                job_state = row["job_state"]
                out.append(CaseSummary(
                    case_id=uuid.UUID(row["case_id"]),
                    display_name=row["display_name"], mode=row["mode"],
                    head_revision=row["head_revision"], status=row["status"],
                    latest_job_state=(job_state if job_state in (
                        "queued", "running", "succeeded", "failed",
                        "interrupted", "cancelled") else None),
                    updated_at=_parse_dt(row["updated_at"])))
            return out
        finally:
            conn.close()

    # -- helpers ----------------------------------------------------------
    def _insert_revision(self, conn: sqlite3.Connection,
                         snapshot: CaseSnapshot) -> None:
        conn.execute(
            "INSERT INTO case_revisions(case_id, revision, snapshot_json,"
            " created_at) VALUES (?,?,?,?)",
            (str(snapshot.case_id), snapshot.revision,
             snapshot.model_dump_json(), snapshot.created_at.isoformat()))

    def _load(self, conn: sqlite3.Connection, case_id: uuid.UUID,
              revision: int) -> CaseSnapshot:
        row = conn.execute(
            "SELECT snapshot_json FROM case_revisions"
            " WHERE case_id=? AND revision=?",
            (str(case_id), revision)).fetchone()
        if row is None:
            raise CaseNotFound(f"{case_id}@{revision}")
        return CaseSnapshot.model_validate_json(row["snapshot_json"])

    def _receipt(self, conn: sqlite3.Connection, case_id: uuid.UUID,
                 request_id: uuid.UUID):
        return conn.execute(
            "SELECT payload_sha256, revision FROM mutation_receipts"
            " WHERE case_id=? AND request_id=?",
            (str(case_id), str(request_id))).fetchone()

    def _record_receipt(self, conn: sqlite3.Connection, case_id: uuid.UUID,
                        request_id: uuid.UUID, payload_sha256: str,
                        revision: int) -> None:
        conn.execute(
            "INSERT INTO mutation_receipts(case_id, request_id,"
            " payload_sha256, revision) VALUES (?,?,?,?)",
            (str(case_id), str(request_id), payload_sha256, revision))


    # -- consents / drafts ------------------------------------------------
    def save_consent(self, consent) -> None:
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute(
                    "INSERT OR REPLACE INTO consent_receipts(consent_id,"
                    " case_id, task_id, case_revision, payload_json, created_at)"
                    " VALUES (?,?,?,?,?,?)",
                    (str(consent.consent_id), str(consent.case_id),
                     str(consent.task_id), consent.case_revision,
                     consent.model_dump_json(), consent.confirmed_at.isoformat()))
        finally:
            conn.close()

    def get_consent(self, consent_id):
        from .models import SendConsent
        conn = connect(self.data_dir)
        try:
            row = conn.execute(
                "SELECT payload_json FROM consent_receipts WHERE consent_id=?",
                (str(consent_id),)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise CaseNotFound(f"consent {consent_id}")
        return SendConsent.model_validate_json(row["payload_json"])

    def save_draft(self, draft) -> None:
        conn = connect(self.data_dir)
        try:
            with conn:
                conn.execute(
                    "INSERT OR REPLACE INTO drafts(draft_id, task_id,"
                    " case_revision, payload_json, created_at)"
                    " VALUES (?,?,?,?,?)",
                    (str(draft.draft_id), str(draft.task_id),
                     draft.case_revision, draft.model_dump_json(),
                     draft.created_at.isoformat()))
        finally:
            conn.close()

    def latest_draft_for_task(self, task_id):
        from .models import ObservationDraft
        conn = connect(self.data_dir)
        try:
            row = conn.execute(
                "SELECT payload_json FROM drafts WHERE task_id=?"
                " ORDER BY rowid DESC LIMIT 1", (str(task_id),)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise CaseNotFound(f"no draft for task {task_id}")
        return ObservationDraft.model_validate_json(row["payload_json"])

    def get_draft(self, draft_id):
        from .models import ObservationDraft
        conn = connect(self.data_dir)
        try:
            row = conn.execute(
                "SELECT payload_json FROM drafts WHERE draft_id=?",
                (str(draft_id),)).fetchone()
        finally:
            conn.close()
        if row is None:
            raise CaseNotFound(f"draft {draft_id}")
        return ObservationDraft.model_validate_json(row["payload_json"])


def _parse_dt(value: str):
    from datetime import datetime
    return datetime.fromisoformat(value)
