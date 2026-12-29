"""Persist complaint evidence and reviews within the complaint workflow transaction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update

from app.core.errors import NotFoundError
from app.database.engine import DatabaseManager
from app.database.tables import (
    complaint_execution_evidence_table as evidence,
)
from app.database.tables import (
    complaint_resolution_reviews_table as reviews,
)
from app.database.tables import complaints_table
from app.models.execution import (
    DecideResolutionReview,
    EvidenceItem,
    PendingReviewItem,
    ResolutionReview,
)

_evidence_metadata = (
    evidence.c.evidence_id,
    evidence.c.filename,
    evidence.c.media_type,
    func.octet_length(evidence.c.content).label("byte_count"),
    evidence.c.uploaded_at,
    evidence.c.role,
    evidence.c.verification,
)


class PostgreSQLExecutionRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def lock_complaint(self, complaint_id: str) -> None:
        """Serialize evidence and resolution writes for this complaint until commit."""
        query = (
            select(complaints_table.c.complaint_id)
            .where(complaints_table.c.complaint_id == complaint_id)
            .with_for_update()
        )
        async with self._db.session_scope() as (session, _):
            if (await session.execute(query)).scalar_one_or_none() is None:
                raise NotFoundError(f"Complaint '{complaint_id}' was not found.")

    async def list_evidence(self, complaint_id: str) -> list[EvidenceItem]:
        query = (
            select(*_evidence_metadata)
            .where(evidence.c.complaint_id == complaint_id)
            .order_by(evidence.c.uploaded_at, evidence.c.evidence_id)
        )
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(query)).mappings()
            return [EvidenceItem.model_validate(row) for row in rows]

    async def has_evidence(self, complaint_id: str) -> bool:
        exists = select(evidence.c.evidence_id).where(evidence.c.complaint_id == complaint_id)
        async with self._db.session_scope() as (session, _):
            return bool(await session.scalar(select(exists.exists())))

    async def read_evidence(
        self,
        complaint_id: str,
        evidence_id: UUID,
    ) -> tuple[EvidenceItem, bytes, str] | None:
        query = select(*_evidence_metadata, evidence.c.content, evidence.c.uploaded_by).where(
            evidence.c.complaint_id == complaint_id,
            evidence.c.evidence_id == evidence_id,
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(query)).mappings().one_or_none()
            if row is None:
                return None
            return EvidenceItem.model_validate(row), bytes(row["content"]), str(row["uploaded_by"])

    async def save_evidence(
        self,
        complaint_id: str,
        item: EvidenceItem,
        content: bytes,
        actor_id: str,
    ) -> None:
        async with self._db.session_scope() as (session, _):
            await session.execute(
                insert(evidence).values(
                    complaint_id=complaint_id,
                    evidence_id=item.evidence_id,
                    filename=item.filename,
                    media_type=item.media_type,
                    uploaded_by=actor_id,
                    uploaded_at=item.uploaded_at,
                    role=item.role,
                    verification=(
                        item.verification.model_dump(mode="json") if item.verification else None
                    ),

                    content=content,
                )
            )

    async def get_review(
        self,
        complaint_id: str,
        review_id: UUID | None = None,
    ) -> ResolutionReview | None:
        query = select(reviews).where(reviews.c.complaint_id == complaint_id)
        if review_id is not None:
            query = query.where(reviews.c.review_id == review_id)
        query = query.order_by(reviews.c.sequence.desc()).limit(1)
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(query)).mappings().one_or_none()
            return ResolutionReview.model_validate(row) if row is not None else None

    async def pending_reviews(
        self,
        *,
        after: int,
        department_code: str | None,
        limit: int,
    ) -> list[tuple[int, PendingReviewItem]]:
        query = (
            select(reviews.c.sequence, reviews.c.complaint_id, reviews.c.submitted_at)
            .join(complaints_table, complaints_table.c.complaint_id == reviews.c.complaint_id)
            .where(reviews.c.decision.is_(None), reviews.c.sequence > after)
            .order_by(reviews.c.sequence)
            .limit(limit)
        )
        if department_code:
            assigned = complaints_table.c.assigned_department_code
            query = query.where((assigned == department_code) | assigned.is_(None))
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(query)).mappings()
            return [(int(row["sequence"]), PendingReviewItem.model_validate(row)) for row in rows]

    async def save_review(self, complaint_id: str, review: ResolutionReview) -> None:
        async with self._db.session_scope() as (session, _):
            await session.execute(
                insert(reviews).values(
                    complaint_id=complaint_id,
                    **review.model_dump(),
                )
            )

    async def decide_review(
        self,
        complaint_id: str,
        review_id: UUID,
        payload: DecideResolutionReview,
        actor_id: str,
        reviewed_at: datetime,
    ) -> ResolutionReview:
        query = (
            update(reviews)
            .where(reviews.c.complaint_id == complaint_id, reviews.c.review_id == review_id)
            .values(**payload.model_dump(), reviewed_by=actor_id, reviewed_at=reviewed_at)
            .returning(*reviews.c)
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(query)).mappings().one()
            return ResolutionReview.model_validate(row)
