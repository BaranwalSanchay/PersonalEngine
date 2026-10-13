"""Lazy local speech recognition through faster-whisper."""

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=2)
def model(name: str):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="auto", compute_type="default")


def transcribe_audio(path: Path, model_name: str) -> str:
    segments, _information = model(model_name).transcribe(
        str(path), beam_size=3, vad_filter=True
    )
    return " ".join(segment.text.strip() for segment in segments).strip()
