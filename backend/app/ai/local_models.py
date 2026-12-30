"""Fetch the pinned local speech and embedding models ahead of time.

Usage: python -m app.ai.local_models [--only embeddings|speech]

The application itself never downloads anything: without these files the local providers report
that they are unavailable. Only public model files are requested; nothing is uploaded.
"""

from __future__ import annotations

import argparse
import os
import sys

from app.ai.stt import WHISPER_REPOSITORY, WHISPER_REVISION
from app.embeddings.providers.local_e5 import E5_FILES, E5_REPOSITORY, E5_REVISION


def main(argv: list[str] | None = None) -> int:
    """Download the requested models into the shared Hugging Face cache."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=("embeddings", "speech"))
    only = parser.parse_args(argv).only
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        sys.stderr.write('Install the local AI packages first: pip install -e ".[local-ai]"\n')
        return 1
    if only != "speech":
        path = snapshot_download(
            E5_REPOSITORY, revision=E5_REVISION, allow_patterns=list(E5_FILES)
        )
        sys.stdout.write(f"embeddings: {path}\n")
    if only != "embeddings":
        path = snapshot_download(WHISPER_REPOSITORY, revision=WHISPER_REVISION)
        sys.stdout.write(f"speech: {path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
