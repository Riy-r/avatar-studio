"""Public API used by the UI and by you. Keep it on Tailscale, never on the open internet."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import get_conn, get_storage, require_admin
from app.db import store
from app.services import library

router = APIRouter(dependencies=[Depends(require_admin)])


class JobIn(BaseModel):
    avatar_id: str
    voice_id: str
    script: str = Field(min_length=1)


@router.get("/avatars")
def list_avatars(conn=Depends(get_conn)):
    return [
        {"id": a["id"], "name": a["name"], "images": len(a["image_keys"])}
        for a in store.list_avatars(conn)
    ]


@router.post("/avatars", status_code=201)
async def create_avatar(
    name: str = Form(...),
    consent: bool = Form(False),
    images: list[UploadFile] = File(...),
    conn=Depends(get_conn),
    storage=Depends(get_storage),
):
    data = [await image.read() for image in images]
    try:
        avatar_id = library.register_avatar(conn, storage, name, data, consent)
    except library.ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.problems)
    return {"id": avatar_id}


@router.get("/voices")
def list_voices(conn=Depends(get_conn)):
    return [{"id": v["id"], "name": v["name"], "type": v["type"]} for v in store.list_voices(conn)]


@router.post("/voices", status_code=201)
async def create_voice(
    name: str = Form(...),
    audio: UploadFile = File(...),
    conn=Depends(get_conn),
    storage=Depends(get_storage),
):
    try:
        voice_id = library.register_cloned_voice(conn, storage, name, await audio.read())
    except library.ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.problems)
    return {"id": voice_id}


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, conn=Depends(get_conn)):
    try:
        job_id = library.create_job(conn, body.avatar_id, body.voice_id, body.script)
    except library.ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.problems)
    return {"id": job_id}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, conn=Depends(get_conn)):
    job = store.get_job(conn, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return library.public_view(job)


@router.get("/jobs/{job_id}/video")
def get_video(job_id: str, conn=Depends(get_conn), storage=Depends(get_storage)):
    job = store.get_job(conn, job_id)
    if job is None or "output" not in job["artifacts"]:
        raise HTTPException(status_code=404, detail="video not ready")
    try:
        path = storage.local_copy(job["artifacts"]["output"])
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="video file missing")
    return FileResponse(path, media_type="video/mp4", filename=f"{job_id}.mp4")


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: str, conn=Depends(get_conn)):
    if not store.retry_job(conn, job_id):
        raise HTTPException(status_code=409, detail="only failed jobs can be retried")
    return {"ok": True}
