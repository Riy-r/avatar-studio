"""Stage runners. Each one takes a StageContext and returns {artifact_name: storage_key}."""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

from app.core.config import settings
from app.services import image_check
from worker.context import StageContext, StageError


def run_preprocess(ctx: StageContext) -> dict[str, str]:
    """Pick the first usable photo as the reference frame for lip-sync."""
    for key in ctx.job["avatar_image_keys"]:
        local = ctx.download(key)
        data = local.read_bytes()
        if image_check.inspect(data).problems:
            continue
        reference_key = ctx.key(f"reference{Path(key).suffix}")
        ctx.upload_bytes(reference_key, data)
        return {"reference_image": reference_key}
    raise StageError("لا توجد صورة صالحة في الأفاتار")


def run_audio(ctx: StageContext) -> dict[str, str]:
    voice = ctx.job["voice"]
    if voice["type"] != "preset":
        raise StageError("استنساخ الصوت غير مفعّل في المرحلة الأولى")
    if not settings.piper_voice_model:
        raise StageError("PIPER_VOICE_MODEL غير مضبوط على الـ worker")

    out = ctx.workdir / "audio.wav"
    subprocess.run(
        [settings.piper_bin, "--model", settings.piper_voice_model, "--output_file", str(out)],
        input=ctx.job["script"].encode("utf-8"),
        check=True,
        capture_output=True,
        timeout=900,
    )
    key = ctx.key("audio.wav")
    ctx.upload_file(key, out)
    return {"audio": key}


def run_video(ctx: StageContext) -> dict[str, str]:
    """Run MuseTalk. The command comes from MUSETALK_CMD so the install path stays configurable."""
    if not settings.musetalk_cmd:
        raise StageError("MUSETALK_CMD غير مضبوط على الـ worker")

    image = ctx.artifact("reference_image")
    audio = ctx.artifact("audio")
    out = ctx.workdir / "lipsync.mp4"
    values = {"image": str(image), "audio": str(audio), "out": str(out)}
    args = [
        values.get(tok[1:-1], tok) if tok.startswith("{") and tok.endswith("}") else tok
        for tok in shlex.split(settings.musetalk_cmd)
    ]
    subprocess.run(args, check=True, capture_output=True, timeout=3600)
    if not out.exists():
        raise StageError("لم ينتج MuseTalk ملف فيديو")
    key = ctx.key("lipsync.mp4")
    ctx.upload_file(key, out)
    return {"lipsync_video": key}


def run_merge(ctx: StageContext) -> dict[str, str]:
    video = ctx.artifact("lipsync_video")
    audio = ctx.artifact("audio")
    out = ctx.workdir / "output.mp4"
    subprocess.run(
        [
            settings.ffmpeg_bin, "-y",
            "-i", str(video),
            "-i", str(audio),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac",
            "-shortest",
            str(out),
        ],
        check=True,
        capture_output=True,
        timeout=600,
    )
    key = ctx.key("output.mp4")
    ctx.upload_file(key, out)
    return {"output": key}
