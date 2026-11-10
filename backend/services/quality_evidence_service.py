"""Offline-only vertical slice, using an explicitly injected Fake provider.

Not imported by production routes/workers; no SDK/default provider, database,
retry or fallback. This validates claims about evidence, not the claims' truth.
"""
from collections.abc import Callable
import json

from pydantic import ValidationError

from services.document_ai_safety_service import prepare_document_for_external_ai
from services.quality_context_service import MAX_PAYLOAD_CHARS, validate_bundle
from services.quality_contracts import (
    DIMENSIONS, EvidenceBundle, EvidenceCheck, EvidenceError, PrerequisiteCheck, ResolvedCheck, SelectedReview,
    ValidatedReview, summarize_checks,
)


def review_response_schema(bundle: EvidenceBundle) -> dict:
    validate_bundle(bundle)
    schema = SelectedReview.model_json_schema()
    schema["properties"]["input_hash"] = {"type": "string", "enum": [bundle.input_hash]}
    check = schema["$defs"]["SelectedCheck"]["properties"]
    for field, roles in (("draft_span_ids", {"draft"}),
                         ("case_span_ids", {"customer_report", "verified_fact"})):
        ids = [s.span_id for s in bundle.spans if s.role in roles]
        check[field]["items"] = {"type": "string", "enum": ids or [""]}
        if not ids:
            check[field]["maxItems"] = 0
    policy = schema["$defs"]["PolicyAssessment"]["properties"]
    prerequisite = schema["$defs"]["ConditionAssessment"]["properties"]
    policy_ids = [s.span_id for s in bundle.spans if s.role == "policy"]
    policy["policy_span_id"] = {"type": "string", "enum": policy_ids or [""]}
    if not policy_ids:
        check["policy_evidence"]["maxItems"] = 0
    fact_ids = [s.span_id for s in bundle.spans if s.role == "verified_fact"]
    prerequisite["fact_span_ids"]["items"] = {"type": "string", "enum": fact_ids or [""]}
    if not fact_ids:
        prerequisite["fact_span_ids"]["maxItems"] = 0
    return schema


def validate_review(raw: str, bundle: EvidenceBundle) -> ValidatedReview:
    validate_bundle(bundle)
    if not isinstance(raw, str) or len(raw) > MAX_PAYLOAD_CHARS:
        raise EvidenceError("invalid_review_output")
    try:
        selected = SelectedReview.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise EvidenceError("invalid_review_output") from None
    if selected.input_hash != bundle.input_hash:
        raise EvidenceError("review_input_hash_mismatch")
    spans = {s.span_id: s for s in bundle.spans}
    resolved, sanitized = [], []
    current_index = None

    def reject(code):
        raise EvidenceError(code, check_index=current_index)

    def select(ids, roles):
        if len(ids) != len(set(ids)):
            reject("duplicate_selected_span")
        if any(key not in spans or spans[key].role not in roles for key in ids):
            reject("invalid_selected_evidence_role")
        return tuple(spans[key] for key in ids)

    for index, item in enumerate(selected.checks):
        current_index = index
        # Derive only structural relationships explicitly supplied by the model.
        # Unknown IDs are still rejected by select(); no evidence is invented.
        policy_ids = tuple(p.policy_span_id for p in item.policy_evidence)
        select(policy_ids, {"policy"})
        prerequisites = tuple(PrerequisiteCheck(policy_span_id=p.policy_span_id,
            requirement=c.requirement, state=c.state, fact_span_ids=c.fact_span_ids)
            for p in item.policy_evidence for c in p.conditions)
        if len(prerequisites) > 8:
            reject("too_many_prerequisites")
        for prerequisite in prerequisites:
            select(prerequisite.fact_span_ids, {"verified_fact"})
        select(item.case_span_ids, {"customer_report", "verified_fact"})
        case_ids = tuple(dict.fromkeys((*item.case_span_ids,
            *(key for p in prerequisites for key in p.fact_span_ids))))
        if len(case_ids) > 8:
            reject("too_many_case_references")
        check = EvidenceCheck(check_id=f"C{index + 1:03d}",
            **item.model_dump(exclude={"policy_evidence", "case_span_ids"}),
            policy_span_ids=policy_ids, case_span_ids=case_ids, prerequisites=prerequisites,
            issue_id=f"I{index + 1:03d}" if item.category != "none" else None)
        draft_spans = select(check.draft_span_ids, {"draft"})
        policy_spans = select(check.policy_span_ids, {"policy"})
        case_spans = select(check.case_span_ids, {"customer_report", "verified_fact"})
        if check.verdict != "not_applicable" and not draft_spans:
            reject("draft_claim_missing")
        if check.verdict == "fail":
            if not check.issue_id or check.category in {"none", "insufficient_evidence"}:
                reject("failure_issue_missing")
        elif check.verdict in {"pass", "not_applicable"}:
            if check.issue_id is not None or check.category != "none":
                reject("non_issue_has_issue")
        if check.category in {"policy_violation", "missing_condition"} and not policy_spans:
            reject("policy_issue_evidence_missing")
        if check.category == "missing_condition" and not check.prerequisites:
            reject("missing_condition_without_prerequisite")
        if check.dimension in {"factual_support", "rule_compliance"} and check.verdict == "pass":
            if not policy_spans and not any(s.role == "verified_fact" for s in case_spans):
                reject("pass_support_missing")
        if not bundle.sources and check.dimension in {"factual_support", "rule_compliance"}:
            if check.verdict != "uncertain":
                reject("knowledge_absent_requires_uncertain")
        if check.claim_type == "verified_operation" and check.verdict == "pass":
            if not any(s.role == "verified_fact" for s in case_spans):
                reject("operation_cannot_self_verify")
        for prerequisite in check.prerequisites:
            select((prerequisite.policy_span_id,), {"policy"})
            facts = select(prerequisite.fact_span_ids, {"verified_fact"})
            if prerequisite.state == "established" and not facts:
                reject("prerequisite_support_missing")
            if prerequisite.state != "established" and check.verdict == "pass":
                reject("unresolved_prerequisite_cannot_pass")
        # Human-readable model reasons also cross the existing privacy boundary.
        reason = prepare_document_for_external_ai(check.reason).outbound_text
        prerequisites = tuple(p.model_copy(update={"requirement":
            prepare_document_for_external_ai(p.requirement).outbound_text}) for p in check.prerequisites)
        check = check.model_copy(update={"reason": reason, "prerequisites": prerequisites})
        try:
            # Redaction placeholders may expand text past the output limits.
            check = type(check).model_validate_json(check.model_dump_json())
        except ValidationError:
            raise EvidenceError("invalid_sanitized_review") from None
        sanitized.append(check)
        resolved.append(ResolvedCheck(selection=check, draft_spans=draft_spans,
            policy_spans=policy_spans, case_spans=case_spans))
    if {c.dimension for c in sanitized} != set(DIMENSIONS):
        raise EvidenceError("missing_dimension_checks")
    summary = summarize_checks(tuple(sanitized), evidence_scope=bundle.evidence_scope,
                               risk_profile=bundle.risk_profile)
    return ValidatedReview(input_hash=bundle.input_hash, ticket_id=bundle.ticket_id,
        draft_id=bundle.draft_id, retrieval_run_id=bundle.retrieval_run_id,
        checks=tuple(resolved), summary=summary)


def review_with_fake_provider(bundle: EvidenceBundle, *,
                             provider: Callable[[str, dict], str]) -> ValidatedReview:
    """Single injected call; no real model integration is supplied or enabled."""
    schema = review_response_schema(bundle)
    # Source text occurs once: the model selects policy spans and sees metadata.
    payload = bundle.model_dump(mode="json", exclude={"sources"})
    payload["source_metadata"] = [s.model_dump(mode="json", exclude={"paragraphs"}) for s in bundle.sources]
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # The actual request includes the dynamic schema too, not just context.
    if len(serialized) + len(json.dumps(schema, ensure_ascii=False)) > MAX_PAYLOAD_CHARS:
        raise EvidenceError("evaluation_request_too_large")
    try:
        raw = provider(serialized, schema)
    except Exception:
        raise EvidenceError("review_provider_failed") from None
    return validate_review(raw, bundle)
