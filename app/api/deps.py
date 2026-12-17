from __future__ import annotations

from app.core.config import settings
from app.db import store
from app.services.storage import LocalStorage

_storage = LocalStorage(settings.data_dir)


def get_conn():
    conn = store.connect(settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_storage() -> LocalStorage:
    return _storage
