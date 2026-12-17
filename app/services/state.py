"""Job stage machine. Pure logic with no I/O, so it can be tested without a database.

A job's status is the stage it is in right now. A worker runs the work for the
current stage, uploads its output as an artifact, and advances to the next stage.
Because every finished stage stores its artifact, a job that was interrupted
(quota ended, machine slept) resumes at the stage it stopped in.
"""

from __future__ import annotations

QUEUED = "queued"
PREPROCESSING = "preprocessing"
GENERATING_AUDIO = "generating_audio"
GENERATING_VIDEO = "generating_video"
MERGING = "merging"
DONE = "done"
FAILED = "failed"

PIPELINE = (QUEUED, PREPROCESSING, GENERATING_AUDIO, GENERATING_VIDEO, MERGING, DONE)
WORK_STAGES = (PREPROCESSING, GENERATING_AUDIO, GENERATING_VIDEO, MERGING)
CLAIMABLE = (QUEUED, *WORK_STAGES)
TERMINAL = (DONE, FAILED)

# Artifact names a worker may report. Each one is produced by one stage.
ARTIFACT_NAMES = frozenset({"reference_image", "audio", "lipsync_video", "output"})


class InvalidTransition(Exception):
    """Raised when a status change is not allowed by the pipeline."""


def next_stage(status: str) -> str:
    if status not in PIPELINE or status == DONE:
        raise InvalidTransition(f"لا توجد مرحلة تالية للحالة {status}")
    return PIPELINE[PIPELINE.index(status) + 1]


def validate_transition(current: str, target: str) -> None:
    if current in TERMINAL:
        raise InvalidTransition(f"لا يمكن تغيير مهمة في حالة {current}")
    if target == FAILED:
        return
    if target != next_stage(current):
        raise InvalidTransition(f"انتقال غير مسموح من {current} إلى {target}")
