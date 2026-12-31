"""In-memory and PostgreSQL repositories for citizen incident proofs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping, select, update

from app.core.security import mask_identifier
from app.database.engine import DatabaseManager
from app.database.tables import complaint_incident_proofs_table as proofs
from app.models.incident_proofs import (
    DecodedProofAnalysis,
    IncidentProofRecord,
    ProofDecodeStatus,
    ProofMediaKind,
)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _row_to_record(row: RowMapping) -> IncidentProofRecord:
    raw_analysis = row["decoded_analysis"]
    analysis = (
        DecodedProofAnalysis.model_validate(raw_analysis)
        if isinstance(raw_analysis, dict) and raw_analysis
        else DecodedProofAnalysis()
    )
    uploaded_at = _ensure_utc(row["uploaded_at"]) or datetime.now(UTC)
    return IncidentProofRecord(
        proof_id=row["proof_id"],
        complaint_id=row["complaint_id"],
        draft_session_key=row["draft_session_key"],
        originating_channel=str(row["originating_channel"]),
        masked_uploader_ref=mask_identifier(str(row["uploader_ref"])),
        external_file_id=row["external_file_id"],
        media_kind=row["media_kind"],
        filename=str(row["filename"]),
        media_type=str(row["media_type"]),
        byte_count=int(row["byte_count"]),
        sha256=str(row["sha256"]),
        caption=row["caption"],
        decode_status=row["decode_status"],
        decoded_analysis=analysis,
        has_preview=bool(row["has_preview"]),
        uploaded_at=uploaded_at,
        decoded_at=_ensure_utc(row["decoded_at"]),
    )


_METADATA_COLS = (
    proofs.c.proof_id,
    proofs.c.complaint_id,
    proofs.c.draft_session_key,
    proofs.c.originating_channel,
    proofs.c.uploader_ref,
    proofs.c.external_file_id,
    proofs.c.media_kind,
    proofs.c.filename,
    proofs.c.media_type,
    proofs.c.byte_count,
    proofs.c.sha256,
    proofs.c.caption,
    proofs.c.decode_status,
    proofs.c.decoded_analysis,
    proofs.c.preview_jpeg.is_not(None).label("has_preview"),
    proofs.c.uploaded_at,
    proofs.c.decoded_at,
)


class PostgreSQLIncidentProofRepository:
    """Durable PostgreSQL repository for staged and complaint-bound incident proofs."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self._db = db_manager

    async def save_proof(
        self,
        *,
        proof_id: UUID,
        complaint_id: str | None,
        draft_session_key: str | None,
        originating_channel: str,
        uploader_ref: str,
        external_file_id: str | None,
        media_kind: ProofMediaKind,
        filename: str,
        media_type: str,
        sha256: str,
        caption: str | None,
        decode_status: ProofDecodeStatus,
        decoded_analysis: DecodedProofAnalysis,
        content: bytes,
        preview_jpeg: bytes | None,
        uploaded_at: datetime,
        decoded_at: datetime | None,
    ) -> IncidentProofRecord:
        async with self._db.session_scope() as (session, _):
            if external_file_id:
                existing_q = select(*_METADATA_COLS).where(
                    proofs.c.external_file_id == external_file_id,
                    proofs.c.uploader_ref == uploader_ref,
                )
                if complaint_id is not None:
                    existing_q = existing_q.where(proofs.c.complaint_id == complaint_id)
                elif draft_session_key is not None:
                    existing_q = existing_q.where(
                        proofs.c.draft_session_key == draft_session_key
                    )
                found = (await session.execute(existing_q.limit(1))).mappings().one_or_none()
                if found is not None:
                    return _row_to_record(found)

            stmt = (
                proofs.insert()
                .values(
                    proof_id=proof_id,
                    complaint_id=complaint_id,
                    draft_session_key=draft_session_key,
                    originating_channel=originating_channel,
                    uploader_ref=uploader_ref,
                    external_file_id=external_file_id,
                    media_kind=media_kind,
                    filename=filename,
                    media_type=media_type,
                    byte_count=len(content),
                    sha256=sha256,
                    caption=caption,
                    decode_status=decode_status,
                    decoded_analysis=decoded_analysis.model_dump(mode="json"),
                    preview_jpeg=preview_jpeg,
                    content=content,
                    uploaded_at=uploaded_at,
                    decoded_at=decoded_at,
                )
                .returning(*_METADATA_COLS)
            )
            row = (await session.execute(stmt)).mappings().one()
            return _row_to_record(row)

    async def list_for_complaint(self, complaint_id: str) -> tuple[IncidentProofRecord, ...]:
        stmt = (
            select(*_METADATA_COLS)
            .where(proofs.c.complaint_id == complaint_id)
            .order_by(proofs.c.uploaded_at.asc(), proofs.c.proof_id.asc())
        )
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(stmt)).mappings().all()
            return tuple(_row_to_record(r) for r in rows)

    async def list_for_draft(self, draft_session_key: str) -> tuple[IncidentProofRecord, ...]:
        stmt = (
            select(*_METADATA_COLS)
            .where(proofs.c.draft_session_key == draft_session_key)
            .order_by(proofs.c.uploaded_at.asc(), proofs.c.proof_id.asc())
        )
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(stmt)).mappings().all()
            return tuple(_row_to_record(r) for r in rows)

    async def attach_draft_proofs_to_complaint(
        self,
        *,
        draft_session_key: str,
        complaint_id: str,
    ) -> tuple[IncidentProofRecord, ...]:
        stmt = (
            update(proofs)
            .where(
                proofs.c.draft_session_key == draft_session_key,
                proofs.c.complaint_id.is_(None),
            )
            .values(complaint_id=complaint_id)
            .returning(*_METADATA_COLS)
        )
        async with self._db.session_scope() as (session, _):
            await session.execute(stmt)
            return await self.list_for_complaint(complaint_id)

    async def read_media(
        self,
        *,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes] | None:
        stmt = select(*_METADATA_COLS, proofs.c.content).where(
            proofs.c.complaint_id == complaint_id,
            proofs.c.proof_id == proof_id,
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(stmt)).mappings().one_or_none()
            if row is None:
                return None
            return _row_to_record(row), bytes(row["content"])

    async def read_preview(
        self,
        *,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes] | None:
        stmt = select(*_METADATA_COLS, proofs.c.preview_jpeg).where(
            proofs.c.complaint_id == complaint_id,
            proofs.c.proof_id == proof_id,
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(stmt)).mappings().one_or_none()
            if row is None or row["preview_jpeg"] is None:
                return None
            return _row_to_record(row), bytes(row["preview_jpeg"])

    async def update_decoded_analysis(
        self,
        *,
        proof_id: UUID,
        decode_status: ProofDecodeStatus,
        decoded_analysis: DecodedProofAnalysis,
        preview_jpeg: bytes | None,
        decoded_at: datetime,
    ) -> IncidentProofRecord | None:
        values: dict[str, Any] = {
            "decode_status": decode_status,
            "decoded_analysis": decoded_analysis.model_dump(mode="json"),
            "decoded_at": decoded_at,
        }
        if preview_jpeg is not None:
            values["preview_jpeg"] = preview_jpeg
        stmt = (
            update(proofs)
            .where(proofs.c.proof_id == proof_id)
            .values(**values)
            .returning(*_METADATA_COLS)
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(stmt)).mappings().one_or_none()
            return _row_to_record(row) if row is not None else None


@dataclass
class _StoredProof:
    record: IncidentProofRecord
    uploader_ref: str
    content: bytes
    preview_jpeg: bytes | None


class InMemoryIncidentProofRepository:
    """Thread/async-safe in-memory incident proof repository for fast unit tests."""

    def __init__(self) -> None:
        self._items: dict[UUID, _StoredProof] = {}

    async def save_proof(
        self,
        *,
        proof_id: UUID,
        complaint_id: str | None,
        draft_session_key: str | None,
        originating_channel: str,
        uploader_ref: str,
        external_file_id: str | None,
        media_kind: ProofMediaKind,
        filename: str,
        media_type: str,
        sha256: str,
        caption: str | None,
        decode_status: ProofDecodeStatus,
        decoded_analysis: DecodedProofAnalysis,
        content: bytes,
        preview_jpeg: bytes | None,
        uploaded_at: datetime,
        decoded_at: datetime | None,
    ) -> IncidentProofRecord:
        if external_file_id:
            for item in self._items.values():
                if (
                    item.record.external_file_id == external_file_id
                    and item.uploader_ref == uploader_ref
                    and (
                        (complaint_id is not None and item.record.complaint_id == complaint_id)
                        or (
                            draft_session_key is not None
                            and item.record.draft_session_key == draft_session_key
                        )
                    )
                ):
                    return item.record

        record = IncidentProofRecord(
            proof_id=proof_id,
            complaint_id=complaint_id,
            draft_session_key=draft_session_key,
            originating_channel=originating_channel,
            masked_uploader_ref=mask_identifier(uploader_ref),
            external_file_id=external_file_id,
            media_kind=media_kind,
            filename=filename,
            media_type=media_type,
            byte_count=len(content),
            sha256=sha256,
            caption=caption,
            decode_status=decode_status,
            decoded_analysis=decoded_analysis,
            has_preview=preview_jpeg is not None,
            uploaded_at=uploaded_at,
            decoded_at=decoded_at,
        )
        self._items[proof_id] = _StoredProof(
            record=record,
            uploader_ref=uploader_ref,
            content=content,
            preview_jpeg=preview_jpeg,
        )
        return record

    async def list_for_complaint(self, complaint_id: str) -> tuple[IncidentProofRecord, ...]:
        matched = [
            s.record for s in self._items.values() if s.record.complaint_id == complaint_id
        ]
        matched.sort(key=lambda r: (r.uploaded_at, str(r.proof_id)))
        return tuple(matched)

    async def list_for_draft(self, draft_session_key: str) -> tuple[IncidentProofRecord, ...]:
        matched = [
            s.record
            for s in self._items.values()
            if s.record.draft_session_key == draft_session_key
        ]
        matched.sort(key=lambda r: (r.uploaded_at, str(r.proof_id)))
        return tuple(matched)

    async def attach_draft_proofs_to_complaint(
        self,
        *,
        draft_session_key: str,
        complaint_id: str,
    ) -> tuple[IncidentProofRecord, ...]:
        for pid, stored in list(self._items.items()):
            if (
                stored.record.draft_session_key == draft_session_key
                and stored.record.complaint_id is None
            ):
                updated = stored.record.model_copy(update={"complaint_id": complaint_id})
                self._items[pid] = _StoredProof(
                    record=updated,
                    uploader_ref=stored.uploader_ref,
                    content=stored.content,
                    preview_jpeg=stored.preview_jpeg,
                )
        return await self.list_for_complaint(complaint_id)

    async def read_media(
        self,
        *,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes] | None:
        stored = self._items.get(proof_id)
        if stored is None or stored.record.complaint_id != complaint_id:
            return None
        return stored.record, stored.content

    async def read_preview(
        self,
        *,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes] | None:
        stored = self._items.get(proof_id)
        if (
            stored is None
            or stored.record.complaint_id != complaint_id
            or stored.preview_jpeg is None
        ):
            return None
        return stored.record, stored.preview_jpeg

    async def update_decoded_analysis(
        self,
        *,
        proof_id: UUID,
        decode_status: ProofDecodeStatus,
        decoded_analysis: DecodedProofAnalysis,
        preview_jpeg: bytes | None,
        decoded_at: datetime,
    ) -> IncidentProofRecord | None:
        stored = self._items.get(proof_id)
        if stored is None:
            return None
        new_preview = preview_jpeg if preview_jpeg is not None else stored.preview_jpeg
        updated = stored.record.model_copy(
            update={
                "decode_status": decode_status,
                "decoded_analysis": decoded_analysis,
                "has_preview": new_preview is not None,
                "decoded_at": decoded_at,
            }
        )
        self._items[proof_id] = _StoredProof(
            record=updated,
            uploader_ref=stored.uploader_ref,
            content=stored.content,
            preview_jpeg=new_preview,
        )
        return updated
