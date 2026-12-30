"""Case memory: staged re-indexing, model separation, and how text is prepared for e5."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from app.api.container import build_default_container
from app.core.config import Settings
from app.core.errors import ConflictError
from app.embeddings.providers.factory import build_embedding_provider
from app.embeddings.providers.local_e5 import LocalE5EmbeddingProvider
from app.embeddings.providers.mock import MockEmbeddingProvider
from app.schemas.historical import EmbeddingRebuildRequest
from tests.index_scenario import run_reindex_scenario, with_provider
from tests.official_seed import seed_official

pytestmark = pytest.mark.unit


class SemanticStub(MockEmbeddingProvider):
    """Records what is embedded as a query and what as stored text."""

    similarity_floor = 0.5

    def __init__(self) -> None:
        super().__init__(model_name="semantic-stub", dimensions=384)
        self.queries: list[str] = []
        self.passages: list[str] = []

    async def generate_embeddings(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        self.passages.extend(texts)
        return await super().generate_embeddings(texts)

    async def generate_query_embeddings(
        self, texts: Sequence[str]
    ) -> tuple[tuple[float, ...], ...]:
        self.queries.extend(texts)
        return await super().generate_embeddings(texts)


def _container() -> Any:
    return build_default_container(Settings.for_testing(persistence_backend="memory"))


async def test_reindex_resumes_switches_at_once_and_can_be_undone() -> None:
    await run_reindex_scenario(_container())


async def test_restoring_an_unknown_model_changes_nothing() -> None:
    container = _container()
    with pytest.raises(ConflictError):
        await container.historical_import_service.restore_embeddings(
            "historical", "never-used", actor_id="test"
        )


async def test_semantic_model_gets_category_wording_and_separate_query_text() -> None:
    container = _container()
    await seed_official(container, history=True, embeddings=False)
    stub = SemanticStub()
    semantic = with_provider(container, stub)
    await semantic.historical_import_service.rebuild_embeddings(
        EmbeddingRebuildRequest(target="historical"), actor_id="test"
    )
    assert stub.queries == []
    assert len(stub.passages) == 800
    waste = [t for t in stub.passages if t.startswith("Sanitation and Waste: Missed waste")]
    assert waste

    await semantic.historical_retrieval_service.retrieve_evidence(
        query_text="कचरा उचललेला नाही", actor_id="test", category_code="c006"
    )
    assert len(stub.queries) == 1
    assert stub.queries[0].startswith("Sanitation and Waste: Missed waste")
    assert "c006" not in stub.queries[0]


def test_similarity_is_rescaled_from_the_models_own_floor() -> None:
    service = with_provider(_container(), SemanticStub()).embedding_service
    assert service.calibrate(0.4) == 0.0
    assert service.calibrate(0.5) == 0.0
    assert service.calibrate(0.75) == pytest.approx(0.5)
    assert service.calibrate(1.0) == 1.0
    assert service.calibrate(service.raw_cutoff(0.35)) == pytest.approx(0.35)
    plain = _container().embedding_service
    assert (plain.calibrate(0.4), plain.raw_cutoff(0.35)) == (0.4, 0.35)


def test_local_e5_is_selected_by_name_and_names_its_exact_version() -> None:
    provider = build_embedding_provider(Settings.for_testing(embedding_provider="local_e5"))
    assert isinstance(provider, LocalE5EmbeddingProvider)
    assert provider.model_name == "intfloat/multilingual-e5-small@614241f622f5"
    assert provider.dimensions == 384
