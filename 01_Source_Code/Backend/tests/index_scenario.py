"""The re-index story both stores must satisfy: interrupt, resume, switch, never mix, restore."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence

import pytest

from app.api.container import ServiceContainer
from app.embeddings.providers.base import EmbeddingProviderUnavailableError
from app.embeddings.providers.mock import MockEmbeddingProvider
from app.embeddings.services.embedding_service import EmbeddingService
from app.historical.services.duplicate_detection_service import DuplicateDetectionService
from app.historical.services.import_service import HistoricalImportService
from app.historical.services.retrieval_service import HistoricalRetrievalService
from app.schemas.historical import EmbeddingRebuildRequest
from tests.official_seed import seed_official

QUERY = "garbage has not been collected"


class SwitchableProvider(MockEmbeddingProvider):
    """A second embedding model that can be cut off after a number of calls."""

    def __init__(self, *, stop_after: int | None = None) -> None:
        super().__init__(model_name="model-b", dimensions=384)
        self.stop_after = stop_after
        self.embedded = 0

    async def generate_embeddings(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        if self.stop_after is not None and self.embedded >= self.stop_after:
            raise EmbeddingProviderUnavailableError()
        self.embedded += len(texts)
        return await super().generate_embeddings(texts)


def with_provider(container: ServiceContainer, provider: MockEmbeddingProvider) -> ServiceContainer:
    """The same stores behind services configured for another embedding model."""
    embedding = EmbeddingService(
        provider=provider,
        audit_sink=container.audit_sink,
        clock=container.clock,
        settings=container.settings,
    )
    shared = {
        "historical_repo": container.historical_repository,
        "embedding_service": embedding,
        "audit_sink": container.audit_sink,
        "clock": container.clock,
        "settings": container.settings,
        "master_repo": container.master_data_repository,
    }
    return dataclasses.replace(
        container,
        embedding_service=embedding,
        historical_import_service=HistoricalImportService(
            **shared,  # type: ignore[arg-type]
            transaction_manager=container.transaction_manager,
        ),
        historical_retrieval_service=HistoricalRetrievalService(**shared),  # type: ignore[arg-type]
        duplicate_detection_service=DuplicateDetectionService(
            **shared,  # type: ignore[arg-type]
            complaint_repo=container.complaint_repository,
        ),
    )


async def _found(container: ServiceContainer) -> int:
    package = await container.historical_retrieval_service.retrieve_evidence(
        query_text=QUERY, actor_id="test", category_code="c006"
    )
    return package.result_count


async def run_reindex_scenario(container: ServiceContainer) -> None:
    """Move 800 official cases from one model to another through a failure, then back."""
    await seed_official(container, history=True)
    old_model = container.embedding_service.model_name
    assert await _found(container) > 0
    request = EmbeddingRebuildRequest(target="historical")

    # The new model stops part-way: the index in use is untouched and still answers.
    provider = SwitchableProvider(stop_after=400)
    new = with_provider(container, provider)
    with pytest.raises(EmbeddingProviderUnavailableError):
        await new.historical_import_service.rebuild_embeddings(request, actor_id="test")
    staged = await container.historical_repository.list_staged_versions("historical", "model-b")
    assert 0 < len(staged) < 800
    versions = await container.historical_repository.get_historical_embedding_hashes()
    assert {model for _, model in versions.values()} == {old_model}
    assert await _found(container) > 0
    # The new model has no active vectors yet, and never borrows the old model's.
    provider.stop_after = None
    assert await _found(new) == 0

    # The second run continues with what is missing, then switches everything at once.
    provider.embedded = 0
    done = await new.historical_import_service.rebuild_embeddings(request, actor_id="test")
    assert done.rebuilt_count == 800
    assert provider.embedded == 800 - len(staged)
    versions = await container.historical_repository.get_historical_embedding_hashes()
    assert len(versions) == 800
    assert {model for _, model in versions.values()} == {"model-b"}
    assert await _found(new) > 0
    assert await _found(container) == 0

    # Running it again has nothing to do.
    provider.embedded = 0
    again = await new.historical_import_service.rebuild_embeddings(request, actor_id="test")
    assert (again.rebuilt_count, again.reused_count, provider.embedded) == (0, 800, 0)

    # The earlier vectors were kept, so going back needs no model at all.
    restored = await container.historical_import_service.restore_embeddings(
        "historical", old_model, actor_id="test"
    )
    assert restored == 800
    assert await _found(container) > 0
    assert await _found(new) == 0
