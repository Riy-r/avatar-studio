"""Gradio front end. It calls the same services as the API, in-process."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

import gradio as gr

from app.api.deps import get_storage
from app.core.config import settings
from app.db import store
from app.services import library


def _conn():
    return closing(store.connect(settings.db_path))


def _avatar_choices():
    with _conn() as conn:
        return [(f"{a['name']} ({len(a['image_keys'])} صور)", a["id"]) for a in store.list_avatars(conn)]


def _voice_choices():
    with _conn() as conn:
        return [(f"{v['name']} ({v['type']})", v["id"]) for v in store.list_voices(conn)]


def create_avatar_ui(name, consent, files):
    if not files:
        return "ارفع الصور أولاً", gr.update()
    images = [Path(f).read_bytes() for f in files]
    with _conn() as conn:
        try:
            avatar_id = library.register_avatar(conn, get_storage(), name or "", images, bool(consent))
        except library.ValidationError as exc:
            return "\n".join(exc.problems), gr.update()
    return f"تم إنشاء الأفاتار: {avatar_id}", gr.update(choices=_avatar_choices())


def create_job_ui(avatar_id, voice_id, script):
    if not avatar_id or not voice_id:
        return "اختر الأفاتار والصوت أولاً", ""
    with _conn() as conn:
        try:
            job_id = library.create_job(conn, avatar_id, voice_id, script or "")
        except library.ValidationError as exc:
            return "\n".join(exc.problems), ""
    return "تمت إضافة المهمة إلى الطابور", job_id


def job_status_ui(job_id):
    if not job_id:
        return "أدخل رقم المهمة", None
    with _conn() as conn:
        job = store.get_job(conn, job_id.strip())
    if job is None:
        return "المهمة غير موجودة", None
    view = library.public_view(job)
    text = f"الحالة: {view['status']} · التقدم: {view['progress']:.0f}%"
    if view["error"]:
        text += f"\nالخطأ: {view['error']}"
    video = None
    if view["has_video"]:
        video = str(get_storage().local_copy(job["artifacts"]["output"]))
    return text, video


def build_ui() -> gr.Blocks:
    with gr.Blocks(title="Avatar Studio") as demo:
        gr.Markdown("# Avatar Studio")
        with gr.Tab("1. الأفاتار"):
            name = gr.Textbox(label="اسم الأفاتار")
            consent = gr.Checkbox(label="أؤكد أن لدي موافقة صاحب هذه الصور على إنشاء أفاتار منها")
            files = gr.File(label="3 إلى 10 صور واضحة للوجه", file_count="multiple", type="filepath")
            avatar_msg = gr.Textbox(label="النتيجة", interactive=False)
            gr.Button("إنشاء الأفاتار").click(create_avatar_ui, [name, consent, files], [avatar_msg, gr.State()])
        with gr.Tab("2. إنشاء فيديو"):
            avatar_pick = gr.Dropdown(label="الأفاتار", choices=_avatar_choices())
            voice_pick = gr.Dropdown(label="الصوت", choices=_voice_choices())
            script = gr.Textbox(label="النص", lines=5, max_lines=12)
            job_msg = gr.Textbox(label="حالة الإنشاء", interactive=False)
            job_id_box = gr.Textbox(label="رقم المهمة", interactive=False)
            gr.Button("إنشاء الفيديو").click(
                create_job_ui, [avatar_pick, voice_pick, script], [job_msg, job_id_box]
            )
            gr.Markdown("### متابعة المهمة")
            status_text = gr.Textbox(label="الحالة", interactive=False)
            video_out = gr.Video(label="الفيديو الناتج")
            gr.Button("تحديث الحالة").click(job_status_ui, [job_id_box], [status_text, video_out])
    return demo
