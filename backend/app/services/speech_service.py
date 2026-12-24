"""Speech to text, for the hold-to-talk button.

One seam, `Transcriber`: the rest of the app hands it a checked
recording and gets words back. SPEECH_PROVIDER picks who does the work:

local  Whisper on this machine's processor (the GPU belongs to the
       answer models). For development. The model is never downloaded
       while the API runs: `python -m app.cli.speech download`.
off    no speech; the app shows no talk button.

To use an external API in production, add a class with the same
`transcribe` and name it in `_build`. Recordings then leave your
infrastructure, so say so to the people using it.

A recording lives in memory for the length of the request. Neither it
nor its words are stored or logged here; the question is only kept once
the person sends it, like a typed one.
"""

import io
import logging
import threading
import wave
from functools import lru_cache
from typing import Any, Protocol

import numpy as np

from app.auth.branch_access import BranchScope, branch_names
from app.core.config import settings
from app.database.connection import SessionLocal

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
SAMPLE_BYTES = 2
# Room for the WAV header and any extra chunks a client writes.
HEADER_ALLOWANCE = 4096
# Shorter than this is a slip of the finger, not a word.
MIN_SECONDS = 0.3
# Whisper reads a hint of about 200 tokens at most.
MAX_HINT_NAMES = 25


class SpeechError(Exception):
    """The recording can't be used. The message is for the person."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class SpeechUnavailableError(Exception):
    """No speech model here: turned off, or not downloaded."""


class SpeechBusyError(Exception):
    """Other recordings are still being worked on."""


class Transcriber(Protocol):
    def transcribe(self, samples: np.ndarray, names: list[str]) -> str:
        """The words in 16 kHz mono samples (-1 to 1). `names` are
        proper nouns likely to come up."""


def max_bytes() -> int:
    return settings.SPEECH_MAX_SECONDS * SAMPLE_RATE * SAMPLE_BYTES + HEADER_ALLOWANCE


def read_wav(data: bytes) -> np.ndarray:
    """Samples of a 16 kHz, mono, 16-bit WAV. The browser converts to
    this one plain format, so no media decoder here ever parses a file
    somebody sent."""

    try:
        with wave.open(io.BytesIO(data)) as recording:
            layout = (
                recording.getframerate(),
                recording.getnchannels(),
                recording.getsampwidth(),
            )
            frames = recording.readframes(recording.getnframes())
    except (wave.Error, EOFError, ValueError) as error:
        raise SpeechError(400, "The recording could not be read.") from error
    if layout != (SAMPLE_RATE, 1, SAMPLE_BYTES) or len(frames) % SAMPLE_BYTES:
        raise SpeechError(400, "The recording must be 16 kHz, mono, 16-bit WAV.")

    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768
    if len(samples) < MIN_SECONDS * SAMPLE_RATE:
        raise SpeechError(400, "The recording is too short.")
    if len(samples) > settings.SPEECH_MAX_SECONDS * SAMPLE_RATE:
        raise SpeechError(413, "The recording is too long.")
    return samples


class LocalWhisper:
    """Whisper through CTranslate2, one recording at a time."""

    def __init__(self, path: str):
        self._path = path
        self._model: Any = None
        self._lock = threading.Lock()

    def transcribe(self, samples: np.ndarray, names: list[str]) -> str:
        if not self._lock.acquire(timeout=settings.SPEECH_MAX_WAIT_SECONDS):
            raise SpeechBusyError
        try:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self._path,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=settings.SPEECH_CPU_THREADS,
                )
            segments, _ = self._model.transcribe(
                samples,
                language="en",
                beam_size=1,
                without_timestamps=True,
                condition_on_previous_text=False,
                # Silence gives nothing back, not invented words.
                vad_filter=True,
                initial_prompt=_hint(names),
            )
            # The work happens while the segments are read.
            return " ".join(segment.text.strip() for segment in segments).strip()
        finally:
            self._lock.release()


def _hint(names: list[str]) -> str:
    """Names Whisper would otherwise spell by ear ("Ka Chi")."""

    hint = "A question for NEXORA"
    return f"{hint} about {', '.join(names[:MAX_HINT_NAMES])}." if names else f"{hint}."


@lru_cache(maxsize=1)
def _build() -> Transcriber:
    from faster_whisper.utils import download_model

    try:
        path = download_model(settings.SPEECH_MODEL, local_files_only=True)
    except Exception as error:
        raise SpeechUnavailableError(
            f"speech model {settings.SPEECH_MODEL} is not downloaded: "
            "python -m app.cli.speech download"
        ) from error
    return LocalWhisper(path)


def get_transcriber() -> Transcriber:
    if settings.SPEECH_PROVIDER == "off":
        raise SpeechUnavailableError("SPEECH_PROVIDER is off")
    return _build()


def available() -> bool:
    try:
        get_transcriber()
    except SpeechUnavailableError as error:
        logger.info("Hold-to-talk is off: %s", error)
        return False
    return True


def transcribe(data: bytes, scope: BranchScope) -> str:
    """The words in a WAV recording. Blocking: call it in a thread."""

    transcriber = get_transcriber()
    samples = read_wav(data)
    # Only branches this person may see: a hint can surface in the text.
    with SessionLocal() as db:
        names = branch_names(db, scope)
    return transcriber.transcribe(samples, names)
