"""HTTP client the worker uses to talk to the API."""

from __future__ import annotations

from pathlib import Path

import httpx


class ApiClient:
    def __init__(self, base_url: str, token: str, worker_id: str, timeout: float = 120.0):
        self.worker_id = worker_id
        self.http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"X-Worker-Token": token},
            timeout=timeout,
        )

    @staticmethod
    def _json(resp: httpx.Response) -> dict:
        resp.raise_for_status()
        return resp.json()

    def claim(self) -> dict | None:
        return self._json(self.http.post("/worker/claim", json={"worker_id": self.worker_id}))["job"]

    def heartbeat(self, job_id: str) -> bool:
        body = {"worker_id": self.worker_id}
        return self._json(self.http.post(f"/worker/jobs/{job_id}/heartbeat", json=body))["ok"]

    def advance(self, job_id: str, from_status: str, to_status: str, artifacts: dict, progress: float) -> bool:
        body = {
            "worker_id": self.worker_id,
            "from_status": from_status,
            "to_status": to_status,
            "artifacts": artifacts,
            "progress": progress,
        }
        return self._json(self.http.post(f"/worker/jobs/{job_id}/advance", json=body))["ok"]

    def fail(self, job_id: str, error: str) -> None:
        body = {"worker_id": self.worker_id, "error": error[:4000]}
        self._json(self.http.post(f"/worker/jobs/{job_id}/fail", json=body))

    def download(self, key: str, dest: Path) -> None:
        resp = self.http.get(f"/worker/files/{key}")
        resp.raise_for_status()
        dest.write_bytes(resp.content)

    def upload(self, key: str, data: bytes) -> None:
        resp = self.http.put(f"/worker/files/{key}", content=data)
        resp.raise_for_status()
