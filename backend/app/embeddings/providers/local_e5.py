"""Offline multilingual-e5 embeddings on this machine's CPU through ONNX Runtime."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from app.core.logging import APP_LOGGER_NAME
from app.embeddings.providers.base import (
    EmbeddingProviderError,
    EmbeddingProviderUnavailableError,
)

_e5_logger = logging.getLogger(f"{APP_LOGGER_NAME}.embeddings.local_e5")

E5_REPOSITORY = "intfloat/multilingual-e5-small"
E5_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
E5_FILES = ("onnx/model.onnx", "tokenizer.json")
E5_DIMENSIONS = 384
E5_MAX_TOKENS = 512
# e5 gives unrelated texts a cosine near 0.79 (the median over the organisers' history), so
# raw values cannot be read against this project's thresholds. Rescaling from this floor
# puts the default 0.35 retrieval minimum at a cosine of 0.86, which on two sets of Marathi,
# Hindi and English queries kept every relevant case and about 0.3% of the unrelated ones.
E5_SIMILARITY_FLOOR = 0.785


@lru_cache(maxsize=1)
def _load_e5(repository: str, revision: str) -> tuple[Any, Any, threading.Lock]:
    """Load the pinned model from the local cache; a request never triggers a download."""
    import onnxruntime  # type: ignore[import-untyped]
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    model_path, tokenizer_path = (
        hf_hub_download(repository, name, revision=revision, local_files_only=True)
        for name in E5_FILES
    )
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    session = onnxruntime.InferenceSession(
        model_path, sess_options=options, providers=["CPUExecutionProvider"]
    )
    tokenizer = Tokenizer.from_file(tokenizer_path)
    tokenizer.enable_truncation(max_length=E5_MAX_TOKENS)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")  # noqa: S106 - a padding symbol
    return session, tokenizer, threading.Lock()


class LocalE5EmbeddingProvider:
    """multilingual-e5-small with its required `query:` and `passage:` prefixes."""

    def __init__(
        self,
        *,
        repository: str = E5_REPOSITORY,
        revision: str = E5_REVISION,
        similarity_floor: float = E5_SIMILARITY_FLOOR,
    ) -> None:
        self._repository = repository
        self._revision = revision
        self._similarity_floor = similarity_floor

    @property
    def provider_name(self) -> str:
        """Configured provider identifier."""
        return "local_e5"

    @property
    def model_name(self) -> str:
        """Model and exact version, so vectors of two versions are never compared."""
        return f"{self._repository}@{self._revision[:12]}"

    @property
    def dimensions(self) -> int:
        """Vector dimensionality of multilingual-e5-small."""
        return E5_DIMENSIONS

    @property
    def similarity_floor(self) -> float:
        """Cosine value at which two texts are treated as unrelated."""
        return self._similarity_floor

    def _embed_sync(self, texts: list[str]) -> tuple[tuple[float, ...], ...]:
        import numpy as np

        session, tokenizer, lock = _load_e5(self._repository, self._revision)
        # Padding settings live on the shared tokenizer, and the cores are shared too.
        with lock:
            encoded = tokenizer.encode_batch(texts)
            ids = np.array([e.ids for e in encoded], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
            feeds = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in {i.name for i in session.get_inputs()}:
                feeds["token_type_ids"] = np.zeros_like(ids)
            hidden = session.run(None, feeds)[0]
        weights = mask[..., None].astype(hidden.dtype)
        pooled = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
        unit = pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
        return tuple(tuple(float(v) for v in row) for row in unit)

    async def _embed(self, prefix: str, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        try:
            return await asyncio.to_thread(self._embed_sync, [f"{prefix}: {t}" for t in texts])
        except ImportError as exc:
            raise EmbeddingProviderUnavailableError(
                "Local embedding packages are not installed.",
                code="embedding_provider_not_configured",
            ) from exc
        except FileNotFoundError as exc:
            # huggingface_hub reports a file missing from the local cache this way.
            raise EmbeddingProviderUnavailableError(
                "The local embedding model has not been downloaded.",
                code="embedding_model_missing",
            ) from exc
        except Exception as exc:
            _e5_logger.warning(
                "Local embedding failed", extra={"context": {"error_type": type(exc).__name__}}
            )
            raise EmbeddingProviderError("Local embedding failed.") from exc

    async def generate_embedding(self, text: str) -> tuple[float, ...]:
        """Embed one stored text."""
        return (await self.generate_embeddings((text,)))[0]

    async def generate_embeddings(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        """Embed texts that will be stored and searched."""
        return await self._embed("passage", texts)

    async def generate_query_embeddings(
        self, texts: Sequence[str]
    ) -> tuple[tuple[float, ...], ...]:
        """Embed search queries, or both sides when two texts of the same kind are compared."""
        return await self._embed("query", texts)
