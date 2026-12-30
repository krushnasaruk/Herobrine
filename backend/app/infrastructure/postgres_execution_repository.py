"""Persist complaint evidence and reviews within the complaint workflow transaction."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update

from app.core.errors import NotFoundError
from app.database.engine import DatabaseManager
from app.database.tables import (
    complaint_execution_evidence_table as evidence,
)
from app.database.tables import complaint_incident_proofs_table as proofs
from app.database.tables import (
    complaint_photos_table,
    complaints_table,
    incident_complaints_table,
)
from app.database.tables import (
    complaint_resolution_reviews_table as reviews,
)
from app.models.execution import (
    DecideResolutionReview,
    EvidenceItem,
    PendingReviewItem,
    PhotoCapture,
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

# Newest photos compared with a repair; older ones are out of reach of the reuse check.
_REUSE_SCAN_LIMIT = 5000


@dataclass(frozen=True, slots=True)
class StoredPhoto:
    """The digests of a photo saved with any complaint, without its content."""

    complaint_id: str
    department_code: str | None
    sha256: str
    visual_hash: str | None
    sent_by_citizen: bool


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

    async def stored_photos(self, complaint_id: str) -> list[StoredPhoto]:
        """Photos of unrelated complaints, and the citizen's own photos of this one.

        Complaints in the same incident describe one problem and may share a repair photo.
        """
        links = incident_complaints_table
        own_incidents = select(links.c.incident_id).where(links.c.complaint_id == complaint_id)
        same_incident = select(links.c.complaint_id).where(links.c.incident_id.in_(own_incidents))
        department = complaints_table.c.assigned_department_code
        staff_photos = (
            select(evidence.c.complaint_id, department, evidence.c.verification)
            .join(complaints_table, complaints_table.c.complaint_id == evidence.c.complaint_id)
            .where(
                evidence.c.complaint_id != complaint_id,
                evidence.c.complaint_id.not_in(same_incident),
                evidence.c.media_type.in_(["image/jpeg", "image/png"]),
            )
            .order_by(evidence.c.uploaded_at.desc())
            .limit(_REUSE_SCAN_LIMIT)
        )
        citizen_photos = (
            select(
                proofs.c.complaint_id,
                department,
                proofs.c.sha256,
                proofs.c.decoded_analysis["technical"]["visual_hash"].astext,
            )
            .join(complaints_table, complaints_table.c.complaint_id == proofs.c.complaint_id)
            .where(
                proofs.c.media_kind == "photo",
                (proofs.c.complaint_id == complaint_id)
                | proofs.c.complaint_id.not_in(same_incident),
            )
            .order_by(proofs.c.uploaded_at.desc())
            .limit(_REUSE_SCAN_LIMIT)
        )
        async with self._db.session_scope() as (session, _):
            staff_rows = (await session.execute(staff_photos)).all()
            citizen_rows = (await session.execute(citizen_photos)).all()
        return [
            StoredPhoto(case, code, print_["sha256"], print_.get("visual_hash"), False)
            for case, code, print_ in staff_rows
            if print_
        ] + [StoredPhoto(case, code, sha, look, True) for case, code, sha, look in citizen_rows]

    async def app_photo(self, complaint_id: str) -> tuple[bytes, PhotoCapture] | None:
        """The photo that the citizen took in the app, with its place."""
        photos = complaint_photos_table
        query = (
            select(
                photos.c.image,
                photos.c.latitude,
                photos.c.longitude,
                photos.c.accuracy_m,
                photos.c.captured_at,
            )
            .join(complaints_table, complaints_table.c.id == photos.c.complaint_id)
            .where(complaints_table.c.complaint_id == complaint_id)
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(query)).mappings().one_or_none()
        if row is None:
            return None
        return bytes(row["image"]), PhotoCapture.model_validate(dict(row))

    async def original_photo(self, complaint_id: str) -> bytes | None:
        """The citizen's first photo of the problem, as its small preview."""
        query = (
            select(proofs.c.preview_jpeg)
            .where(
                proofs.c.complaint_id == complaint_id,
                proofs.c.media_kind == "photo",
                proofs.c.preview_jpeg.is_not(None),
            )
            .order_by(proofs.c.uploaded_at)
            .limit(1)
        )
        async with self._db.session_scope() as (session, _):
            preview = await session.scalar(query)
        return bytes(preview) if preview is not None else None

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
