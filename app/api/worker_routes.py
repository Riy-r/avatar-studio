"""Endpoints used by workers (Colab, a Space, or the local machine). Every route needs WORKER_TOKEN."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import get_conn, get_storage
from app.core.config import settings
from app.db import store
from app.services import library, state


def require_worker(x_worker_token: str | None = Header(default=None)) -> None:
    if not settings.worker_token or not x_worker_token:
        raise HTTPException(status_code=401, detail="invalid worker token")
    if not hmac.compare_digest(x_worker_token, settings.worker_token):
        raise HTTPException(status_code=401, detail="invalid worker token")


router = APIRouter(prefix="/worker", dependencies=[Depends(require_worker)])

MAX_UPLOAD_BYTES = 200 * 1024 * 1024


def body_limit_ok(request: Request) -> bool:
    # Checks the declared length only. Chunked uploads without Content-Length
    # are also limited at the reverse proxy.
    length = request.headers.get("content-length")
    return length is None or int(length) <= MAX_UPLOAD_BYTES


class WorkerIn(BaseModel):
    worker_id: str = Field(min_length=1, max_length=100)


class AdvanceIn(WorkerIn):
    from_status: str
    to_status: str
    artifacts: dict[str, str] = Field(default_factory=dict)
    progress: float = Field(ge=0, le=100)


class FailIn(WorkerIn):
    error: str = Field(max_length=4000)


@router.post("/claim")
def claim(body: WorkerIn, conn=Depends(get_conn)):
    job = store.claim_next_job(conn, body.worker_id, settings.lease_seconds)
    return {"job": library.worker_payload(conn, job) if job else None}


@router.post("/jobs/{job_id}/heartbeat")
def heartbeat(job_id: str, body: WorkerIn, conn=Depends(get_conn)):
    return {"ok": store.renew_lease(conn, job_id, body.worker_id, settings.lease_seconds)}


@router.post("/jobs/{job_id}/advance")
def advance(job_id: str, body: AdvanceIn, conn=Depends(get_conn)):
    try:
        library.validate_artifacts(job_id, body.artifacts)
    except library.ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.problems)
    try:
        ok = store.advance_job(
            conn,
            job_id,
            body.worker_id,
            body.from_status,
            body.to_status,
            body.artifacts,
            body.progress,
            settings.lease_seconds,
        )
    except state.InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"ok": ok}


@router.post("/jobs/{job_id}/fail")
def fail(job_id: str, body: FailIn, conn=Depends(get_conn)):
    return {"ok": store.fail_job(conn, job_id, body.worker_id, body.error)}


@router.get("/files/{key:path}")
def download(key: str, storage=Depends(get_storage)):
    try:
        path = storage.local_copy(key)
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="file not found")
    return FileResponse(path)


@router.put("/files/{key:path}")
async def upload(key: str, request: Request, storage=Depends(get_storage)):
    # Workers may only write job outputs. Avatar photos and voices are written by the API.
    if not key.startswith("jobs/"):
        raise HTTPException(status_code=403, detail="workers may only write job files")
    if not body_limit_ok(request):
        raise HTTPException(status_code=413, detail="file too large")
    try:
        storage.put(key, await request.body())
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid key")
    return {"ok": True}
