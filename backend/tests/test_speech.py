"""Hold-to-talk: what recordings are accepted, who may send them, and
that nothing said is kept. The model is replaced by a fake."""

import io
import logging
import wave
from contextlib import asynccontextmanager

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.rate_limit import speech_limiter
from app.auth.branch_access import BranchScope
from app.core.config import settings
from app.main import create_app
from app.services import speech_service
from app.services.speech_service import LocalWhisper, SpeechBusyError, SpeechError
from tests.conftest import make_user

URL = "/api/v1/speech/transcribe"
WAV = {"Content-Type": "audio/wav"}


@asynccontextmanager
async def no_runtime(app):
    yield


def recording(seconds: float = 1.0, rate: int = 16_000, channels: int = 1, width: int = 2) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setframerate(rate)
        file.setnchannels(channels)
        file.setsampwidth(width)
        file.writeframes(bytes(int(seconds * rate) * channels * width))
    return out.getvalue()


class FakeTranscriber:
    def __init__(self):
        self.heard: list[tuple[int, list[str]]] = []
        self.fail_with: Exception | None = None

    def transcribe(self, samples, names):
        if self.fail_with:
            raise self.fail_with
        self.heard.append((len(samples), names))
        return "Revenue in Kochi?"


@pytest.fixture
def model(monkeypatch):
    fake = FakeTranscriber()
    monkeypatch.setattr(speech_service, "get_transcriber", lambda: fake)
    monkeypatch.setattr(
        speech_service,
        "branch_names",
        lambda _db, scope: ["Kochi", "Pune"] if scope.all_branches else ["Kochi"],
    )
    return fake


@pytest.fixture
def client():
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: make_user("sales")
    speech_limiter.reset()
    with TestClient(app) as client:
        yield client
    speech_limiter.reset()


def test_a_recording_becomes_words_and_is_not_logged(client, model, caplog):
    with caplog.at_level(logging.DEBUG):
        response = client.post(URL, content=recording(), headers=WAV)
    assert response.status_code == 200
    assert response.json() == {"text": "Revenue in Kochi?"}
    assert model.heard == [(16_000, ["Kochi", "Pune"])]
    assert "Revenue in Kochi" not in caplog.text


def test_only_branches_the_person_may_see_are_hinted(client, model):
    user = make_user("sales", branch_scope=BranchScope.only([1]))
    client.app.dependency_overrides[get_current_user] = lambda: user
    client.post(URL, content=recording(), headers=WAV)
    assert model.heard[0][1] == ["Kochi"]


def test_signing_in_is_required(model):
    with TestClient(create_app(no_runtime)) as client:
        assert client.post(URL, content=recording(), headers=WAV).status_code == 401
        assert client.get("/api/v1/speech").status_code == 401


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (b"not audio", 400),
        (b"", 400),
        (recording()[:30], 400),
        (recording(rate=44_100), 400),
        (recording(channels=2), 400),
        (recording(width=1), 400),
        (recording(seconds=0.1), 400),
        (recording(seconds=30.05), 413),
        (recording(seconds=60), 413),
    ],
)
def test_other_recordings_are_refused(client, model, data, status):
    assert client.post(URL, content=data, headers=WAV).status_code == status
    assert model.heard == []


def test_only_wav_is_accepted(client, model):
    response = client.post(URL, content=recording(), headers={"Content-Type": "audio/webm"})
    assert response.status_code == 415


def test_a_full_length_recording_fits_the_web_servers_limit():
    assert speech_service.max_bytes() < 1024 * 1024
    assert len(speech_service.read_wav(recording(seconds=30))) == 480_000


def test_busy_and_broken_models_say_so_plainly(client, model):
    model.fail_with = SpeechBusyError()
    busy = client.post(URL, content=recording(), headers=WAV)
    assert (busy.status_code, busy.headers["Retry-After"]) == (503, "5")

    model.fail_with = RuntimeError("secret detail")
    broken = client.post(URL, content=recording(), headers=WAV)
    assert broken.status_code == 500
    assert "secret" not in broken.text


def test_talking_is_limited_per_person(client, model, monkeypatch):
    monkeypatch.setattr(speech_limiter, "per_minute", 1)
    assert client.post(URL, content=recording(), headers=WAV).status_code == 200
    assert client.post(URL, content=recording(), headers=WAV).status_code == 429


@pytest.mark.parametrize(
    ("provider", "name"), [("off", "x"), ("local", "nexora-test/no-such-model")]
)
def test_without_a_model_the_app_is_told(client, monkeypatch, provider, name):
    monkeypatch.setattr(settings, "SPEECH_PROVIDER", provider)
    monkeypatch.setattr(settings, "SPEECH_MODEL", name)
    speech_service._build.cache_clear()
    assert client.get("/api/v1/speech").json() == {"available": False, "max_seconds": 30}
    assert client.post(URL, content=recording(), headers=WAV).status_code == 503


def test_one_recording_at_a_time(monkeypatch):
    monkeypatch.setattr(settings, "SPEECH_MAX_WAIT_SECONDS", 0.01)
    whisper = LocalWhisper("unused")
    with whisper._lock, pytest.raises(SpeechBusyError):
        whisper.transcribe(np.zeros(16_000, np.float32), [])


def test_samples_are_scaled():
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setparams((1, 2, 16_000, 0, "NONE", ""))
        file.writeframes(np.full(16_000, -32768, "<i2").tobytes())
    assert speech_service.read_wav(out.getvalue()).min() == -1
    with pytest.raises(SpeechError):
        speech_service.read_wav(b"RIFF")
