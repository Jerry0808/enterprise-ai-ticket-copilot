"""Opt-in, single-use Azure transport for the isolated criterion review.

Importing/constructing does not connect. Never wired to production or dotenv.
Caller needs fresh authorization before invoking with a real SDK.
"""
from contextlib import suppress
from copy import deepcopy
from hashlib import sha256
import json
from time import perf_counter
from threading import Lock

from openai import AzureOpenAI

from services.draft_generation_provider import (
    AZURE_API_VERSION, SDK_TIMEOUT_SECONDS, DraftGenerationError,
    _azure_settings, _safe_call, _tokens,
)
from services.quality_contracts import EvidenceError
from services.quality_review_diagnostics import (
    ReferenceEvidenceError, reference_projection, VALIDATOR_VERSION,
)
from services.quality_review_contracts import ReviewProviderError, Usage
from services.quality_review_service import (
    Completion, load_rubric, prepare_request, validate_selection, digest,
)

EXPECTED_MODEL = "gpt-4.1-mini-2025-04-14"
TRANSPORT_VERSION = "azure_quality_review_transport_2_reference_diagnostics"
MAX_COMPLETION_TOKENS = 2500
# Conservative Azure JSON Schema subset. These checks remain in Pydantic /
# validate_selection; removing wire annotations does NOT relax backend validation.
BACKEND_ONLY = {"minLength", "maxLength", "pattern", "format", "minimum", "maximum",
    "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minItems", "maxItems", "uniqueItems"}


def transport_schema(schema):
    def visit(node):
        if isinstance(node, list):
            return [visit(child) for child in node]
        if not isinstance(node, dict):
            return node
        return {key: visit(value) for key, value in node.items() if key not in BACKEND_ONLY}
    return visit(deepcopy(schema))


class AzureReviewAdapter:
    """Exactly one SDK request per instance, including failed/unknown attempts.

    This local lock is NOT durable idempotency. A future worker must reserve DB
    claim/budget before constructing the adapter. No automatic retry/fallback.
    """

    def __init__(self, bundle, *, rubric=None):
        self.bundle = bundle
        self.rubric = rubric or load_rubric()
        self._request = prepare_request(bundle, self.rubric)
        self._lock = Lock()
        self._used = False
        self._usage = None
        self._code = None
        self._http_status = None
        self._latency = None
        self._raw_hash = None
        self._selections = ()
        self._evidence_diagnostic = None
        self._reference_replay = None

    @property
    def request(self):
        return deepcopy(self._request)

    def __call__(self, request):
        if request != self._request or request != prepare_request(self.bundle, self.rubric):
            raise ReviewProviderError("adapter_request_mismatch")
        with self._lock:
            if self._used:
                raise ReviewProviderError("adapter_already_used")
            self._used = True
        # Errors are raised outside the exception handler to avoid retaining raw
        # SDK / Pydantic input in exception contexts or tracebacks.
        failure = None
        try:
            return self._invoke()
        except DraftGenerationError as error:
            failure, self._http_status = error.reason, error.http_status
        except EvidenceError as error:
            # Let the engine preserve its existing allowlisted contract code.
            failure = error.code
        except Exception:
            failure = "invalid_provider_response"
        self._code = failure
        raise ReviewProviderError(failure, self._usage)

    def _invoke(self):
        endpoint, key, deployment = _azure_settings()
        client = _safe_call(lambda: AzureOpenAI(azure_endpoint=endpoint, api_key=key,
            api_version=AZURE_API_VERSION, timeout=SDK_TIMEOUT_SECONDS, max_retries=0))
        started = perf_counter()
        try:
            response = _safe_call(lambda: client.chat.completions.create(
                model=deployment, temperature=0, max_completion_tokens=MAX_COMPLETION_TOKENS,
                messages=[{"role":"system", "content":self.request["system_prompt"]},
                          {"role":"user", "content":self.request["user_payload"]}],
                response_format={"type":"json_schema", "json_schema":{
                    "name":"quality_review_v1", "strict":True,
                    "schema":transport_schema(self.request["response_schema"])}}))
        finally:
            self._latency = max(0.0, (perf_counter() - started) * 1000)
            with suppress(Exception):
                client.close()
        model = getattr(response, "model", None)
        if not isinstance(model, str):
            raise DraftGenerationError("invalid_provider_response")
        usage = getattr(response, "usage", None)
        self._usage = Usage(provider="azure_openai", model=model, deployment=deployment,
            input_tokens=_tokens(usage, "prompt_tokens"), output_tokens=_tokens(usage, "completion_tokens"),
            total_tokens=_tokens(usage, "total_tokens"), llm_latency_ms=self._latency)
        if model != EXPECTED_MODEL:
            raise DraftGenerationError("unexpected_evaluation_model")
        if len(response.choices) != 1:
            raise DraftGenerationError("invalid_provider_response")
        choice = response.choices[0]
        if getattr(choice.message, "refusal", None) or choice.finish_reason == "content_filter":
            raise DraftGenerationError("refusal")
        if choice.finish_reason == "length":
            raise DraftGenerationError("truncated_output")
        if choice.finish_reason != "stop":
            raise DraftGenerationError("incomplete_output")
        raw = choice.message.content
        if isinstance(raw, str):
            self._raw_hash = sha256(raw.encode()).hexdigest()
        try:
            selected = validate_selection(raw, self.bundle, self.rubric)
        except ReferenceEvidenceError as error:
            self._evidence_diagnostic = error.diagnostic
            self._reference_replay = reference_projection(raw, self.bundle)
            raise
        self._selections = tuple(dict(criterion_id=item.criterion_id, verdict=item.verdict,
            draft_span_ids=list(item.draft_span_ids), policy_span_ids=list(item.policy_span_ids),
            fact_span_ids=list(item.fact_span_ids)) for item in selected.results)
        # Never return unprocessed free-text reasons to a logging boundary.
        return Completion(selected.model_dump_json(), self._usage)

    def diagnostic(self):
        """Text-free snapshot for caller-controlled storage. No automatic I/O.

        Only accepted references are retained. A bad output is failed, not
        repaired. No raw response, reasons, credentials, endpoint or Prompt.
        """
        payload = json.loads(self.request["user_payload"])
        usage = self._usage.model_dump(mode="json", exclude={"deployment"}) if self._usage else None
        # Model strings are not blindly logged if a provider returned an alien ID.
        if usage and usage["model"] != EXPECTED_MODEL:
            usage["model"] = "unexpected_model_redacted"
        safe_codes = {"timeout", "authentication_failed", "rate_limited", "connection_failed",
            "provider_unavailable", "provider_error", "missing_azure_configuration", "invalid_azure_configuration",
            "refusal", "truncated_output", "incomplete_output", "invalid_provider_response", "invalid_usage",
            "unexpected_evaluation_model", "invalid_criterion_output", "review_input_hash_mismatch",
            "missing_or_duplicate_criterion", "invalid_criterion_evidence", "criterion_draft_missing",
            "not_applicable_has_evidence_or_gap", "uncertain_gap_missing", "pass_has_unresolved_gap",
            "criterion_policy_support_missing", "operation_record_missing", "commitment_support_missing",
            "invalid_sanitized_criterion", "required_question_not_applicable"}
        return dict(transport_version=TRANSPORT_VERSION, used=self._used,
            prompt_version=payload["prompt_version"], prompt_hash=payload["prompt_hash"],
            rubric_version=payload["rubric"]["rubric_version"], rubric_hash=self.request["rubric_hash"],
            input_hash=self.request["input_hash"], wire_schema_hash=digest(transport_schema(self.request["response_schema"])),
            parameters=dict(api_version=AZURE_API_VERSION, temperature=0,
                max_completion_tokens=MAX_COMPLETION_TOKENS, timeout=SDK_TIMEOUT_SECONDS, max_retries=0),
            error_code=self._code if self._code in safe_codes else "provider_error" if self._code else None,
            http_status=self._http_status, sdk_elapsed_ms=self._latency, usage=usage,
            raw_response_hash=self._raw_hash, selections=deepcopy(self._selections),
            replay_scope="accepted_structure_and_ids_only_not_semantics",
            validator_version=VALIDATOR_VERSION,
            evidence_failure=deepcopy(self._evidence_diagnostic),
            reference_replay=deepcopy(self._reference_replay))
