"""Text-free, bounded diagnostics and structural replay for the v5 prototype.

Never stores prompts, case text, reasons, credentials or arbitrary model strings.
Replay checks structure/references only; it cannot replay semantic reasoning.
"""
import hashlib
import json
import re

from services.draft_generation_provider import DraftGenerationError
from services.quality_contracts import EvidenceError, SelectedReview
from services.quality_evidence_service import validate_review

SCHEMA_CODES = {"invalid_review_output", "invalid_sanitized_review"}
EVIDENCE_CODES = {"invalid_selected_evidence_role", "review_input_hash_mismatch",
    "pass_support_missing", "knowledge_absent_requires_uncertain", "operation_cannot_self_verify",
    "prerequisite_support_missing", "policy_issue_evidence_missing",
    "evaluation_ownership_mismatch", "evaluation_bundle_hash_mismatch", "policy_snapshot_mismatch"}
CONTRACT_CODES = {"duplicate_selected_span", "duplicate_check_id", "draft_claim_missing",
    "failure_issue_missing", "non_issue_has_issue", "issue_category_missing", "duplicate_primary_issue",
    "missing_condition_without_prerequisite", "prerequisite_rule_not_selected",
    "prerequisite_fact_not_selected", "unresolved_prerequisite_cannot_pass", "missing_dimension_checks",
    "too_many_prerequisites", "too_many_case_references"}
TECHNICAL_CODES = {"refusal", "truncated_or_incomplete_output", "invalid_provider_response",
    "timeout", "authentication_failed", "rate_limited", "connection_failed", "provider_unavailable",
    "provider_error", "invalid_usage", "missing_azure_configuration", "invalid_azure_configuration"}


def failure_diagnostic(error):
    code = (error.code if isinstance(error, EvidenceError) else error.reason
            if isinstance(error, DraftGenerationError) else "execution_failed")
    category = ("schema_error" if code in SCHEMA_CODES else "evidence_error" if code in EVIDENCE_CODES
                else "cross_field_contract_error" if code in CONTRACT_CODES else "technical_error")
    # An arbitrary exception message is NEVER included, even in replay artifacts.
    return dict(category=category, code=code if code in SCHEMA_CODES | EVIDENCE_CODES | CONTRACT_CODES | TECHNICAL_CODES
                else "execution_failed", check_index=getattr(error, "check_index", None))


def consistency_diagnostics(review):
    """Candidate overlaps only, NOT semantic proof or verdict correction.

    A span may contain an entire multi-claim draft. Even shared policy/span IDs
    cannot establish that two checks judge the same claim. Never reject, rescore,
    or invent evidence here; return only local check IDs for human inspection.
    """
    warnings = []
    checks = [resolved.selection for resolved in review.checks]
    for left in checks:
        for right in checks:
            if not set(left.draft_span_ids) & set(right.draft_span_ids):
                continue
            shared_policy = set(left.policy_span_ids) & set(right.policy_span_ids)
            unresolved_operation = (
                left.verdict == "fail"
                and left.category in {"missing_condition", "unsupported_commitment", "policy_violation", "unsupported_claim"}
                and (left.claim_type == "verified_operation" or left.category == "unsupported_commitment")
                and any(p.state != "established" for p in left.prerequisites)
            )
            if (unresolved_operation and right.dimension == "risk_uncertainty"
                    and right.verdict == "pass" and shared_policy):
                warnings.append(dict(code="possible_operation_risk_inconsistency",
                    check_ids=[left.check_id, right.check_id]))
            if (left.dimension == "factual_support" and right.dimension == "rule_compliance"
                    and left.verdict == right.verdict == "pass"
                    and left.policy_span_ids and right.policy_span_ids and not shared_policy):
                warnings.append(dict(code="disjoint_policy_basis_review",
                    check_ids=[left.check_id, right.check_id]))
    return dict(version="v5_consistency_diagnostics_1", warnings=warnings,
        requires_manual_consistency_review=bool(warnings),
        scope="candidate_overlap_not_semantic_verification")


def safe_capture(raw, bundle):
    """Preserve only allowlisted wire structure, enum values and known local IDs."""
    if not isinstance(raw, str):
        return dict(replayable=False, reason="non_text_output")
    result = dict(raw_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                  raw_length=len(raw), replay_scope="structure_and_references_only")
    if len(raw) > 60000:
        return dict(**result, replayable=False, reason="oversized_output")
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        return dict(**result, replayable=False, reason="invalid_json")
    schema = SelectedReview.model_json_schema()
    allowed_keys = set()
    allowed_values = {bundle.input_hash, *(s.span_id for s in bundle.spans)}

    def collect(node):
        if isinstance(node, dict):
            allowed_keys.update(node.get("properties", {}))
            allowed_values.update(v for v in node.get("enum", []) if isinstance(v, str))
            for child in node.values():
                collect(child)
        elif isinstance(node, list):
            for child in node:
                collect(child)
    collect(schema)

    def scrub(node, key="", depth=0):
        if depth > 12:
            raise ValueError("depth")
        if isinstance(node, dict):
            return {k if k in allowed_keys else f"unknown_field_{i}": scrub(v, k, depth + 1)
                    for i, (k, v) in enumerate(node.items())}
        if isinstance(node, list):
            return [scrub(v, key, depth + 1) for v in node]
        if isinstance(node, str):
            if key in {"reason", "requirement"}:
                return "x" * len(node)  # Preserve length validation, never prose.
            if key == "input_hash" and node not in allowed_values:
                return hashlib.sha256(node.encode("utf-8")).hexdigest() if re.fullmatch(r"[0-9a-f]{64}", node) else "invalid_hash"
            return node if node in allowed_values else "invalid_" + hashlib.sha256(node.encode("utf-8")).hexdigest()
        if node is None or type(node) is bool:
            return node
        return 0 if type(node) is int else 0.0
    try:
        sanitized = scrub(value)
    except (ValueError, RecursionError):
        return dict(**result, replayable=False, reason="excessive_nesting")
    return dict(**result, replayable=True, safe_output=sanitized)


def replay_capture(capture, bundle):
    if not capture.get("replayable"):
        return dict(category="schema_error", code=capture.get("reason", "not_replayable"),
                    replay_scope="diagnostic_only")
    try:
        review = validate_review(json.dumps(capture["safe_output"]), bundle)
    except EvidenceError as error:
        return failure_diagnostic(error)
    return dict(category="contract_valid", code="semantic_review_not_replayed",
        consistency=consistency_diagnostics(review))
