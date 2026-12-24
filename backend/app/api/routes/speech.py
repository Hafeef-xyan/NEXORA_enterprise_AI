"""Hold-to-talk: a short recording in, its words out. The words go back
to the question box for the person to check; nothing is asked here."""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import get_current_user
from app.api.rate_limit import speech_rate_limit
from app.api.schemas.speech import SpeechStatus, Transcript
from app.auth.context import UserContext
from app.core.config import settings
from app.services import speech_service
from app.services.speech_service import SpeechBusyError, SpeechError, SpeechUnavailableError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/speech", tags=["Speech"])

WAV = "audio/wav"


@router.get("", response_model=SpeechStatus)
async def speech_status(_user: UserContext = Depends(get_current_user)):
    """Whether to offer the talk button, and how long it may record."""

    return {
        "available": await asyncio.to_thread(speech_service.available),
        "max_seconds": settings.SPEECH_MAX_SECONDS,
    }


async def _recording(request: Request) -> bytes:
    """The body, refused as soon as it is over the limit."""

    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != WAV:
        raise HTTPException(status_code=415, detail=f"Send the recording as {WAV}.")
    limit = speech_service.max_bytes()
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(status_code=413, detail="The recording is too long.")
    return bytes(data)


@router.post(
    "/transcribe",
    response_model=Transcript,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {WAV: {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def transcribe(
    request: Request,
    user: UserContext = Depends(speech_rate_limit),
):
    """The words in a 16 kHz, mono, 16-bit WAV recording.

    Neither the recording nor its words are stored or logged."""

    data = await _recording(request)
    try:
        text = await asyncio.to_thread(speech_service.transcribe, data, user.branch_scope)
    except SpeechError as error:
        raise HTTPException(status_code=error.status, detail=error.message) from error
    except SpeechUnavailableError:
        raise HTTPException(
            status_code=503, detail="Speech is not available. Please type your question."
        ) from None
    except SpeechBusyError:
        raise HTTPException(
            status_code=503,
            detail="NEXORA is listening to others right now. Please try again shortly.",
            headers={"Retry-After": "5"},
        ) from None
    except Exception:
        logger.exception("Speech to text failed")
        raise HTTPException(
            status_code=500, detail="The recording could not be turned into text."
        ) from None
    return {"text": text}
