"""Per-job context shared by the stage runners."""

from __future__ import annotations

from pathlib import Path


class StageError(Exception):
    """A stage failed in a way that retrying the same input will not fix."""


class StageContext:
    def __init__(self, client, job: dict, workdir: Path):
        self.client = client
        self.job = job
        self.workdir = workdir

    @property
    def job_id(self) -> str:
        return self.job["id"]

    def key(self, name: str) -> str:
        return f"jobs/{self.job_id}/{name}"

    def download(self, key: str) -> Path:
        local = self.workdir / key.replace("/", "_")
        if not local.exists():
            self.client.download(key, local)
        return local

    def artifact(self, name: str) -> Path:
        key = self.job["artifacts"].get(name)
        if not key:
            raise StageError(f"الناتج المطلوب غير موجود: {name}")
        return self.download(key)

    def upload_file(self, key: str, path: Path) -> None:
        self.client.upload(key, path.read_bytes())

    def upload_bytes(self, key: str, data: bytes) -> None:
        self.client.upload(key, data)
