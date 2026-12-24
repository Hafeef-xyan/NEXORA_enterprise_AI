"""The local speech-to-text model (SPEECH_PROVIDER=local).

    python -m app.cli.speech download     # get SPEECH_MODEL, once
    python -m app.cli.speech try a.wav    # what it hears, and how fast

The API never downloads it: without it, the talk button is not shown.
"""

import argparse
import time
from pathlib import Path

from app.auth.branch_access import BranchScope
from app.core.config import settings
from app.services import speech_service


def download() -> None:
    if settings.SPEECH_PROVIDER != "local":
        print(f"SPEECH_PROVIDER is {settings.SPEECH_PROVIDER}: no local model needed.")
        return
    from faster_whisper.utils import download_model

    print(f"{settings.SPEECH_MODEL}: {download_model(settings.SPEECH_MODEL)}")


def try_file(path: Path) -> None:
    data = path.read_bytes()
    # Twice: the first run also loads the model.
    for run in ("first run", "after that"):
        started = time.perf_counter()
        words = speech_service.transcribe(data, BranchScope.all())
        print(f"{run}: {time.perf_counter() - started:.1f} s  {words!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("download")
    commands.add_parser("try").add_argument("file", type=Path)
    arguments = parser.parse_args()
    if arguments.command == "download":
        download()
    else:
        try_file(arguments.file)


if __name__ == "__main__":
    main()
