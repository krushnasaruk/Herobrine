"""Repository interface for citizen incident proofs (photo, video, audio)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.models.incident_proofs import (
    DecodedProofAnalysis,
    IncidentProofRecord,
    ProofDecodeStatus,
    ProofMediaKind,
)


class IncidentProofRepository(Protocol):
    """Persistence contract for staged and complaint-bound multimodal proofs."""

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
    ) -> IncidentProofRecord: ...

    async def list_for_complaint(self, complaint_id: str) -> tuple[IncidentProofRecord, ...]: ...

    async def list_for_draft(self, draft_session_key: str) -> tuple[IncidentProofRecord, ...]: ...

    async def attach_draft_proofs_to_complaint(
        self,
        *,
        draft_session_key: str,
        complaint_id: str,
    ) -> tuple[IncidentProofRecord, ...]: ...

    async def read_media(
        self,
        *,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes] | None: ...

    async def read_preview(
        self,
        *,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes] | None: ...

    async def update_decoded_analysis(
        self,
        *,
        proof_id: UUID,
        decode_status: ProofDecodeStatus,
        decoded_analysis: DecodedProofAnalysis,
        preview_jpeg: bytes | None,
        decoded_at: datetime,
    ) -> IncidentProofRecord | None: ...
