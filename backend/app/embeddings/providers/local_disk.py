"""Disk-backed offline multilingual embedding provider with zero automatic downloads."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.embeddings.providers.base import EmbeddingProviderUnavailableError


class LocalDiskEmbeddingProvider:
    """Loads a pre-downloaded sentence-transformers model strictly from a local directory.

    Never downloads models from the network. Fails closed with
    `EmbeddingProviderUnavailableError` if the directory, model files, runtime package,
    or configured vector dimension does not match.
    """

    def __init__(
        self,
        *,
        model_dir: str,
        model_name: str,
        dimensions: int,
        provider_name: str = "local_disk",
    ) -> None:
        self._model_dir = Path(model_dir)
        self._model_name = model_name
        self._dimensions = dimensions
        self._provider_name = provider_name
        self._model: Any = None
        self._lock = asyncio.Lock()

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _validate_directory(self) -> None:
        if not self._model_dir.is_dir():
            raise EmbeddingProviderUnavailableError(
                f"Local embedding model directory '{self._model_dir}' does not exist.",
                code="local_embedding_model_missing",
            )
        has_config = any(
            (self._model_dir / name).is_file()
            for name in ("config.json", "modules.json", "sentence_bert_config.json")
        )
        if not has_config:
            raise EmbeddingProviderUnavailableError(
                f"Local embedding model directory '{self._model_dir}' is missing model metadata "
                "(expected config.json or modules.json).",
                code="local_embedding_model_invalid",
            )

    def _load_model_sync(self) -> Any:
        self._validate_directory()
        try:
            from sentence_transformers import (  # type: ignore[import-not-found]
                SentenceTransformer,
            )
        except ImportError as exc:
            raise EmbeddingProviderUnavailableError(
                "sentence-transformers is not installed in this Python environment.",
                code="local_embedding_runtime_unavailable",
            ) from exc
        try:
            model = SentenceTransformer(
                str(self._model_dir),
                local_files_only=True,
                trust_remote_code=False,
            )
        except Exception as exc:
            raise EmbeddingProviderUnavailableError(
                f"Failed to load offline embedding model from '{self._model_dir}': {exc}",
                code="local_embedding_load_failed",
            ) from exc
        reported_dim = getattr(model, "get_sentence_embedding_dimension", lambda: None)()
        if reported_dim is not None and int(reported_dim) != self._dimensions:
            raise EmbeddingProviderUnavailableError(
                f"Local model dimension {reported_dim} does not match configured "
                f"embedding_dimensions={self._dimensions}.",
                code="local_embedding_dimension_mismatch",
            )
        return model

    async def _ensure_loaded(self) -> Any:
        if self._model is not None:
            return self._model
        async with self._lock:
            if self._model is None:
                self._model = await asyncio.to_thread(self._load_model_sync)
        return self._model

    @staticmethod
    def _normalize(vector: Sequence[float]) -> tuple[float, ...]:
        norm = math.sqrt(sum(float(v) * float(v) for v in vector))
        if norm <= 0.0:
            return tuple(0.0 for _ in vector)
        return tuple(round(float(v) / norm, 8) for v in vector)

    async def generate_embedding(self, text: str) -> tuple[float, ...]:
        return (await self.generate_embeddings([text]))[0]

    async def generate_embeddings(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        if not texts:
            return ()
        model = await self._ensure_loaded()
        raw_vectors = await asyncio.to_thread(
            model.encode,
            list(texts),
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        results: list[tuple[float, ...]] = []
        for raw in raw_vectors:
            vec = self._normalize([float(x) for x in raw])
            if len(vec) != self._dimensions:
                raise EmbeddingProviderUnavailableError(
                    f"Encoded vector length {len(vec)} != configured {self._dimensions}.",
                    code="local_embedding_dimension_mismatch",
                )
            results.append(vec)
        return tuple(results)
