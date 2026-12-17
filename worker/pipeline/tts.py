"""Speech helpers: sentence chunking, cloned-voice synthesis with XTTS-v2, WAV utilities.

The heavy imports (TTS, torch, numpy) happen inside functions, so the pure helpers
here can be tested with the standard library only.
"""

from __future__ import annotations

import re
import wave
from pathlib import Path

from app.core.config import settings

XTTS_SAMPLE_RATE = 24000
XTTS_LANGUAGE = "ar"
CHUNK_CHARS = 200
PAUSE_SECONDS = 0.15

_SENTENCE_END = re.compile(r"(?<=[.!?؟۔])\s+")
_model = None


def split_sentences(text: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    """Split text into chunks of at most max_chars, breaking at sentence ends first, then at spaces."""
    sentences = [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]
    chunks: list[str] = []
    buffer = ""
    for sentence in sentences:
        while len(sentence) > max_chars:
            cut = sentence.rfind(" ", 0, max_chars)
            if cut <= 0:
                cut = max_chars
            if buffer:
                chunks.append(buffer)
                buffer = ""
            chunks.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if not sentence:
            continue
        if buffer and len(buffer) + 1 + len(sentence) <= max_chars:
            buffer = f"{buffer} {sentence}"
        else:
            if buffer:
                chunks.append(buffer)
            buffer = sentence
    if buffer:
        chunks.append(buffer)
    return chunks


def wav_duration_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as wav:
        return wav.getnframes() / float(wav.getframerate())


def _load_model():
    global _model
    if _model is None:
        import torch
        from TTS.api import TTS

        device = "cuda" if torch.cuda.is_available() else "cpu"
        _model = TTS(settings.xtts_model).to(device)
    return _model


def synthesize_cloned(text: str, speaker_wav: Path, out: Path) -> None:
    """Clone the speaker in speaker_wav and speak the text. Writes 16-bit mono WAV to out."""
    import numpy as np

    model = _load_model()
    pause = np.zeros(int(XTTS_SAMPLE_RATE * PAUSE_SECONDS), dtype=np.float32)
    pieces = []
    for chunk in split_sentences(text):
        wav = model.tts(text=chunk, speaker_wav=str(speaker_wav), language=XTTS_LANGUAGE)
        pieces.append(np.asarray(wav, dtype=np.float32))
        pieces.append(pause)
    if not pieces:
        raise ValueError("no text to synthesize")
    audio = np.concatenate(pieces[:-1])
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")

    with wave.open(str(out), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(XTTS_SAMPLE_RATE)
        wav_file.writeframes(pcm.tobytes())
