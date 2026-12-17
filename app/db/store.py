"""SQLite persistence for avatars, voices and jobs. Standard library only.

Every state change that matters (claiming a job, advancing a stage, failing,
retrying) runs in a BEGIN IMMEDIATE transaction and checks the current status
and the worker that holds the job, so two workers can never work on the same job.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.services import state

SCHEMA = """
CREATE TABLE IF NOT EXISTS avatars (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    image_keys TEXT NOT NULL,
    consent_confirmed_at REAL NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS voices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('preset', 'cloned')),
    source_key TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    avatar_id TEXT NOT NULL REFERENCES avatars(id),
    voice_id TEXT NOT NULL REFERENCES voices(id),
    script TEXT NOT NULL,
    status TEXT NOT NULL,
    failed_stage TEXT,
    progress REAL NOT NULL DEFAULT 0,
    artifacts TEXT NOT NULL DEFAULT '{}',
    attempts INTEGER NOT NULL DEFAULT 0,
    claimed_by TEXT,
    lease_expires_at REAL,
    error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_claim ON jobs (status, created_at);
"""


def connect(db_path: Path | str) -> sqlite3.Connection:
    # Autocommit mode; explicit transactions are opened by _tx().
    # check_same_thread=False because FastAPI may run a request's dependency and
    # handler on different threads. Each request still gets its own connection.
    conn = sqlite3.connect(str(db_path), timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(db_path: Path | str) -> None:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
    finally:
        conn.close()


def new_id() -> str:
    return uuid.uuid4().hex


def _now() -> float:
    return time.time()


@contextmanager
def _tx(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def _avatar(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["image_keys"] = json.loads(data["image_keys"])
    return data


def _job(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["artifacts"] = json.loads(data["artifacts"] or "{}")
    return data


# ---------- avatars and voices ----------

def create_avatar(conn, avatar_id: str, name: str, image_keys: list[str], consent_confirmed_at: float) -> None:
    conn.execute(
        "INSERT INTO avatars (id, name, image_keys, consent_confirmed_at, created_at) VALUES (?, ?, ?, ?, ?)",
        (avatar_id, name, json.dumps(image_keys), consent_confirmed_at, _now()),
    )


def get_avatar(conn, avatar_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM avatars WHERE id = ?", (avatar_id,)).fetchone()
    return _avatar(row) if row else None


def list_avatars(conn) -> list[dict]:
    return [_avatar(r) for r in conn.execute("SELECT * FROM avatars ORDER BY created_at DESC")]


def create_voice(conn, voice_id: str, name: str, voice_type: str, source_key: str | None) -> None:
    conn.execute(
        "INSERT INTO voices (id, name, type, source_key, created_at) VALUES (?, ?, ?, ?, ?)",
        (voice_id, name, voice_type, source_key, _now()),
    )


def get_voice(conn, voice_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM voices WHERE id = ?", (voice_id,)).fetchone()
    return dict(row) if row else None


def list_voices(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM voices ORDER BY created_at")]


# ---------- jobs ----------

def create_job(conn, job_id: str, avatar_id: str, voice_id: str, script: str, now: float | None = None) -> None:
    ts = _now() if now is None else now
    conn.execute(
        "INSERT INTO jobs (id, avatar_id, voice_id, script, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (job_id, avatar_id, voice_id, script, state.QUEUED, ts, ts),
    )


def get_job(conn, job_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job(row) if row else None


def claim_next_job(conn, worker_id: str, lease_seconds: int, now: float | None = None) -> dict | None:
    """Give the oldest claimable job to a worker.

    A job is claimable when it is queued, or when its lease has expired (the
    previous worker stopped). A queued job moves to the first work stage. Any
    other job keeps its current stage, so the new worker resumes from there.
    """
    ts = _now() if now is None else now
    placeholders = ",".join("?" * len(state.CLAIMABLE))
    with _tx(conn):
        row = conn.execute(
            f"SELECT id, status FROM jobs WHERE status IN ({placeholders}) "
            "AND (claimed_by IS NULL OR lease_expires_at < ?) "
            "ORDER BY created_at LIMIT 1",
            (*state.CLAIMABLE, ts),
        ).fetchone()
        if row is None:
            return None
        new_status = state.WORK_STAGES[0] if row["status"] == state.QUEUED else row["status"]
        conn.execute(
            "UPDATE jobs SET status = ?, claimed_by = ?, lease_expires_at = ?, "
            "attempts = attempts + 1, updated_at = ? WHERE id = ?",
            (new_status, worker_id, ts + lease_seconds, ts, row["id"]),
        )
        return get_job(conn, row["id"])


def renew_lease(conn, job_id: str, worker_id: str, lease_seconds: int, now: float | None = None) -> bool:
    ts = _now() if now is None else now
    cur = conn.execute(
        "UPDATE jobs SET lease_expires_at = ?, updated_at = ? "
        "WHERE id = ? AND claimed_by = ? AND status NOT IN (?, ?)",
        (ts + lease_seconds, ts, job_id, worker_id, state.DONE, state.FAILED),
    )
    return cur.rowcount == 1


def advance_job(
    conn,
    job_id: str,
    worker_id: str,
    from_status: str,
    to_status: str,
    artifacts: dict[str, str],
    progress: float,
    lease_seconds: int,
    now: float | None = None,
) -> bool:
    """Move a job to the next stage and store the artifacts that stage produced.

    Returns False when the caller no longer holds the job or the job is not in
    from_status. Raises InvalidTransition for a move the pipeline does not allow.
    """
    state.validate_transition(from_status, to_status)
    ts = _now() if now is None else now
    with _tx(conn):
        row = conn.execute(
            "SELECT status, artifacts, claimed_by FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if row is None or row["status"] != from_status or row["claimed_by"] != worker_id:
            return False
        merged = {**json.loads(row["artifacts"] or "{}"), **artifacts}
        finished = to_status == state.DONE
        if finished and "output" not in merged:
            raise state.InvalidTransition("لا يمكن إنهاء المهمة بدون ملف الفيديو النهائي")
        conn.execute(
            "UPDATE jobs SET status = ?, progress = ?, artifacts = ?, claimed_by = ?, "
            "lease_expires_at = ?, updated_at = ? WHERE id = ?",
            (
                to_status,
                progress,
                json.dumps(merged),
                None if finished else worker_id,
                None if finished else ts + lease_seconds,
                ts,
                job_id,
            ),
        )
        return True


def fail_job(conn, job_id: str, worker_id: str, error: str, now: float | None = None) -> bool:
    ts = _now() if now is None else now
    with _tx(conn):
        row = conn.execute("SELECT status, claimed_by FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None or row["claimed_by"] != worker_id or row["status"] in state.TERMINAL:
            return False
        conn.execute(
            "UPDATE jobs SET status = ?, failed_stage = ?, error = ?, claimed_by = NULL, "
            "lease_expires_at = NULL, updated_at = ? WHERE id = ?",
            (state.FAILED, row["status"], error, ts, job_id),
        )
        return True


def retry_job(conn, job_id: str, now: float | None = None) -> bool:
    """Put a failed job back at the stage where it failed. Finished stages are kept."""
    ts = _now() if now is None else now
    cur = conn.execute(
        "UPDATE jobs SET status = failed_stage, failed_stage = NULL, error = NULL, "
        "claimed_by = NULL, lease_expires_at = NULL, updated_at = ? "
        "WHERE id = ? AND status = ? AND failed_stage IS NOT NULL",
        (ts, job_id, state.FAILED),
    )
    return cur.rowcount == 1
