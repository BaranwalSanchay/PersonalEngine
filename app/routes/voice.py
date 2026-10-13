"""Optional local voice transcription and capture preview."""

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.routes.capture import capture_text
from app.routes.web import local_user
from app.services.voice_service import transcribe_audio

router = APIRouter()
MAX_AUDIO_BYTES = 10 * 1024 * 1024
FORMATS = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
}


def valid_header(mime: str, head: bytes) -> bool:
    if mime == "audio/webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if mime == "audio/ogg":
        return head.startswith(b"OggS")
    if mime == "audio/mp4":
        return head[4:8] == b"ftyp"
    if mime in ("audio/wav", "audio/x-wav"):
        return head.startswith(b"RIFF") and head[8:12] == b"WAVE"
    if mime == "audio/mpeg":
        return head.startswith(b"ID3") or head[:1] == b"\xff"
    return False


@router.post("/api/voice/transcribe")
async def transcribe(
    audio: UploadFile = File(...), session: Session = Depends(get_session)
):
    settings = get_settings()
    if not settings.enable_voice:
        raise HTTPException(404, "Voice capture is disabled")
    user = local_user(session)
    mime = (audio.content_type or "").split(";", 1)[0].lower()
    extension = FORMATS.get(mime)
    if extension is None:
        raise HTTPException(415, "Choose a supported audio recording")
    try:
        with tempfile.TemporaryDirectory(prefix="voice-") as directory:
            path = Path(directory) / f"capture{extension}"
            total = 0
            head = b""
            with path.open("wb") as output:
                while chunk := await audio.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_AUDIO_BYTES:
                        raise HTTPException(413, "Recording exceeds 10 MB")
                    if len(head) < 12:
                        head += chunk[: 12 - len(head)]
                    output.write(chunk)
            if not valid_header(mime, head):
                raise HTTPException(415, "Recording format does not match its type")
            try:
                transcript = await run_in_threadpool(
                    transcribe_audio, path, settings.whisper_model
                )
            except Exception as error:
                raise HTTPException(
                    503, "Local transcription is unavailable; check the speech model"
                ) from error
        if not transcript:
            raise HTTPException(422, "No speech was detected")
        if len(transcript) > 5000:
            raise HTTPException(422, "Transcript is too long for Quick Add")
        result = capture_text(session, user, transcript, "voice", False)
        return {"transcript": transcript, "preview": result["preview"]}
    finally:
        await audio.close()
