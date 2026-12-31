"""Drafts how an officer could resolve a complaint, tied to retrieved past cases."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai.models import validate_safe_model_text
from app.ai.orchestration.nodes import call_provider_bounded
from app.ai.prompts.staff_assistance import RESOLUTION_PROMPT_TEMPLATE, RESOLUTION_PROMPT_VERSION
from app.ai.providers.base import AIModelProvider, AIProviderError
from app.core.config import Settings
from app.core.security import redact_contact_details
from app.models.complaint import ComplaintRecord
from app.models.historical import HistoricalEvidencePackage, sanitize_untrusted_historical_text


def _clean(value: str) -> str:
    return redact_contact_details(validate_safe_model_text(value))


class EvidenceNote(BaseModel):
    """One finding and the past cases it comes from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(min_length=3, max_length=500)
    source_case_ids: tuple[str, ...] = Field(max_length=5)

    @field_validator("text")
    @classmethod
    def _safe(cls, value: str) -> str:
        return _clean(value)


class ResolutionDraftOutput(BaseModel):
    """What the model returns; still only a suggestion for the officer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    proposed_summary: str = Field(min_length=10, max_length=1200)
    recommended_steps: tuple[str, ...] = Field(min_length=1, max_length=6)
    evidence_notes: tuple[EvidenceNote, ...] = Field(default=(), max_length=4)

    @field_validator("proposed_summary")
    @classmethod
    def _safe_summary(cls, value: str) -> str:
        return _clean(value)

    @field_validator("recommended_steps")
    @classmethod
    def _safe_steps(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_clean(step)[:400] for step in value)


class ResolutionDraft(BaseModel):
    """A draft with its true origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_ai_generated: bool
    model: str
    output: ResolutionDraftOutput
    fallback_code: str | None = None
    unsupported_notes_removed: int = 0


class ResolutionDraftService:
    """Uses the shared model for routine cases and a plain template otherwise."""

    def __init__(self, *, provider: AIModelProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings

    async def draft(
        self,
        complaint: ComplaintRecord,
        evidence: HistoricalEvidencePackage,
        *,
        sensitive: bool,
    ) -> ResolutionDraft:
        """Draft from redacted facts; notes that cite no retrieved case are removed."""
        if sensitive:
            return self._template(complaint, "sensitive_not_sent_to_model")
        if self._provider.provider_name == "mock":
            # Keyword rules wrote nothing an officer could call an AI draft.
            return self._template(complaint, "mock_model_not_used")
        message, _ = sanitize_untrusted_historical_text(
            redact_contact_details(complaint.description), max_length=1200
        )
        cases = [
            {
                "case_id": hit.historical_case_id,
                "problem": redact_contact_details(hit.sanitized_excerpt),
                "outcome": redact_contact_details(hit.resolution_summary or "not recorded"),
            }
            for hit in evidence.results[:3]
            if not hit.is_sensitive
        ]
        try:
            result, _ = await call_provider_bounded(
                provider=self._provider,
                settings=self._settings,
                task="draft_resolution",
                prompt_version=RESOLUTION_PROMPT_VERSION,
                system_prompt=RESOLUTION_PROMPT_TEMPLATE,
                input_payload={
                    "message": message,
                    "category": complaint.category_label,
                    "location": redact_contact_details(complaint.location),
                    "past_cases": cases,
                },
                output_schema=ResolutionDraftOutput,
            )
        except AIProviderError as exc:
            return self._template(complaint, exc.code)
        known = {case["case_id"] for case in cases}
        kept = tuple(
            note
            for note in result.parsed.evidence_notes
            if note.source_case_ids and set(note.source_case_ids) <= known
        )
        return ResolutionDraft(
            is_ai_generated=True,
            model=f"{result.provider}/{result.model}",
            output=result.parsed.model_copy(update={"evidence_notes": kept}),
            unsupported_notes_removed=len(result.parsed.evidence_notes) - len(kept),
        )

    @staticmethod
    def _template(complaint: ComplaintRecord, code: str) -> ResolutionDraft:
        return ResolutionDraft(
            is_ai_generated=False,
            model="template",
            output=ResolutionDraftOutput(
                proposed_summary=(
                    f"Check the reported problem ({complaint.category_label}) at "
                    f"{complaint.location}, then write here what was found and fixed."
                ),
                recommended_steps=(
                    f"Inspect {complaint.location}.",
                    "Fix the problem, or record why it needs another department.",
                    "Write what was done and ask the citizen to confirm.",
                ),
            ),
            fallback_code=code,
        )
