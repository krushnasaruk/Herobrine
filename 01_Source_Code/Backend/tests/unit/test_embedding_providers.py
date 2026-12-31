"""Unit tests for DUP-02 embedding provider factory fail-closed local_disk support."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.embeddings.providers.base import EmbeddingProviderUnavailableError
from app.embeddings.providers.factory import (
    UnavailableEmbeddingProvider,
    build_embedding_provider,
)


@pytest.mark.asyncio
async def test_mock_embedding_provider_returns_configured_dimensions() -> None:
    settings = Settings.for_testing(embedding_provider="mock", embedding_dimensions=384)
    provider = build_embedding_provider(settings)
    vec = await provider.generate_embedding("Water leak near Ward 3")
    assert len(vec) == 384


@pytest.mark.asyncio
async def test_disabled_embedding_provider_fails_closed() -> None:
    settings = Settings.for_testing(embedding_provider="disabled")
    provider = build_embedding_provider(settings)
    assert isinstance(provider, UnavailableEmbeddingProvider)
    with pytest.raises(EmbeddingProviderUnavailableError):
        await provider.generate_embedding("test")


@pytest.mark.asyncio
async def test_local_disk_embedding_provider_fails_closed_when_missing() -> None:
    from app.embeddings.providers.local_disk import LocalDiskEmbeddingProvider

    settings = Settings.for_testing(
        embedding_provider="local_disk",
        embedding_local_model_dir="/nonexistent/local/model/dir",
    )
    provider = build_embedding_provider(settings)
    assert isinstance(provider, LocalDiskEmbeddingProvider)
    with pytest.raises(EmbeddingProviderUnavailableError) as exc_info:
        await provider.generate_embedding("test")
    assert exc_info.value.code == "local_embedding_model_missing"


@pytest.mark.asyncio
async def test_local_disk_embedding_provider_rejects_empty_dir() -> None:
    settings = Settings.for_testing(
        embedding_provider="local_disk",
        embedding_local_model_dir="   ",
    )
    provider = build_embedding_provider(settings)
    assert isinstance(provider, UnavailableEmbeddingProvider)
    with pytest.raises(EmbeddingProviderUnavailableError):
        await provider.generate_embedding("test")
