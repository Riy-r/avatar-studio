"""Business rules shared by the public API, the Gradio UI and the worker API."""

from __future__ import annotations

import time

from app.core.config import settings
from app.db import store
from app.services import face_check, image_check, state

MIN_IMAGES = 3
MAX_IMAGES = 10
MAX_AUDIO_BYTES = 20 * 1024 * 1024


class ValidationError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def register_avatar(conn, storage, name: str, images: list[bytes], consent: bool) -> str:
    problems: list[str] = []
    name = name.strip()
    if not name:
        problems.append("اسم الأفاتار مطلوب")
    if not consent:
        problems.append("يجب تأكيد موافقة صاحب الصور على إنشاء الأفاتار")
    if not MIN_IMAGES <= len(images) <= MAX_IMAGES:
        problems.append(f"عدد الصور يجب أن يكون بين {MIN_IMAGES} و{MAX_IMAGES}")

    checks = []
    for index, data in enumerate(images, 1):
        check = image_check.inspect(data)
        if not check.problems:
            check.problems.extend(face_check.check_face(data))
        problems.extend(f"الصورة {index}: {p}" for p in check.problems)
        checks.append(check)
    if problems:
        raise ValidationError(problems)

    avatar_id = store.new_id()
    keys = []
    for index, (data, check) in enumerate(zip(images, checks), 1):
        key = f"avatars/{avatar_id}/{index}.{check.fmt}"
        storage.put(key, data)
        keys.append(key)
    store.create_avatar(conn, avatar_id, name, keys, time.time())
    return avatar_id


def register_cloned_voice(conn, storage, name: str, audio: bytes) -> str:
    problems: list[str] = []
    if not name.strip():
        problems.append("اسم الصوت مطلوب")
    if not audio:
        problems.append("ملف الصوت فارغ")
    elif len(audio) > MAX_AUDIO_BYTES:
        problems.append("حجم ملف الصوت أكبر من 20 ميغابايت")
    elif audio[:4] != b"RIFF":
        problems.append("ملف الصوت يجب أن يكون بصيغة WAV")
    if problems:
        raise ValidationError(problems)

    voice_id = store.new_id()
    key = f"voices/{voice_id}/source.wav"
    storage.put(key, audio)
    store.create_voice(conn, voice_id, name.strip(), "cloned", key)
    return voice_id


def seed_presets(conn) -> None:
    """Register the Piper preset voice once, if a model is configured."""
    if not settings.piper_voice_model:
        return
    existing = {v["name"] for v in store.list_voices(conn) if v["type"] == "preset"}
    if settings.piper_voice_name not in existing:
        store.create_voice(conn, store.new_id(), settings.piper_voice_name, "preset", None)


def create_job(conn, avatar_id: str, voice_id: str, script: str) -> str:
    script = script.strip()
    problems: list[str] = []
    if not script:
        problems.append("النص مطلوب")
    elif len(script) > settings.max_script_chars:
        problems.append(f"النص أطول من الحد المسموح ({settings.max_script_chars} حرف)")
    if store.get_avatar(conn, avatar_id) is None:
        problems.append("الأفاتار غير موجود")
    if store.get_voice(conn, voice_id) is None:
        problems.append("الصوت غير موجود")
    if problems:
        raise ValidationError(problems)

    job_id = store.new_id()
    store.create_job(conn, job_id, avatar_id, voice_id, script)
    return job_id


def validate_artifacts(job_id: str, artifacts: dict[str, str]) -> None:
    problems = []
    for name, key in artifacts.items():
        if name not in state.ARTIFACT_NAMES:
            problems.append(f"اسم ناتج غير معروف: {name}")
        if not key.startswith(f"jobs/{job_id}/") or ".." in key.split("/"):
            problems.append(f"مسار الملف غير مسموح: {key}")
    if problems:
        raise ValidationError(problems)


def worker_payload(conn, job: dict) -> dict:
    avatar = store.get_avatar(conn, job["avatar_id"])
    voice = store.get_voice(conn, job["voice_id"])
    return {
        "id": job["id"],
        "status": job["status"],
        "script": job["script"],
        "artifacts": job["artifacts"],
        "avatar_image_keys": avatar["image_keys"],
        "voice": {"type": voice["type"], "name": voice["name"], "source_key": voice["source_key"]},
    }


def public_view(job: dict) -> dict:
    return {
        "id": job["id"],
        "status": job["status"],
        "progress": job["progress"],
        "error": job["error"],
        "attempts": job["attempts"],
        "has_video": "output" in job["artifacts"],
    }
