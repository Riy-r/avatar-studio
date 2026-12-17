"""Application entry point: `uvicorn app.main:app --host 127.0.0.1 --port 8000`.

The Gradio UI is served at /ui.
"""

from __future__ import annotations

from contextlib import closing

import gradio as gr
from fastapi import FastAPI

from app.api import routes, worker_routes
from app.core.config import settings
from app.db import store
from app.services import library

store.init_db(settings.db_path)
with closing(store.connect(settings.db_path)) as _conn:
    library.seed_presets(_conn)

api = FastAPI(title="Avatar Studio", version="0.1.0")
api.include_router(routes.router)
api.include_router(worker_routes.router)


def create_app() -> FastAPI:
    from app.ui.gradio_app import build_ui

    return gr.mount_gradio_app(api, build_ui(), path="/ui")


app = create_app()
