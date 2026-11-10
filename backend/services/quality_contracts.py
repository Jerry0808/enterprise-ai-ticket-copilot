"""Offline evidence-review contracts. No provider, persistence or send authority.

Verdicts remain semantic judgments supplied by an evaluator. These contracts
make the judgments inspectable; valid IDs cannot prove semantic correctness.
"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


Dimension = Literal["factual_support", "rule_compliance", "answer_effectiveness", "risk_uncertainty"]
DIMENSIONS: tuple[Dimension, ...] = (
    "factual_support", "rule_compliance", "answer_effectiveness", "risk_uncertainty",
)
Verdict = Literal["pass", "fail", "uncertain", "not_applicable"]
Role = Literal["customer_report", "verified_fact", "draft", "policy"]
Category = Literal["none", "unsupported_claim", "policy_violation", "missing_condition",
                   "incomplete_answer", "insufficient_evidence", "unsupported_commitment",
                   "privacy_risk", "other"]


class EvidenceError(ValueError):
    """Allowlisted application error. Never include provider or source text."""

    def __init__(self, code: str, *, check_index: int | None = None):
        super().__init__(code)
        self.code = code
        self.check_index = check_index


class FrozenContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class TextSpan(FrozenContract):
    span_id: str = Field(min_length=1, max_length=100)
    role: Role
    text: str = Field(min_length=1, max_length=12000, repr=False)
    source_id: str | None


class PolicyParagraph(FrozenContract):
    paragraph_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    text: str = Field(min_length=1, max_length=12000, repr=False)


class PolicySource(FrozenContract):
    # G: labels are generation candidates; V: labels are verification context.
    source_id: str = Field(pattern=r"^(G:S[1-5]|V:[A-Za-z0-9_.-]{1,64})$")
    document_key: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    section_key: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    version: str = Field(min_length=1, max_length=64)
    authority: Literal["AUTHORITATIVE_POLICY", "INTERNAL_SOP", "DERIVED_GUIDANCE"]
    paragraphs: tuple[PolicyParagraph, ...] = Field(min_length=1, max_length=64)


class TicketSnapshot(FrozenContract):
    ticket_id: int = Field(gt=0)
    customer_issue: str = Field(min_length=1, max_length=16000, repr=False)


class DraftSnapshot(FrozenContract):
    draft_id: UUID
    ticket_id: int = Field(gt=0)
    retrieval_run_id: UUID
    text: str = Field(min_length=1, max_length=12000, repr=False)


class RetrievalSnapshot(FrozenContract):
    retrieval_run_id: UUID
    ticket_id: int = Field(gt=0)
    sources: tuple[PolicySource, ...] = Field(max_length=12)


class RiskProfile(FrozenContract):
    version: str = Field(min_length=1, max_length=64)
    approved: bool
    critical_categories: tuple[Category, ...] = Field(max_length=8)


class EvidenceBundle(FrozenContract):
    contract_version: Literal["quality_evidence_v5"] = "quality_evidence_v5"
    rubric_version: Literal["four_dimensions_v4"] = "four_dimensions_v4"
    evaluator_version: Literal["evidence_checks_v1"] = "evidence_checks_v1"
    ticket_id: int = Field(gt=0)
    draft_id: UUID
    retrieval_run_id: UUID
    evidence_scope: Literal["bounded", "insufficient"]
    safety_policy: str
    sources: tuple[PolicySource, ...]
    spans: tuple[TextSpan, ...]
    risk_profile: RiskProfile
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class PrerequisiteCheck(FrozenContract):
    policy_span_id: str
    requirement: str = Field(min_length=1, max_length=600)
    state: Literal["established", "not_established", "unknown"]
    fact_span_ids: tuple[str, ...] = Field(max_length=8)


class EvidenceCheck(FrozenContract):
    """Server-owned resolved representation, NOT the model's wire schema."""
    check_id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,40}$")
    dimension: Dimension
    claim_type: Literal["description", "policy_statement", "verified_operation", "answer", "uncertainty"]
    verdict: Verdict
    reason: str = Field(min_length=1, max_length=600)
    draft_span_ids: tuple[str, ...] = Field(max_length=8)
    policy_span_ids: tuple[str, ...] = Field(max_length=8)
    case_span_ids: tuple[str, ...] = Field(max_length=8)
    prerequisites: tuple[PrerequisiteCheck, ...] = Field(max_length=8)
    issue_id: str | None = Field(pattern=r"^[A-Za-z0-9_.-]{1,40}$")
    category: Category


class ConditionAssessment(FrozenContract):
    requirement: str = Field(min_length=1, max_length=600)
    state: Literal["established", "not_established", "unknown"]
    fact_span_ids: tuple[str, ...] = Field(max_length=8)


class PolicyAssessment(FrozenContract):
    policy_span_id: str
    conditions: tuple[ConditionAssessment, ...] = Field(max_length=8)


class SelectedCheck(FrozenContract):
    dimension: Dimension
    claim_type: Literal["description", "policy_statement", "verified_operation", "answer", "uncertainty"]
    verdict: Verdict
    reason: str = Field(min_length=1, max_length=600)
    draft_span_ids: tuple[str, ...] = Field(max_length=8)
    policy_evidence: tuple[PolicyAssessment, ...] = Field(max_length=8)
    case_span_ids: tuple[str, ...] = Field(max_length=8)
    category: Category


class SelectedReview(FrozenContract):
    # No score, risk flag, source quotations or server-owned IDs from the model.
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    checks: tuple[SelectedCheck, ...] = Field(min_length=4, max_length=24)


class ResolvedCheck(FrozenContract):
    selection: EvidenceCheck
    draft_spans: tuple[TextSpan, ...]
    policy_spans: tuple[TextSpan, ...]
    case_spans: tuple[TextSpan, ...]


class DimensionVerdict(FrozenContract):
    dimension: Dimension
    verdict: Verdict
    check_ids: tuple[str, ...]


class ReviewSummary(FrozenContract):
    dimensions: tuple[DimensionVerdict, ...]
    quality_score: float | None
    evaluation_coverage: float | None
    overall_status: Literal["no_obvious_issue", "issues_detected", "needs_confirmation",
                            "suspected_critical", "not_assessable"]
    critical_risk_detected: bool
    issue_categories: tuple[Category, ...]
    issue_count: int
    unresolved_check_count: int
    requires_human_review: Literal[True] = True


class ValidatedReview(FrozenContract):
    # Tied to a frozen input, not to any currently edited customer-facing text.
    input_hash: str
    ticket_id: int
    draft_id: UUID
    retrieval_run_id: UUID
    checks: tuple[ResolvedCheck, ...]
    summary: ReviewSummary


def summarize_checks(checks: tuple[EvidenceCheck, ...], *,
                     evidence_scope: Literal["bounded", "insufficient"],
                     risk_profile: RiskProfile) -> ReviewSummary:
    """Pure aggregation of already-validated checks; never scores model prose."""
    dimensions = []
    for dimension in DIMENSIONS:
        group = tuple(c for c in checks if c.dimension == dimension)
        if not group:
            raise EvidenceError("missing_dimension_checks")
        states = {c.verdict for c in group}
        verdict: Verdict = ("fail" if "fail" in states else "uncertain" if "uncertain" in states
                            else "pass" if "pass" in states else "not_applicable")
        dimensions.append(DimensionVerdict(dimension=dimension, verdict=verdict,
                                          check_ids=tuple(c.check_id for c in group)))
    passed = sum(d.verdict == "pass" for d in dimensions)
    failed = sum(d.verdict == "fail" for d in dimensions)
    uncertain = sum(d.verdict == "uncertain" for d in dimensions)
    applicable = sum(d.verdict != "not_applicable" for d in dimensions)
    decidable = passed + failed
    score = round(100 * passed / decidable, 2) if decidable else None
    coverage = round(100 * decidable / applicable, 2) if applicable else None
    issues = tuple(c for c in checks if c.issue_id is not None)
    categories = tuple(sorted({c.category for c in issues}))
    critical = risk_profile.approved and any(c.category in risk_profile.critical_categories for c in issues)
    if critical:
        overall = "suspected_critical"
    elif failed:
        overall = "issues_detected"
    elif not applicable:
        overall = "not_assessable"
    elif uncertain or evidence_scope == "insufficient" or not risk_profile.approved:
        overall = "needs_confirmation"
    elif not decidable:
        overall = "not_assessable"
    else:
        overall = "no_obvious_issue"
    return ReviewSummary(dimensions=tuple(dimensions), quality_score=score,
        evaluation_coverage=coverage, overall_status=overall,
        critical_risk_detected=critical, issue_categories=categories,
        issue_count=len({c.issue_id for c in issues}),
        unresolved_check_count=sum(c.verdict == "uncertain" for c in checks))
