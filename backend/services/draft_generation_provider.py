"""Unwired text-generation boundary; callers own privacy, prompts and citations.

Only prepared outbound text belongs here. No retrieval, persistence, fallback or
dotenv loading occurs here. The application supplies credentials via environment.
"""
from __future__ import annotations

import json
import os
from contextlib import suppress
from dataclasses import dataclass
from time import perf_counter
from typing import TYPE_CHECKING, Callable, Literal, TypeVar
from urllib.parse import urlsplit

from google import genai
from google.genai import types
from openai import AzureOpenAI
from pydantic import ValidationError

if TYPE_CHECKING:
    from services.document_reply_service import InternalReply

ProviderId = Literal["existing_gemini", "azure_gpt41_nano"]
AZURE_API_VERSION = "2024-10-21"  # Same API as the isolated Azure connection test.
SDK_TIMEOUT_SECONDS = 60.0
T = TypeVar("T")


class DraftGenerationError(RuntimeError):
    """Allowlisted reason and numeric status only; never retain provider payloads."""

    def __init__(self, reason: str, http_status: int | None = None):
        self.reason = reason
        self.http_status = http_status
        super().__init__(reason)


@dataclass(frozen=True)
class DraftGenerationResult:
    provider_id: ProviderId
    model_name: str
    deployment_name: str | None
    content: InternalReply
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    llm_latency_ms: float


def _safe_call(call: Callable[[], T]) -> T:
    # Raise outside except: even __context__ must not retain raw SDK errors.
    reason, status = "provider_error", None
    try:
        return call()
    except Exception as error:
        code = getattr(error, "status_code", None)
        if code is None:
            code = getattr(error, "code", None)
        status = code if type(code) is int and 100 <= code <= 599 else None
        names = {cls.__name__ for cls in type(error).__mro__}
        if names & {"APITimeoutError", "TimeoutException", "TimeoutError"}:
            reason = "timeout"
        elif status == 401:
            reason = "authentication_failed"
        elif status == 429:
            reason = "rate_limited"
        elif status in {502, 503, 504}:
            reason = "provider_unavailable"
        elif names & {"APIConnectionError", "ConnectError"}:
            reason = "connection_failed"
    raise DraftGenerationError(reason, status)


def _measured(call: Callable[[], T]) -> tuple[T, float]:
    started = perf_counter()
    response = _safe_call(call)
    return response, max(0.0, (perf_counter() - started) * 1000)


def _validated_reply(value: object) -> InternalReply:
    # Reuse without moving the existing model or eagerly loading legacy services.
    from services.document_reply_service import InternalReply
    reason = "invalid_structured_output"
    try:
        if isinstance(value, str):
            value = json.loads(value)
        elif isinstance(value, InternalReply):
            value = value.model_dump()
        reply = InternalReply.model_validate(value, strict=True, extra="forbid")
    except json.JSONDecodeError:
        reason = "invalid_json"
    except (ValidationError, TypeError, ValueError):
        pass
    else:
        if reply.internal_reply.strip():
            return reply
        reason = "empty_draft"
    raise DraftGenerationError(reason)


def _tokens(usage: object, name: str) -> int | None:
    value = getattr(usage, name, None)
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise DraftGenerationError("invalid_usage")
    return value


def _azure_settings() -> tuple[str, str, str]:
    values = tuple(os.environ.get(name, "").strip() for name in (
        "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT"))
    if not all(values):
        raise DraftGenerationError("missing_azure_configuration")
    endpoint, key, deployment = values
    try:
        url = urlsplit(endpoint)
        valid = url.scheme == "https" and bool(url.hostname) and not (
            url.username or url.password or url.query or url.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise DraftGenerationError("invalid_azure_configuration")
    return endpoint, key, deployment


def generate_draft(*, provider_id: ProviderId, system_prompt: str,
                   user_prompt: str) -> DraftGenerationResult:
    """Generate once; no global model mutation or existing workflow changes."""
    if provider_id not in ("existing_gemini", "azure_gpt41_nano"):
        raise DraftGenerationError("unsupported_provider")
    if not isinstance(system_prompt, str) or not system_prompt.strip() or not (
        isinstance(user_prompt, str) and user_prompt.strip()):
        raise DraftGenerationError("invalid_prompt")

    deployment = None
    if provider_id == "azure_gpt41_nano":
        endpoint, key, deployment = _azure_settings()
        from services.document_reply_service import InternalReply
        schema = InternalReply.model_json_schema()
        schema["additionalProperties"] = False
        client = _safe_call(lambda: AzureOpenAI(azure_endpoint=endpoint, api_key=key,
            api_version=AZURE_API_VERSION, timeout=SDK_TIMEOUT_SECONDS, max_retries=0))
        try:
            response, latency = _measured(lambda: client.chat.completions.create(
                model=deployment,
                messages=[{"role": "system", "content": system_prompt},
                          {"role": "user", "content": user_prompt}],
                response_format={"type": "json_schema", "json_schema": {
                    "name": "InternalReply", "strict": True, "schema": schema}}))
        finally:
            # Cleanup must not mask generation results or safe errors.
            with suppress(Exception):
                client.close()
        if len(response.choices) != 1:
            raise DraftGenerationError("invalid_provider_response")
        choice = response.choices[0]
        if choice.message.refusal or choice.finish_reason == "content_filter":
            raise DraftGenerationError("refusal")
        if choice.finish_reason == "length":
            raise DraftGenerationError("truncated_output")
        if choice.finish_reason != "stop":
            raise DraftGenerationError("incomplete_output")
        content = _validated_reply(choice.message.content)
        model = response.model
        usage = response.usage
        token_fields = ("prompt_tokens", "completion_tokens", "total_tokens")
    else:
        from services.document_reply_service import InternalReply
        from services.llm_service import LLM_MODEL
        client = _safe_call(lambda: genai.Client(http_options=types.HttpOptions(
            timeout=int(SDK_TIMEOUT_SECONDS * 1000),
            retry_options=types.HttpRetryOptions(attempts=1))))
        try:
            response, latency = _measured(lambda: client.models.generate_content(
                model=LLM_MODEL, contents=user_prompt,
                config={"system_instruction": system_prompt,
                        "response_mime_type": "application/json", "response_schema": InternalReply}))
        finally:
            with suppress(Exception):
                client.close()
        if response.prompt_feedback and response.prompt_feedback.block_reason:
            raise DraftGenerationError("refusal")
        if not response.candidates or len(response.candidates) != 1:
            raise DraftGenerationError("invalid_provider_response")
        finish = response.candidates[0].finish_reason
        if finish == types.FinishReason.MAX_TOKENS:
            raise DraftGenerationError("truncated_output")
        if finish in (types.FinishReason.SAFETY, types.FinishReason.BLOCKLIST,
                      types.FinishReason.PROHIBITED_CONTENT, types.FinishReason.SPII,
                      types.FinishReason.RECITATION):
            raise DraftGenerationError("refusal")
        if finish != types.FinishReason.STOP:
            raise DraftGenerationError("incomplete_output")
        content = _validated_reply(response.parsed)
        model = response.model_version or LLM_MODEL
        usage = response.usage_metadata
        token_fields = ("prompt_token_count", "candidates_token_count", "total_token_count")

    if not isinstance(model, str) or not model.strip():
        raise DraftGenerationError("invalid_provider_response")
    return DraftGenerationResult(provider_id, model, deployment, content,
        *(_tokens(usage, field) for field in token_fields), llm_latency_ms=latency)
