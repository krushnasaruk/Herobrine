"""OpenAI-compatible HTTP AIModelProvider adapter with bounded retries and strict JSON checks."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Mapping
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.ai.models import ConfidenceSource, TokenUsage
from app.ai.providers.base import (
    AIProviderInvalidOutputError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    AITask,
    ProviderStructuredResult,
)
from app.core.logging import APP_LOGGER_NAME
from app.core.security import redact_contact_details

TModel = TypeVar("TModel", bound=BaseModel)

_logger = logging.getLogger(f"{APP_LOGGER_NAME}.ai.openai_compatible")
_RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


def _strip_markdown_json_fence(raw: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return cleaned


def _without_contact_details(value: Any) -> Any:
    """Remove phone or ID numbers and e-mail addresses from every text in a payload."""
    if isinstance(value, str):
        return redact_contact_details(value)
    if isinstance(value, Mapping):
        return {key: _without_contact_details(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_without_contact_details(item) for item in value]
    return value


class OpenAICompatibleAIProvider:
    """Async structured-output adapter for OpenAI-compatible chat completion APIs."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        provider_name: str = "openai_compatible",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._provider_name = provider_name
        self._transport = transport

    @property
    def provider_name(self) -> str:
        """Configured provider identifier."""
        return self._provider_name

    @property
    def model_name(self) -> str:
        """Configured model identifier."""
        return self._model_name

    def _build_request_body(
        self,
        *,
        system_prompt: str,
        input_payload: Mapping[str, Any],
        output_schema: type[BaseModel],
    ) -> dict[str, Any]:
        schema = output_schema.model_json_schema()
        body: dict[str, Any] = {"model": self._model_name, "temperature": 0.0}
        raw_input = dict(input_payload)
        raw_image_b64 = raw_input.pop("_image_jpeg_base64", None)
        image_b64 = (
            raw_image_b64.strip()
            if isinstance(raw_image_b64, str) and raw_image_b64.strip()
            else None
        )
        # json_object mode only promises valid JSON, so the model must be told the field names.
        instructions = (
            f"{system_prompt}\n\nReply with one JSON object that matches this JSON Schema, "
            f"and nothing else:\n{json.dumps(schema)}"
        )
        # This text leaves the machine: the service never gets phone numbers or e-mails.
        payload = _without_contact_details(raw_input)
        body["response_format"] = {"type": "json_object"}
        user_text = json.dumps(payload, ensure_ascii=False)
        user_content: str | list[dict[str, Any]]
        if image_b64 is not None:
            user_content = [
                {"type": "text", "text": user_text},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                },
            ]
        else:
            user_content = user_text
        body["messages"] = [
            {"role": "system", "content": instructions},
            {"role": "user", "content": user_content},
        ]
        return body

    async def generate_structured(
        self,
        *,
        task: AITask,
        prompt_version: str,
        system_prompt: str,
        input_payload: Mapping[str, Any],
        output_schema: type[TModel],
    ) -> ProviderStructuredResult[TModel]:
        """Call remote /chat/completions and validate JSON against output_schema."""
        endpoint = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = self._build_request_body(
            system_prompt=system_prompt,
            input_payload=input_payload,
            output_schema=output_schema,
        )

        last_error: Exception | None = None
        response: httpx.Response | None = None
        async with httpx.AsyncClient(
            timeout=self._timeout_seconds,
            transport=self._transport,
        ) as client:
            for attempt in range(self._max_retries + 1):
                try:
                    response = await client.post(endpoint, headers=headers, json=body)
                    if response.status_code in _RETRYABLE_STATUS_CODES:
                        last_error = AIProviderUnavailableError(
                            f"Remote AI endpoint returned HTTP {response.status_code}.",
                            # Over the quota: the triage graph must not repeat these attempts.
                            code="ai_provider_busy"
                            if response.status_code == 429
                            else "ai_provider_unavailable",
                        )
                        if attempt < self._max_retries:
                            await asyncio.sleep(0.15 * (attempt + 1))
                            continue
                        raise last_error
                    break
                except httpx.TimeoutException as exc:
                    last_error = exc
                    if attempt < self._max_retries:
                        await asyncio.sleep(0.15 * (attempt + 1))
                        continue
                    _logger.warning(
                        "Remote AI request timed out",
                        extra={"context": {"task": task, "attempts": attempt + 1}},
                    )
                    raise AIProviderTimeoutError("Remote AI request timed out.") from exc
                except httpx.HTTPError as exc:
                    last_error = exc
                    if attempt < self._max_retries:
                        await asyncio.sleep(0.15 * (attempt + 1))
                        continue
                    _logger.warning(
                        "Remote AI transport failed",
                        extra={"context": {"task": task, "error_type": type(exc).__name__}},
                    )
                    raise AIProviderUnavailableError("Remote AI provider transport error.") from exc

        if response is None:
            raise AIProviderUnavailableError("Remote AI request produced no response.")
        if response.status_code >= 400:
            _logger.warning(
                "Remote AI endpoint rejected request",
                extra={"context": {"task": task, "status_code": response.status_code}},
            )
            raise AIProviderUnavailableError(
                f"Remote AI provider returned HTTP {response.status_code}."
            )

        try:
            payload = response.json()
            choices = payload.get("choices") or []
            if not isinstance(choices, list) or not choices:
                raise AIProviderInvalidOutputError("AI response missing choices array.")
            message = choices[0].get("message") or {}
            content = message.get("content")
            if not isinstance(content, str) or not content.strip():
                raise AIProviderInvalidOutputError("AI response missing structured content string.")
            cleaned_json = _strip_markdown_json_fence(content)
            parsed = output_schema.model_validate_json(cleaned_json)
        except AIProviderInvalidOutputError:
            raise
        except (ValueError, ValidationError, TypeError, KeyError) as exc:
            raise AIProviderInvalidOutputError(
                "AI response could not be validated against strict schema."
            ) from exc

        usage_raw = payload.get("usage") if isinstance(payload, dict) else None
        token_usage = TokenUsage()
        if isinstance(usage_raw, dict):
            token_usage = TokenUsage(
                prompt_tokens=max(0, int(usage_raw.get("prompt_tokens") or 0)),
                completion_tokens=max(0, int(usage_raw.get("completion_tokens") or 0)),
                total_tokens=max(0, int(usage_raw.get("total_tokens") or 0)),
            )

        return ProviderStructuredResult(
            parsed=parsed,
            provider=self._provider_name,
            model=self._model_name,
            confidence_source=ConfidenceSource.MODEL_REPORTED,
            token_usage=token_usage,
            prompt_version=prompt_version,
        )
