"""A voice upload must never be read into memory beyond the size limit."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from app.core.config import Settings
from app.main import create_app


def test_large_voice_upload_is_refused_without_reading_all_of_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings.for_testing(stt_provider="mock")
    read = UploadFile.read
    sizes: list[int] = []

    async def spy(self: UploadFile, size: int = -1) -> bytes:
        data = await read(self, size)
        sizes.append(len(data))
        return data

    monkeypatch.setattr(UploadFile, "read", spy)
    limit = settings.stt_max_file_bytes
    with TestClient(create_app(settings=settings)) as client:
        answer = client.post(
            "/api/v1/intake/voice/transcribe",
            files={"file": ("voice.ogg", b"x" * (limit + 1_000_000), "audio/ogg")},
        )
    assert answer.status_code == 422
    assert answer.json()["code"] == "audio_too_large"
    assert sizes == [limit + 1]
