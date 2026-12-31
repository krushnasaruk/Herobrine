"""Unified channel-agnostic intake service shared across Telegram, WhatsApp, and future adapters.

All channel adapters delegate validation, AI triage orchestration, grievance registration,
status lookups, and post-submission updates through this single service wrapping
ComplaintService and AITriageService so there is never duplicate business logic.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from app.ai.models import AITriageResult
from app.ai.services.ai_triage_service import AITriageService
from app.core.config import Settings
from app.core.errors import ValidationAppError
from app.core.security import mask_identifier
from app.historical.services.duplicate_detection_service import DuplicateDetectionService
from app.interfaces.clock import Clock
from app.models.complaint import CategoryOption, ComplaintRecord
from app.models.enums import Channel, Language, UrgencyLevel
from app.schemas.complaint import ComplaintCreateRequest
from app.services.complaint_service import ComplaintService

# The value of pending_clarification_field and asked_fields for this question.
TALUKA_FIELD = "taluka"


class UnifiedChannelIntakeService:
    """Shared grievance intake orchestrator used uniformly by all messaging channels."""

    def __init__(
        self,
        *,
        complaint_service: ComplaintService,
        clock: Clock,
        settings: Settings,
        ai_triage_service: AITriageService | None = None,
        duplicate_service: DuplicateDetectionService | None = None,
    ) -> None:
        self._complaint_service = complaint_service
        self._clock = clock
        self._settings = settings
        self._ai_triage_service = ai_triage_service
        self._duplicate_service = duplicate_service

    @property
    def has_ai_triage(self) -> bool:
        """Return True when AITriageService is wired."""
        return self._ai_triage_service is not None

    async def list_categories(self) -> Sequence[CategoryOption]:
        """List active institutional or fallback grievance categories."""
        return await self._complaint_service.list_categories()

    async def resolve_category(
        self,
        category_code: str,
        *,
        subcategory_code: str | None = None,
    ) -> CategoryOption | None:
        """Resolve an active category option by code (and optional subcategory code)."""
        return await self._complaint_service.resolve_category(
            category_code,
            subcategory_code=subcategory_code,
        )

    def validate_description(self, raw_text: str) -> str:
        """Validate grievance description via authoritative ComplaintService rules."""
        return self._complaint_service.validate_description(raw_text)

    def validate_location(self, raw_text: str) -> str:
        """Validate grievance location via authoritative ComplaintService rules."""
        return self._complaint_service.validate_location(raw_text)

    async def needs_taluka(self, location: str, asked_fields: Sequence[str]) -> bool:
        """Ask for the taluka once, when the place names no area we know."""
        return TALUKA_FIELD not in asked_fields and await self._complaint_service.names_no_area(
            location
        )

    def add_taluka(self, location: str, answer: str) -> str:
        """Add the answer to the place. It is optional, so an unusable answer changes nothing."""
        if not answer.strip():
            return location
        try:
            return self.validate_location(f"{location}, {answer.strip()}")
        except ValidationAppError:
            return location

    async def preview_verified_draft(
        self,
        description: str,
        category_code: str,
        unit_id: UUID,
        *,
        draft_sha256: str | None = None,
        draft_visual_hash: str | None = None,
    ) -> dict[str, object]:
        await self._complaint_service.validate_administrative_unit(unit_id)
        if self._duplicate_service is None:
            return {"candidates": [], "embedding_calls": 0, "exact_text_match": False}
        return await self._duplicate_service.preview_draft(
            description,
            category_code,
            unit_id,
            draft_sha256=draft_sha256,
            draft_visual_hash=draft_visual_hash,
        )

    async def pre_triage_duplicate_check(
        self,
        *,
        description: str,
        category_code: str | None,
        unit_id: UUID | None,
    ) -> dict[str, object]:
        """Run privacy-safe dedup preview before AI triage when scope is confirmed.

        Never suppresses new grievance creation or silently merges citizen reports.
        """
        if not category_code or unit_id is None or self._duplicate_service is None:
            return {
                "candidates": [],
                "embedding_calls": 0,
                "exact_text_match": False,
                "llm_triage_avoided": False,
            }
        preview = await self.preview_verified_draft(description, category_code, unit_id)
        exact_hit = bool(preview.get("exact_text_match"))
        return {**preview, "llm_triage_avoided": exact_hit}

    async def run_channel_ai_triage(
        self,
        *,
        channel: Channel,
        user_key: str,
        message: str,
        language_hint: Language | None = None,
        known_location: str | None = None,
        known_duration: str | None = None,
        clarification_count: int = 0,
        asked_fields: tuple[str, ...] = (),
        ai_triage_override: AITriageService | None = None,
        request_id: str | None = None,
    ) -> AITriageResult | None:
        """Invoke shared LangGraph + PolicyService AI triage without exposing staff RAG."""
        target_ai = (
            ai_triage_override if ai_triage_override is not None else self._ai_triage_service
        )
        if target_ai is None:
            return None
        masked_user = mask_identifier(user_key)
        return await target_ai.run_triage(
            message=message,
            actor_id=f"{channel.value}:{masked_user}",
            language_hint=language_hint,
            known_location=known_location,
            known_duration=known_duration,
            clarification_count=clarification_count,
            asked_fields=asked_fields,
            draft_ref=f"{channel.value}:{masked_user}",
            protected_identity_ref=user_key,
            include_historical_evidence=False,
            request_id=request_id,
        )

    async def submit_confirmed_complaint(
        self,
        *,
        originating_channel: Channel,
        channel_user_ref: str,
        language: Language,
        category_code: str,
        description: str,
        location: str,
        urgency: UrgencyLevel,
        subcategory_code: str | None = None,
        idempotency_key: str | None = None,
        ai_decision_id: str | None = None,
        ai_summary: str | None = None,
        original_message: str | None = None,
        request_id: str | None = None,
    ) -> ComplaintRecord:
        """Submit an explicitly confirmed complaint through the central ComplaintService."""
        payload = ComplaintCreateRequest(
            originating_channel=originating_channel,
            channel_user_ref=channel_user_ref,
            language=language,
            category_code=category_code,
            subcategory_code=subcategory_code,
            description=description,
            location=location,
            urgency=urgency,
            confirmed_by_submitter=True,
            idempotency_key=idempotency_key,
            ai_decision_id=ai_decision_id,
            original_message=original_message,
        )
        return await self._complaint_service.create_complaint(
            payload, ai_summary=ai_summary, request_id=request_id
        )

    async def get_status_for_user(
        self,
        *,
        complaint_id: str,
        originating_channel: Channel,
        channel_user_ref: str,
    ) -> ComplaintRecord:
        """Retrieve a single complaint strictly owned by the channel user."""
        return await self._complaint_service.get_status_for_channel_user(
            complaint_id=complaint_id,
            originating_channel=originating_channel,
            channel_user_ref=channel_user_ref,
        )

    async def list_for_user(
        self,
        *,
        originating_channel: Channel,
        channel_user_ref: str,
        limit: int = 50,
    ) -> Sequence[ComplaintRecord]:
        """List recent complaints strictly owned by the channel user."""
        return await self._complaint_service.list_for_channel_user(
            originating_channel=originating_channel,
            channel_user_ref=channel_user_ref,
            limit=limit,
        )
