"""Worker loop: claim a job, run its stages, and report progress.

Run with: python -m worker.main
Each stage's output is uploaded and recorded before the next stage starts. If the
worker stops (quota ended, process killed), the lease expires and another worker
resumes from the last recorded stage.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path

import httpx

from app.core.config import settings
from app.services import state
from worker.client import ApiClient
from worker.context import StageContext, StageError
from worker.pipeline import stages

log = logging.getLogger("worker")
POLL_SECONDS = 15

RUNNERS = {
    state.PREPROCESSING: stages.run_preprocess,
    state.GENERATING_AUDIO: stages.run_audio,
    state.GENERATING_VIDEO: stages.run_video,
    state.MERGING: stages.run_merge,
}
PROGRESS = {
    state.GENERATING_AUDIO: 25,
    state.GENERATING_VIDEO: 50,
    state.MERGING: 90,
    state.DONE: 100,
}


def _heartbeat(client: ApiClient, job_id: str, stop: threading.Event) -> None:
    interval = max(5, settings.lease_seconds // 3)
    while not stop.wait(interval):
        try:
            client.heartbeat(job_id)
        except httpx.HTTPError:
            log.warning("heartbeat failed for %s", job_id, exc_info=True)


def process_job(client: ApiClient, job: dict) -> None:
    job_id = job["id"]
    workdir = settings.worker_work_dir / job_id
    workdir.mkdir(parents=True, exist_ok=True)
    ctx = StageContext(client, job, workdir)

    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(client, job_id, stop), daemon=True).start()
    try:
        while ctx.job["status"] != state.DONE:
            current = ctx.job["status"]
            produced = RUNNERS[current](ctx)
            target = state.next_stage(current)
            if not client.advance(job_id, current, target, produced, PROGRESS[target]):
                log.warning("lost the job %s to another worker; stopping", job_id)
                return
            ctx.job["status"] = target
            ctx.job["artifacts"].update(produced)
            log.info("job %s: %s -> %s", job_id, current, target)
    except (StageError, subprocess.SubprocessError, OSError) as exc:
        message = str(exc) or type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            message += "\n" + exc.stderr.decode(errors="replace")[-1000:]
        log.error("job %s failed: %s", job_id, message)
        client.fail(job_id, message)
    finally:
        stop.set()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not settings.worker_token:
        raise SystemExit("WORKER_TOKEN غير مضبوط")

    base_url = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
    worker_id = os.environ.get("WORKER_ID", f"worker-{os.getpid()}")
    client = ApiClient(base_url, settings.worker_token, worker_id)
    log.info("worker %s polling %s", worker_id, base_url)

    while True:
        try:
            job = client.claim()
        except httpx.HTTPError:
            log.warning("cannot reach the API; retrying", exc_info=True)
            time.sleep(POLL_SECONDS)
            continue
        if job is None:
            time.sleep(POLL_SECONDS)
            continue
        process_job(client, job)


if __name__ == "__main__":
    main()
