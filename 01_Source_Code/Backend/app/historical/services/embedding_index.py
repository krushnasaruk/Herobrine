"""One place that decides what text is embedded and keeps the searchable index consistent.

New vectors are staged page by page and only then switched in, in a single transaction. An
interrupted run therefore resumes where it stopped and never disturbs the index in use, and the
replaced vectors stay in staging so the previous model can be switched back without recomputing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.core.errors import ConflictError
from app.embeddings.models import compute_content_hash
from app.embeddings.services.embedding_service import EmbeddingService
from app.interfaces.clock import Clock
from app.interfaces.historical import EmbeddingTarget, HistoricalRepository, VectorEmbeddingUpsert
from app.interfaces.master_data import MasterDataRepository
from app.models.complaint import ComplaintRecord
from app.models.historical import HistoricalCaseRecord

_PAGE_SIZE = 192  # whole embedding batches at the default size of 32


@dataclass(frozen=True, slots=True)
class IndexSyncResult:
    """Counts from one synchronisation pass."""

    processed: int
    reused: int
    rebuilt: int


@dataclass(frozen=True, slots=True)
class _Item:
    target_id: str
    text: str
    content_hash: str


async def describe_category(
    embedding_service: EmbeddingService,
    master_repo: MasterDataRepository | None,
    category_code: str,
) -> str:
    """Word a category for the embedding model, from master data when the model benefits."""
    if not embedding_service.uses_category_labels or master_repo is None:
        return category_code
    rows = await master_repo.list_by_category_code(category_code, active_only=False)
    if not rows:
        return category_code
    row = rows[0]
    return f"{row.category_name}: {row.subcategory_name or row.category_name}."


class EmbeddingIndex:
    """Synchronises stored vectors with their source records for the configured model."""

    def __init__(
        self,
        *,
        historical_repo: HistoricalRepository,
        embedding_service: EmbeddingService,
        clock: Clock,
        master_repo: MasterDataRepository | None = None,
    ) -> None:
        self._repo = historical_repo
        self._embeddings = embedding_service
        self._clock = clock
        self._master_repo = master_repo

    async def _category(self, code: str, cache: dict[str, str]) -> str:
        if code not in cache:
            cache[code] = await describe_category(self._embeddings, self._master_repo, code)
        return cache[code]

    async def _historical_item(self, case: HistoricalCaseRecord, cache: dict[str, str]) -> _Item:
        category = await self._category(case.category_code, cache)
        place = " ".join(p for p in (case.locality, case.landmark, case.jurisdiction) if p)
        if self._embeddings.uses_category_labels:
            text = f"{category} {case.description} {place}"
        else:
            sub = case.subcategory_code or ""
            text = f"{category} {sub} {case.summary} {case.description} {place}"
        return _Item(case.historical_case_id, text, case.content_hash)

    async def _complaint_item(self, rec: ComplaintRecord, cache: dict[str, str]) -> _Item:
        category = await self._category(rec.category_code, cache)
        text = f"{category} {rec.description} {rec.location}"
        return _Item(rec.complaint_id, text, compute_content_hash(text))

    async def _embed_and_stage(
        self,
        kind: EmbeddingTarget,
        items: Sequence[_Item],
        *,
        actor_id: str,
        request_id: str | None,
        record_audit: bool,
    ) -> None:
        batch = await self._embeddings.generate_batch(
            [i.text for i in items],
            actor_id=actor_id,
            request_id=request_id,
            record_audit=record_audit,
            # Complaints are only compared with each other, which e5 wants as query to query.
            as_query=kind == "complaint",
        )
        now = self._clock.now_utc()
        await self._repo.stage_embeddings(
            kind,
            [
                VectorEmbeddingUpsert(
                    target_id=item.target_id,
                    vector=batch.vectors[idx],
                    embedding_model=batch.model,
                    embedding_dimensions=batch.dimensions,
                    content_hash=item.content_hash,
                    updated_at=now,
                )
                for idx, item in enumerate(items)
            ],
        )

    async def _page(
        self, kind: EmbeddingTarget, offset: int, cache: dict[str, str]
    ) -> tuple[list[_Item], int]:
        if kind == "historical":
            cases = await self._repo.list_historical_cases(limit=_PAGE_SIZE, offset=offset)
            return [await self._historical_item(c, cache) for c in cases], len(cases)
        records = await self._repo.list_complaints_for_indexing(limit=_PAGE_SIZE, offset=offset)
        return [await self._complaint_item(r, cache) for r in records], len(records)

    async def _active_versions(self, kind: EmbeddingTarget) -> dict[str, tuple[str, str]]:
        """Map each indexed record to its (content hash, model)."""
        if kind == "historical":
            return await self._repo.get_historical_embedding_hashes()
        rows = await self._repo.list_complaint_embedding_versions()
        return {target: (digest, model) for target, (model, digest) in rows.items()}

    async def sync(
        self,
        kind: EmbeddingTarget,
        *,
        actor_id: str,
        request_id: str | None = None,
        force: bool = False,
        record_audit: bool = True,
    ) -> IndexSyncResult:
        """Bring the index for one kind of record up to date with the configured model."""
        model = self._embeddings.model_name
        active = await self._active_versions(kind)
        staged = {} if force else await self._repo.list_staged_versions(kind, model)
        cache: dict[str, str] = {}
        wanted: dict[str, str] = {}
        processed = offset = 0
        while True:
            items, count = await self._page(kind, offset, cache)
            stale = [
                i for i in items if force or active.get(i.target_id) != (i.content_hash, model)
            ]
            wanted.update({i.target_id: i.content_hash for i in stale})
            missing = [i for i in stale if staged.get(i.target_id) != i.content_hash]
            if missing:
                await self._embed_and_stage(
                    kind,
                    missing,
                    actor_id=actor_id,
                    request_id=request_id,
                    record_audit=record_audit,
                )
            processed += count
            offset += count
            if count < _PAGE_SIZE:
                break
        if wanted:
            ready = await self._repo.list_staged_versions(kind, model)
            if any(ready.get(target) != digest for target, digest in wanted.items()):
                raise ConflictError(
                    "Staged embeddings are incomplete; the index in use was left unchanged.",
                    code="embedding_stage_incomplete",
                )
            await self._repo.activate_staged_embeddings(
                kind, model, tuple(wanted), now=self._clock.now_utc()
            )
        return IndexSyncResult(processed, processed - len(wanted), len(wanted))

    async def ensure_complaint(
        self, complaint: ComplaintRecord, *, actor_id: str, request_id: str | None
    ) -> None:
        """Index one complaint unless its current text already has a vector."""
        item = await self._complaint_item(complaint, {})
        model = self._embeddings.model_name
        stored = await self._repo.list_complaint_embedding_versions([item.target_id])
        if stored.get(item.target_id) == (model, item.content_hash):
            return
        await self._embed_and_stage(
            "complaint", [item], actor_id=actor_id, request_id=request_id, record_audit=False
        )
        await self._repo.activate_staged_embeddings(
            "complaint", model, (item.target_id,), now=self._clock.now_utc()
        )

    async def index_cases(
        self, cases: Sequence[HistoricalCaseRecord], *, actor_id: str, request_id: str | None
    ) -> int:
        """Embed specific imported cases, a page at a time, then switch them in."""
        cache: dict[str, str] = {}
        for start in range(0, len(cases), _PAGE_SIZE):
            page = cases[start : start + _PAGE_SIZE]
            await self._embed_and_stage(
                "historical",
                [await self._historical_item(c, cache) for c in page],
                actor_id=actor_id,
                request_id=request_id,
                record_audit=True,
            )
        if cases:
            await self._repo.activate_staged_embeddings(
                "historical",
                self._embeddings.model_name,
                tuple(c.historical_case_id for c in cases),
                now=self._clock.now_utc(),
            )
        return len(cases)

    async def restore(self, kind: EmbeddingTarget, model: str) -> int:
        """Switch every record with a kept vector of an earlier model back to that model."""
        staged = await self._repo.list_staged_versions(kind, model)
        if not staged:
            raise ConflictError(
                f"No kept {kind} vectors exist for model '{model}'.", code="embedding_model_unknown"
            )
        return await self._repo.activate_staged_embeddings(
            kind, model, tuple(staged), now=self._clock.now_utc()
        )
