"""Unit tests for the six agent contracts and the one hosted model they share."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from app.ai.agent_contracts import SIX_AGENT_CONTRACTS, get_agent_contracts_summary
from app.ai.models import (
    CategoryClassificationSuggestion,
    ConfidenceSource,
    StructuredGrievanceExtraction,
)
from app.ai.orchestration.nodes import (
    _validate_classification_against_master_data,
    call_provider_bounded,
)
from app.ai.prompts import EXTRACTION_PROMPT_TEMPLATE, EXTRACTION_PROMPT_VERSION
from app.ai.providers.base import (
    AIProviderInvalidOutputError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    CategoryCandidateContext,
)
from app.ai.providers.openai_compatible import OpenAICompatibleAIProvider
from app.api.container import build_default_container
from app.core.config import Settings

pytestmark = pytest.mark.unit


async def test_think_block_stripping_and_offline_fail_closed() -> None:
    """Verify <think> JSON unwrapping and typed unavailable error when offline."""
    extracted = {
        "language": "mr",
        "language_uncertain": False,
        "summary": "Streetlight dark near Ambajogai road",
        "description": "अंबाजोगाई रोडवर पथदिवे बंद आहेत.",
        "category_candidate": "c009",
        "subcategory_candidate": None,
        "location": {
            "locality": "Ambajogai Road",
            "landmark": None,
            "taluka": None,
            "jurisdiction": "Nanded",
        },
        "urgency": "high",
        "reported_duration": "3 days",
        "missing_information": [],
        "requires_clarification": False,
        "sensitive_content_detected": False,
    }

    def _ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        wrapped_content = (
            f"<think>Analyzing Marathi grievance</think>\n```json\n{json.dumps(extracted)}\n```"
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": wrapped_content}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 60, "total_tokens": 180},
            },
        )

    provider = OpenAICompatibleAIProvider(
        base_url="https://models.example.invalid/v1",
        api_key="test-key",
        model_name="hosted-model",
        max_retries=0,
        transport=httpx.MockTransport(_ok_handler),
    )
    res = await provider.generate_structured(
        task="extract",
        prompt_version=EXTRACTION_PROMPT_VERSION,
        system_prompt=EXTRACTION_PROMPT_TEMPLATE,
        input_payload={"message": "अंबाजोगाई रोडवर पथदिवे बंद आहेत."},
        output_schema=StructuredGrievanceExtraction,
    )
    assert res.parsed.language.value == "mr"
    assert res.parsed.category_candidate == "c009"
    assert res.provider == "openai_compatible"

    def _offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    offline_provider = OpenAICompatibleAIProvider(
        base_url="https://models.example.invalid/v1",
        api_key="test-key",
        model_name="hosted-model",
        max_retries=0,
        transport=httpx.MockTransport(_offline_handler),
    )
    with pytest.raises(AIProviderUnavailableError):
        await offline_provider.generate_structured(
            task="extract",
            prompt_version=EXTRACTION_PROMPT_VERSION,
            system_prompt=EXTRACTION_PROMPT_TEMPLATE,
            input_payload={"message": "Test offline handling"},
            output_schema=StructuredGrievanceExtraction,
        )


def test_six_runtime_agent_contracts_share_single_llm() -> None:
    """Verify 6 distinct agent contracts share one model instance and keep policy deterministic."""
    assert len(SIX_AGENT_CONTRACTS) == 6
    by_id = {c.agent_id: c for c in SIX_AGENT_CONTRACTS}
    assert by_id["safety_policy_agent"].uses_shared_llm is False
    assert by_id["predictive_intelligence_agent"].uses_shared_llm is False
    assert by_id["conversational_intake_agent"].uses_shared_llm is True

    settings = Settings.for_testing(ai_provider="openai_compatible", ai_model="hosted-model")
    summary = get_agent_contracts_summary(settings)
    assert summary["shared_ai_provider"] == "openai_compatible"
    assert summary["shared_ai_model"] == "hosted-model"
    assert summary["shared_llm_instance_count"] == 1


def test_agent_contracts_name_only_things_that_exist() -> None:
    """Events, services, test files and tools in a contract must be real."""
    backend = Path(__file__).resolve().parents[2]
    source = "\n".join(p.read_text(encoding="utf-8") for p in (backend / "app").rglob("*.py"))
    declared = (backend / "app" / "ai" / "agent_contracts.py").read_text(encoding="utf-8")
    code = source.replace(declared, "")
    container = build_default_container(Settings.for_testing(persistence_backend="memory"))
    granted: set[str] = set()
    for contract in SIX_AGENT_CONTRACTS:
        assert contract.trigger
        assert contract.failure_policy
        assert contract.input_schema.model_json_schema()["properties"]
        assert contract.output_schema.model_json_schema()["properties"]
        for service in contract.services_called:
            assert f"class {service}" in code, service
        for event in contract.audit_events:
            name = event.replace("agent_tool_", "") if event.startswith("agent_tool_") else event
            assert f'"{name}"' in code, event
        for path in contract.tests:
            assert (backend / path).is_file(), path
        granted |= set(contract.allowed_action_tools)
    assert granted == set(container.agent_tools.tool_names)


_EXTRACTION_REPLY = {"language": "en", "summary": "s", "description": "d"}


def _reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


@pytest.mark.parametrize(
    ("confidence", "first_step", "expected"),
    [
        (0.9, "c001", ConfidenceSource.MODEL_REPORTED),
        (0.9, "C001 | - | Sanitation", ConfidenceSource.MODEL_REPORTED),
        (0.9, "c002", ConfidenceSource.MISSING),
        (0.9, None, ConfidenceSource.MISSING),
        (None, "c001", ConfidenceSource.MISSING),
    ],
)
def test_confidence_provenance_comes_from_the_provider(
    confidence: float | None, first_step: str | None, expected: ConfidenceSource
) -> None:
    """Ignore the model's own source label, and its score unless both steps agree."""
    result = _validate_classification_against_master_data(
        suggestion=CategoryClassificationSuggestion(
            category_code="c001",
            confidence=confidence,
            confidence_source=ConfidenceSource.MOCK_DETERMINISTIC,
        ),
        categories=(CategoryCandidateContext("c001", "Sanitation", None, None, "", False, False),),
        provider_source=ConfidenceSource.MODEL_REPORTED,
        first_step_category=first_step,
    )
    assert result.confidence_source == expected


async def test_remote_model_never_receives_phone_numbers_or_emails() -> None:
    """A hosted model gets the problem, but not how to reach the citizen."""
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["messages"][1]["content"])
        return _reply(json.dumps(_EXTRACTION_REPLY))

    provider = OpenAICompatibleAIProvider(
        base_url="https://models.example.invalid/v1",
        api_key="test-key",
        model_name="hosted-model",
        transport=httpx.MockTransport(handler),
    )
    await provider.generate_structured(
        task="extract",
        prompt_version="test",
        system_prompt="Extract.",
        input_payload={
            "message": "Pothole near the school, call 9876543210 or asha@example.com",
            "history": [{"text": "फोन ९८७६५४३२१०"}],
            "asked": 2,
        },
        output_schema=StructuredGrievanceExtraction,
    )
    assert "Pothole near the school" in sent[0]
    assert not any(part in sent[0] for part in ("9876543210", "asha@example.com", "९८७६५४३२१०"))


async def _extract(
    handler: Callable[[httpx.Request], httpx.Response], settings: Settings
) -> StructuredGrievanceExtraction:
    provider = OpenAICompatibleAIProvider(
        base_url="https://models.example.invalid/v1",
        api_key="test-key",
        model_name="hosted-model",
        max_retries=settings.ai_max_retries,
        transport=httpx.MockTransport(handler),
    )
    result, _ = await call_provider_bounded(
        provider=provider,
        settings=settings,
        task="extract",
        prompt_version=EXTRACTION_PROMPT_VERSION,
        system_prompt=EXTRACTION_PROMPT_TEMPLATE,
        input_payload={"message": "pothole"},
        output_schema=StructuredGrievanceExtraction,
    )
    return result.parsed


async def test_failures_are_typed() -> None:
    """Report a refused request, a timeout and broken output as different errors."""

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    def malformed(request: httpx.Request) -> httpx.Response:
        return _reply('{"language": "en", "summary": "cut o')

    settings = Settings.for_testing(ai_max_retries=0)
    with pytest.raises(AIProviderUnavailableError):
        await _extract(refused, settings)
    with pytest.raises(AIProviderTimeoutError):
        await _extract(slow, settings)
    with pytest.raises(AIProviderInvalidOutputError):
        await _extract(malformed, settings)


async def test_a_used_up_quota_is_not_retried_twice_over() -> None:
    """A 429 gets one request plus two retries, not that many again for every graph retry."""
    calls = 0

    def limited(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, json={"error": "quota"})

    with pytest.raises(AIProviderUnavailableError) as busy:
        await _extract(limited, Settings.for_testing(ai_max_retries=2))
    assert busy.value.code == "ai_provider_busy"
    assert calls == 3
