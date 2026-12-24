from pydantic import BaseModel


class SpeechStatus(BaseModel):
    # Whether the server can turn speech into text now.
    available: bool
    max_seconds: int


class Transcript(BaseModel):
    # Empty when nothing was said.
    text: str
