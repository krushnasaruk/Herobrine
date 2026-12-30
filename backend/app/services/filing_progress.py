"""How far the six agents are with a new complaint, in words for staff."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel

from app.ai.action_planner import CREATE_WORK_ORDER
from app.ai.agent_contracts import SIX_AGENT_CONTRACTS
from app.ai.prompts import CLASSIFICATION_PROMPT_TEMPLATE, EXTRACTION_PROMPT_TEMPLATE
from app.ai.prompts.staff_assistance import ACTION_PROMPT_TEMPLATE
from app.models.agent_jobs import AgentJobRecord

# A complaint stays off the officers' lists while its checks run, but never longer than this:
# a stopped worker must not hide complaints. All five attempts of a job fit inside it.
CHECK_WINDOW = timedelta(minutes=15)

AgentState = Literal["completed", "in_progress", "waiting", "failed", "not_run"]
FilingState = Literal["completed", "in_progress", "needs_attention"]

_ACTION = "real_world_action_agent"
# The order in which the agents run, with the job step that holds each result.
_ORDER: tuple[tuple[str, str], ...] = (
    ("conversational_intake_agent", "classification"),
    ("duplicate_detection_agent", "duplicates"),
    ("predictive_intelligence_agent", "prediction"),
    ("case_memory_rag_agent", "evidence"),
    ("safety_policy_agent", "policy"),
    (_ACTION, "action"),
)
_PROMPTS: dict[str, tuple[str, ...]] = {
    "conversational_intake_agent": (EXTRACTION_PROMPT_TEMPLATE, CLASSIFICATION_PROMPT_TEMPLATE),
    _ACTION: (ACTION_PROMPT_TEMPLATE,),
}
_DETAILS: dict[tuple[str, str], str] = {
    ("classification", "not_needed"): "Already read before the citizen sent it.",
    ("classification", "agreed"): "Chose the same type as the citizen.",
    ("classification", "different_category"): "Would choose another type. An officer decides.",
    ("classification", "uncertain"): "Not sure about the type. An officer decides.",
    ("classification", "same_as_open_incident"): "Same words and place as an open incident.",
    ("classification", "unavailable"): "The AI model did not answer. An officer decides.",
    ("duplicates", "unique"): "No similar open complaint.",
    ("duplicates", "grouped"): "Joined to an incident with the same problem.",
    ("duplicates", "already_grouped"): "Already part of an incident.",
    ("duplicates", "needs_review"): "May be a repeat. An officer checks.",
    ("duplicates", "disabled"): "Switched off in the settings.",
    ("prediction", "completed"): "Estimated the time to solve it.",
    ("prediction", "insufficient_data"): "Too few past cases for an estimate.",
    ("evidence", "found"): "Found similar past cases.",
    ("evidence", "no_similar_cases"): "No similar past case.",
    ("policy", "automation_permitted"): "Rules allow an automatic first step.",
    ("policy", "human_review"): "Rules require an officer to decide.",
    ("action", "work_order"): "Created a work order for the department.",
    ("action", "handed_over"): "Handed to an officer.",
    ("action", "failed"): "The work order did not go through. An officer takes over.",
}


class FilingAgent(BaseModel):
    """One agent and the fixed text it works from."""

    agent_id: str
    name: str
    purpose: str
    # Sent to the AI model. Empty for agents that run on rules, search or a trained model.
    prompts: tuple[str, ...]
    rules: tuple[str, ...]


class FilingStep(BaseModel):
    """What one agent did with one complaint."""

    agent_id: str
    state: AgentState
    detail: str | None = None


class FilingItem(BaseModel):
    """A recently received complaint and its six checks."""

    complaint_id: str
    category_code: str
    category_label: str
    # Left out for a sensitive complaint.
    location: str | None
    is_sensitive: bool
    received_at: datetime
    state: FilingState
    steps: tuple[FilingStep, ...]


class FilingResponse(BaseModel):
    """The agents once, and the newest complaints with their progress."""

    agents: tuple[FilingAgent, ...]
    items: tuple[FilingItem, ...]


def filing_agents() -> tuple[FilingAgent, ...]:
    """The six agents in the order in which they run."""
    contracts = {c.agent_id: c for c in SIX_AGENT_CONTRACTS}
    return tuple(
        FilingAgent(
            agent_id=agent_id,
            name=contracts[agent_id].name,  # type: ignore[index]
            purpose=contracts[agent_id].purpose,  # type: ignore[index]
            prompts=_PROMPTS.get(agent_id, ()),
            rules=contracts[agent_id].responsibilities,  # type: ignore[index]
        )
        for agent_id, _ in _ORDER
    )


def _action_outcome(checkpoint: Mapping[str, Any]) -> str:
    action = checkpoint.get("action", {})
    if action.get("outcome") == "failed":
        return "failed"
    ordered = action.get("tool") == CREATE_WORK_ORDER and "review" not in checkpoint
    return "work_order" if ordered else "handed_over"


def filing_steps(job: AgentJobRecord) -> tuple[FilingStep, ...]:
    """Read the six states from what the job has saved so far."""
    steps: list[FilingStep] = []
    stopped = False
    for agent_id, key in _ORDER:
        # The last agent plans, acts and may still call a person, so only the job's end counts.
        done = job.status == "succeeded" if agent_id == _ACTION else key in job.checkpoint
        if done and not stopped:
            outcome = (
                _action_outcome(job.checkpoint)
                if agent_id == _ACTION
                else str(job.checkpoint.get(key, {}).get("outcome"))
            )
            steps.append(
                FilingStep(
                    agent_id=agent_id,
                    state="failed" if outcome in {"unavailable", "failed"} else "completed",
                    detail=_DETAILS.get((key, outcome))
                    or (
                        "Did not finish. An officer checks this."
                        if outcome == "unavailable"
                        else outcome.replace("_", " ").capitalize() + "."
                    ),
                )
            )
            continue
        state: AgentState
        detail = None
        if job.status == "failed":
            state = "not_run" if stopped else "failed"
            detail = None if stopped else "Did not finish. An officer takes over."
        elif stopped or (job.status == "pending" and job.attempts == 0):
            state = "waiting"
        else:
            state = "in_progress"
            detail = "Trying again." if job.attempts > 1 or job.status == "pending" else None
        stopped = True
        steps.append(FilingStep(agent_id=agent_id, state=state, detail=detail))
    return tuple(steps)


def filing_state(job: AgentJobRecord, steps: tuple[FilingStep, ...]) -> FilingState:
    """The complaint as a whole."""
    if job.status in {"pending", "running"}:
        return "in_progress"
    return "completed" if all(s.state == "completed" for s in steps) else "needs_attention"
