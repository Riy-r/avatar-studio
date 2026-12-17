from __future__ import annotations

import hmac

from fastapi import Header, HTTPException

from app.core.config import settings
from app.db import store
from app.services.storage import make_storage

_storage = make_storage(settings)


def get_conn():
    conn = store.connect(settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_storage():
    return _storage


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Protect the public API when ADMIN_TOKEN is set. Leave it empty only on a private network."""
    if not settings.admin_token:
        return
    if not x_admin_token or not hmac.compare_digest(x_admin_token, settings.admin_token):
        raise HTTPException(status_code=401, detail="admin token required")
