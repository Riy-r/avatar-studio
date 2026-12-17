# Avatar Studio

Turn a few photos of one person and a script into a talking-head MP4.

- **Input:** 3 to 10 photos of one person (with consent), a voice (preset or uploaded WAV), and a script.
- **Output:** an MP4 with the avatar speaking the script.
- **Architecture:** the API and UI run on your machine. Heavy GPU work runs on any worker (Colab, a Hugging Face Space, or a paid GPU), and jobs resume from the last finished stage if a worker stops.

## Status: phase 3

| Area | Status |
|---|---|
| Upload and validate photos (format, resolution, aspect ratio) | Done |
| Single frontal face check (OpenCV Haar cascade) and blur check | Done, heuristic. Tune `BLUR_THRESHOLD` and `MIN_FACE_FRACTION` on your photos |
| Preset voice via Piper | Done (needs a Piper model) |
| Voice cloning from your WAV (XTTS-v2, Arabic) | Done in code, sentence by sentence. **Not yet run**; needs `requirements-gpu.txt` and a GPU |
| Audio length limit (`MAX_AUDIO_SECONDS`, default 120) | Done, checked on the worker before upload |
| Lip-sync via MuseTalk | Done through a configurable command (needs MuseTalk installed) |
| Merge audio and video via FFmpeg | Done |
| Job queue with leases and resume-after-stop | Done, covered by tests |
| Storage on local disk or Cloudflare R2 (`STORAGE_BACKEND`) | Done. R2 path is written but **not yet tested against a real bucket** |
| Colab notebook for the worker (`notebooks/worker_colab.ipynb`) | Done, but **not yet run on Colab**; MuseTalk command is a placeholder you must set |
| Admin token on the public API and UI | Done |

## Layout

```
app/
  api/        public API (routes.py) and worker API (worker_routes.py)
  core/       configuration from environment variables
  db/         SQLite schema and queries (store.py)
  services/   stage machine (state.py), photo checks, file storage, business rules
  ui/         Gradio interface, mounted at /ui
notebooks/    Colab notebook that runs the worker on a GPU
worker/
  main.py     polling loop, heartbeat, stage runner
  client.py   HTTP client for the worker API
  pipeline/   Piper, MuseTalk and FFmpeg stages
tests/        unit tests for the stage machine and the job queue (standard library only)
```

## Setup on Linux Mint

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # on Colab use requirements-worker.txt
cp .env.example .env   # then edit the values
set -a; source .env; set +a
```

External tools (install separately):

- **FFmpeg:** `sudo apt install ffmpeg`
- **Piper:** install the binary and download a voice model (`.onnx`). Set `PIPER_VOICE_MODEL` to its path.
- **MuseTalk:** clone the repository and its weights into `models/`. Set `MUSETALK_CMD` so that `{image}`, `{audio}` and `{out}` are replaced with the correct paths. Check the MuseTalk license for the weights before commercial use.

## Run

Terminal 1, API and UI:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/ui`.

Terminal 2, worker:

```bash
python -m worker.main
```

The worker needs the same `.env` (it reads `WORKER_TOKEN`, Piper, MuseTalk and FFmpeg settings) and `API_BASE_URL` pointing at the API.

## Tests

```bash
python -m unittest discover -s tests -t . -v
```

These tests need only the standard library. They cover the stage order, claim and lease rules, resume after a stop, and failure and retry.

## How a job survives interruptions

1. A job starts as `queued`. A worker claims it and it moves to `preprocessing`. The claim sets a lease (`WORKER_LEASE_SECONDS`).
2. The worker sends a heartbeat while it works, which renews the lease.
3. When a stage finishes, the worker uploads its output and advances the job to the next stage. The job record stores the artifact key.
4. If the worker stops, the lease expires and any worker can claim the job. It resumes at the stage it was in, and finished stages are not repeated.
5. A stage that fails marks the job `failed`. `POST /jobs/{id}/retry` puts it back at the failed stage.

Only the worker that holds the lease can advance or fail a job, so two workers never process the same job.

## Security

- Keep the API on Tailscale or your LAN. If a worker outside your network must reach it, set `ADMIN_TOKEN` first. It protects the public API (header `X-Admin-Token`) and the UI (basic auth, user `admin`).
- A quick Cloudflare Tunnel (`cloudflared tunnel --url http://127.0.0.1:8000`) exposes the whole app, including `/ui`. For real use, create a named tunnel whose ingress rules send only `/worker/*` to the API, and keep `/ui` and the public API inside your network.
- Workers authenticate with `WORKER_TOKEN` (header `X-Worker-Token`). Use a long random value.
- Workers can write only under `jobs/`. Avatar photos and voices are written by the API.
- Worker uploads are limited to 200 MB by declared Content-Length. Add a limit at the reverse proxy for chunked uploads.
- Consent is recorded when an avatar is created. Only create avatars from people who agreed in writing.

## Colab worker

The notebook installs `requirements-gpu.txt` (Coqui TTS for voice cloning). Coqui pins its own numpy and torch, so expect a long install and possible conflicts with Colab's preinstalled packages.

### Colab worker (details)

1. On your computer, set `ADMIN_TOKEN` and `WORKER_TOKEN` in `.env`, and start the API and a tunnel as above.
2. Upload `ar_JO-karim-medium.onnx` (or your Piper model) to Google Drive under `MyDrive/avatar-studio/models/`.
3. Open `notebooks/worker_colab.ipynb` in Colab, choose a GPU runtime, and run the cells in order.
4. In the MuseTalk cell, replace the placeholder `MUSETALK_CMD` with the command that works with your MuseTalk install. Test it on one image and one WAV before starting the worker.

If Colab disconnects, the job's lease expires after `WORKER_LEASE_SECONDS` and another worker resumes it at the same stage.

## Known limits

- The photo check uses a heuristic for a single frontal face. A photo without a face will reach MuseTalk and fail there.
- The script limit is `MAX_SCRIPT_CHARS` (characters). The audio length limit is checked after synthesis, so a long script fails only after the audio stage.
- XTTS needs a GPU for practical speed. On CPU it is very slow.
