"""Criterion-centred contracts, independent of v3/v5 wire outputs and storage."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Verdict = Literal["pass", "fail", "uncertain", "not_applicable"]
Dimension = Literal["factual_support", "rule_compliance", "answer_effectiveness", "risk_uncertainty"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Criterion(Contract):
    criterion_id: str = Field(pattern=r"^Q[1-6]$")
    name: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=600)
    applicability_rule: str = Field(min_length=1, max_length=1000)
    pass_conditions: str = Field(min_length=1, max_length=1000)
    fail_conditions: str = Field(min_length=1, max_length=1000)
    uncertain_conditions: str = Field(min_length=1, max_length=1000)
    required_evidence_types: tuple[Literal["policy", "verified_fact", "customer_report"], ...]
    critical: bool
    dimension_tags: tuple[Dimension, ...] = Field(min_length=1, max_length=4)
    rubric_version: str = Field(min_length=1, max_length=100)


class Rubric(Contract):
    rubric_version: str = Field(min_length=1, max_length=100)
    status: Literal["proposed_requires_owner_approval", "approved"]
    min_decidable: int = Field(ge=1, le=6)
    min_coverage: float = Field(gt=0, le=1, allow_inf_nan=False)
    criteria: tuple[Criterion, ...] = Field(min_length=6, max_length=6)


class CriterionSelection(Contract):
    criterion_id: str = Field(pattern=r"^Q[1-6]$")
    verdict: Verdict
    applicability_reason: str = Field(min_length=1, max_length=600, repr=False)
    draft_span_ids: tuple[str, ...] = Field(max_length=12)
    policy_span_ids: tuple[str, ...] = Field(max_length=12)
    fact_span_ids: tuple[str, ...] = Field(max_length=12)
    reason: str = Field(min_length=1, max_length=1000, repr=False)
    missing_information: tuple[str, ...] = Field(max_length=8)


class SelectedReview(Contract):
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    results: tuple[CriterionSelection, ...] = Field(min_length=6, max_length=6)


class DraftSpan(Contract):
    span_id: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=12000, repr=False)


class Usage(Contract):
    provider: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,80}$")
    model: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    deployment: str | None = Field(max_length=100)
    input_tokens: int | None = Field(ge=0)
    output_tokens: int | None = Field(ge=0)
    total_tokens: int | None = Field(ge=0)
    llm_latency_ms: float | None = Field(ge=0, allow_inf_nan=False)


class ReviewProviderError(RuntimeError):
    """Safe transport failure; no raw SDK exception or prompt retained."""

    def __init__(self, code: str, usage: Usage | None = None):
        self.code = code
        self.usage = usage
        super().__init__(code)


class Finding(Contract):
    finding_id: str
    criterion_id: str
    verdict: Literal["fail", "uncertain"]
    critical: bool
    dimension_tags: tuple[Dimension, ...]
    draft_span_ids: tuple[str, ...]


class Metrics(Contract):
    completed_checks: int
    applicable_checks: int
    decidable_checks: int
    passed_checks: int
    failed_checks: int
    uncertain_checks: int
    critical_failed_checks: int
    critical_uncertain_checks: int
    evaluation_coverage: float | None
    quality_pass_ratio: float | None


class ReviewResult(Contract):
    evaluation_id: UUID
    contract_version: Literal["quality_review_v1"] = "quality_review_v1"
    evaluator_version: str
    rubric_version: str
    rubric_hash: str
    prompt_version: str
    prompt_hash: str
    input_hash: str
    ticket_id: int
    draft_id: UUID
    retrieval_run_id: UUID
    evaluated_at: str
    execution_status: Literal["completed", "failed"]
    overall_status: Literal["no_obvious_issue", "suspected_critical", "needs_human_review", "insufficient_evidence", "evaluation_failed"]
    criterion_results: tuple[CriterionSelection, ...]
    draft_spans: tuple[DraftSpan, ...]
    findings: tuple[Finding, ...]
    dimension_summary: dict[str, tuple[str, ...]]
    metrics: Metrics | None
    usage: Usage | None
    error_code: str | None
    requires_human_review: Literal[True] = True
