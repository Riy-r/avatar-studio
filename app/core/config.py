"""Runtime configuration, read once from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    db_path: Path
    cache_dir: Path
    storage_backend: str
    r2_bucket: str
    r2_endpoint: str
    r2_access_key_id: str
    r2_secret_access_key: str
    worker_token: str
    admin_token: str
    lease_seconds: int
    max_script_chars: int
    max_audio_seconds: float
    xtts_model: str
    piper_bin: str
    piper_voice_model: str
    piper_voice_name: str
    musetalk_cmd: str
    ffmpeg_bin: str
    worker_work_dir: Path


def load_settings() -> Settings:
    data_dir = Path(_get("AVATAR_DATA_DIR", "storage")).resolve()
    return Settings(
        data_dir=data_dir,
        db_path=data_dir / "avatar.db",
        cache_dir=data_dir / "cache",
        storage_backend=_get("STORAGE_BACKEND", "local"),
        r2_bucket=_get("R2_BUCKET"),
        r2_endpoint=_get("R2_ENDPOINT"),
        r2_access_key_id=_get("R2_ACCESS_KEY_ID"),
        r2_secret_access_key=_get("R2_SECRET_ACCESS_KEY"),
        worker_token=_get("WORKER_TOKEN"),
        admin_token=_get("ADMIN_TOKEN"),
        lease_seconds=int(_get("WORKER_LEASE_SECONDS", "300")),
        max_script_chars=int(_get("MAX_SCRIPT_CHARS", "1200")),
        max_audio_seconds=float(_get("MAX_AUDIO_SECONDS", "120")),
        xtts_model=_get("XTTS_MODEL", "tts_models/multilingual/multi-dataset/xtts_v2"),
        piper_bin=_get("PIPER_BIN", "piper"),
        piper_voice_model=_get("PIPER_VOICE_MODEL"),
        piper_voice_name=_get("PIPER_VOICE_NAME", "Karim"),
        musetalk_cmd=_get("MUSETALK_CMD"),
        ffmpeg_bin=_get("FFMPEG_BIN", "ffmpeg"),
        worker_work_dir=Path(_get("WORKER_WORK_DIR", "worker_work")).resolve(),
    )


settings = load_settings()
