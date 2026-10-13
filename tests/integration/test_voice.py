from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.models import CaptureRecord, Task
from app.routes import voice

WAV = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 48


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'voice.db').as_posix()}"
    )
    monkeypatch.setenv("ENABLE_REMINDER_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_RECURRENCE_SCHEDULER", "false")
    monkeypatch.setenv("ENABLE_VOICE", "true")
    get_settings.cache_clear()
    get_engine.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as test_client:
        yield test_client
    get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_voice_returns_editable_preview_without_saving_audio_or_task(
    client, monkeypatch, tmp_path
):
    saved_paths = []
    original = voice.tempfile.TemporaryDirectory

    def temporary_directory(*args, **kwargs):
        kwargs["dir"] = tmp_path
        context = original(*args, **kwargs)
        saved_paths.append(Path(context.name))
        return context

    def fake_transcribe(path, model_name):
        assert Path(path).exists()
        assert model_name == "small"
        return "Call professor tomorrow 8 AM"

    monkeypatch.setattr(voice.tempfile, "TemporaryDirectory", temporary_directory)
    monkeypatch.setattr(voice, "transcribe_audio", fake_transcribe)
    response = client.post(
        "/api/voice/transcribe", files={"audio": ("note.wav", WAV, "audio/wav")}
    )
    assert response.status_code == 200
    assert response.json()["transcript"] == "Call professor tomorrow 8 AM"
    assert response.json()["preview"]["title"] == "Call professor"
    assert saved_paths and all(not path.exists() for path in saved_paths)
    with Session(get_engine()) as session:
        assert session.scalar(select(Task)) is None
        assert session.scalar(select(CaptureRecord)) is None
    saved = client.post(
        "/api/capture/save",
        json={
            "preview": response.json()["preview"],
            "source": "voice",
            "reviewed": True,
        },
    )
    assert saved.status_code == 200
    with Session(get_engine()) as session:
        assert session.get(Task, saved.json()["id"]).source == "voice"


def test_voice_validation_and_failure_cleanup(client, monkeypatch):
    bad = client.post(
        "/api/voice/transcribe",
        files={"audio": ("note.wav", b"not audio", "audio/wav")},
    )
    assert bad.status_code == 415
    too_large = client.post(
        "/api/voice/transcribe",
        files={
            "audio": ("note.wav", WAV + b"x" * (voice.MAX_AUDIO_BYTES + 1), "audio/wav")
        },
    )
    assert too_large.status_code == 413
    monkeypatch.setattr(voice, "transcribe_audio", lambda *_args: "")
    empty = client.post(
        "/api/voice/transcribe", files={"audio": ("note.wav", WAV, "audio/wav")}
    )
    assert empty.status_code == 422
    monkeypatch.setattr(
        voice, "transcribe_audio", lambda *_args: (_ for _ in ()).throw(RuntimeError())
    )
    failed = client.post(
        "/api/voice/transcribe", files={"audio": ("note.wav", WAV, "audio/wav")}
    )
    assert failed.status_code == 503


def test_voice_is_disabled_by_default(client, monkeypatch):
    monkeypatch.setenv("ENABLE_VOICE", "false")
    get_settings.cache_clear()
    response = client.post(
        "/api/voice/transcribe", files={"audio": ("note.wav", WAV, "audio/wav")}
    )
    assert response.status_code == 404
    assert 'id="voice-start"' not in client.get("/quick-add").text
