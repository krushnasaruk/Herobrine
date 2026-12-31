"""Turns one routine complaint into a proposed tool call; it never executes anything."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ai.models import TokenUsage
from app.ai.orchestration.nodes import call_provider_bounded
from app.ai.prompts.staff_assistance import ACTION_PROMPT_TEMPLATE, ACTION_PROMPT_VERSION
from app.ai.providers.base import AIModelProvider, AIProviderError
from app.core.config import Settings
from app.core.security import redact_contact_details
from app.models.complaint import ComplaintRecord
from app.models.historical import sanitize_untrusted_historical_text

CREATE_WORK_ORDER = "create_work_order"
REQUEST_HUMAN_REVIEW = "request_human_review"
# Chosen by the workflow, never by the model that words a single work order.
SHARE_BETWEEN_DEPARTMENTS = "share_between_departments"


class ActionProposal(BaseModel):
    """Untrusted model output; the tool registry decides whether any of it is acceptable."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # The choices guide a local model's grammar; the registry still checks the name itself.
    tool: str = Field(
        max_length=64, json_schema_extra={"enum": [CREATE_WORK_ORDER, REQUEST_HUMAN_REVIEW]}
    )
    title: str | None = Field(default=None, max_length=400)
    instructions: str | None = Field(default=None, max_length=4000)
    reason: str | None = Field(default=None, max_length=1000)


@dataclass(frozen=True, slots=True)
class ActionPlan:
    """A proposed tool call and where it came from."""

    tool: str
    arguments: dict[str, Any]
    source: Literal["model", "deterministic_fallback"]
    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    fallback_code: str | None = None
    usage: TokenUsage = field(default_factory=TokenUsage)


class ActionPlanner:
    """Asks the shared model for wording; without the model it uses a fixed template."""

    def __init__(self, *, provider: AIModelProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings

    async def propose(self, complaint: ComplaintRecord) -> ActionPlan:
        """Propose one tool call from redacted complaint facts."""
        message, _ = sanitize_untrusted_historical_text(
            redact_contact_details(complaint.description), max_length=1200
        )
        try:
            result, _ = await call_provider_bounded(
                provider=self._provider,
                settings=self._settings,
                task="propose_action",
                prompt_version=ACTION_PROMPT_VERSION,
                system_prompt=ACTION_PROMPT_TEMPLATE,
                input_payload={
                    "message": message,
                    "category": complaint.category_label,
                    "location": redact_contact_details(complaint.location),
                },
                output_schema=ActionProposal,
            )
        except AIProviderError as exc:
            return self._fallback(complaint, exc.code)
        proposal = result.parsed
        return ActionPlan(
            tool=proposal.tool,
            arguments=proposal.model_dump(exclude={"tool"}, exclude_none=True),
            source="model",
            provider=result.provider,
            model=result.model,
            prompt_version=result.prompt_version,
            usage=result.token_usage,
        )

    def _fallback(self, complaint: ComplaintRecord, code: str) -> ActionPlan:
        place = redact_contact_details(complaint.location)
        return ActionPlan(
            tool=CREATE_WORK_ORDER,
            arguments={
                "title": f"Inspect: {complaint.category_label}, {place}"[:160],
                "instructions": (
                    f"Read complaint {complaint.complaint_id}, visit {place} and check the "
                    f"reported problem ({complaint.category_label}). Record what you found."
                ),
            },
            source="deterministic_fallback",
            provider=self._provider.provider_name,
            model=self._provider.model_name,
            fallback_code=code,
        )
