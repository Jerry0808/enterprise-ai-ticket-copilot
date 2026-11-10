"""Build a bounded, immutable outbound snapshot from trusted caller snapshots.

This offline prototype does NOT load a database, prove historical knowledge
versions, select policies, or authenticate a caller. A future server-side loader
must verify snapshot provenance and approve the policy/risk profile first.
"""
import hashlib
import json
from typing import Literal

from pydantic import ValidationError

from services.document_ai_safety_service import DOCUMENT_SAFETY_POLICY, prepare_document_for_external_ai
from services.quality_contracts import (
    DraftSnapshot, EvidenceBundle, EvidenceError, RetrievalSnapshot,
    RiskProfile, TextSpan, TicketSnapshot,
)


MAX_PAYLOAD_CHARS = 60000


def bundle_hash(bundle: EvidenceBundle) -> str:
    data = bundle.model_dump(mode="json", exclude={"input_hash"})
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _clean(text: str) -> str:
    return prepare_document_for_external_ai(text).outbound_text


def build_evidence_bundle(*, ticket: TicketSnapshot, draft: DraftSnapshot,
                          retrieval: RetrievalSnapshot, risk_profile: RiskProfile,
                          evidence_scope: Literal["bounded", "insufficient"] = "insufficient",
                          verified_facts: tuple[str, ...] = ()) -> EvidenceBundle:
    """No raw text fallback, no truncation, and no promotion of customer claims.

    verified_facts must originate from trusted internal records, never the UI or
    generated prose. Empty is the truthful default for this project's workflow.
    """
    try:
        return _build_bundle(ticket, draft, retrieval, risk_profile, evidence_scope, verified_facts)
    except ValidationError:
        raise EvidenceError("invalid_evaluation_bundle") from None


def _build_bundle(ticket: TicketSnapshot, draft: DraftSnapshot, retrieval: RetrievalSnapshot,
                  risk_profile: RiskProfile, evidence_scope: Literal["bounded", "insufficient"],
                  verified_facts: tuple[str, ...]) -> EvidenceBundle:
    if draft.ticket_id != ticket.ticket_id or retrieval.ticket_id != ticket.ticket_id \
            or draft.retrieval_run_id != retrieval.retrieval_run_id:
        raise EvidenceError("evaluation_ownership_mismatch")
    spans = [TextSpan(span_id="C:Q1", role="customer_report", text=_clean(ticket.customer_issue), source_id=None),
             TextSpan(span_id="D:Q1", role="draft", text=_clean(draft.text), source_id=None)]
    sources = []
    for source in retrieval.sources:
        paragraphs = tuple(p.model_copy(update={"text": _clean(p.text)}) for p in source.paragraphs)
        sources.append(source.model_copy(update={"paragraphs": paragraphs}))
        spans.extend(TextSpan(span_id=f"{source.source_id}:{p.paragraph_id}", role="policy",
                              text=p.text, source_id=source.source_id) for p in paragraphs)
    spans.extend(TextSpan(span_id=f"F:Q{index}", role="verified_fact", text=_clean(text), source_id=None)
                 for index, text in enumerate(verified_facts, 1))
    if not sources:
        evidence_scope = "insufficient"
    try:
        bundle = EvidenceBundle(ticket_id=ticket.ticket_id, draft_id=draft.draft_id,
            retrieval_run_id=retrieval.retrieval_run_id, evidence_scope=evidence_scope,
            safety_policy=DOCUMENT_SAFETY_POLICY, sources=tuple(sources), spans=tuple(spans),
            risk_profile=risk_profile, input_hash="0" * 64)
    except ValidationError:
        raise EvidenceError("invalid_evaluation_bundle") from None
    bundle = bundle.model_copy(update={"input_hash": bundle_hash(bundle)})
    validate_bundle(bundle)
    return bundle


def validate_bundle(bundle: EvidenceBundle) -> None:
    """Recheck immutable snapshots, including objects made with model_copy."""
    try:
        EvidenceBundle.model_validate_json(bundle.model_dump_json())
    except ValidationError:
        raise EvidenceError("invalid_evaluation_bundle") from None
    if bundle_hash(bundle) != bundle.input_hash:
        raise EvidenceError("evaluation_bundle_hash_mismatch")
    span_ids = [span.span_id for span in bundle.spans]
    source_ids = [source.source_id for source in bundle.sources]
    if len(span_ids) != len(set(span_ids)) or len(source_ids) != len(set(source_ids)):
        raise EvidenceError("duplicate_evidence_id")
    if not bundle.sources and bundle.evidence_scope != "insufficient":
        raise EvidenceError("knowledge_absent_scope_invalid")
    expected_policies = {
        f"{source.source_id}:{p.paragraph_id}": (p.text, source.source_id)
        for source in bundle.sources for p in source.paragraphs
    }
    actual_policies = {s.span_id: (s.text, s.source_id) for s in bundle.spans if s.role == "policy"}
    if expected_policies != actual_policies:
        raise EvidenceError("policy_snapshot_mismatch")
    required = {"C:Q1": "customer_report", "D:Q1": "draft"}
    for key, role in required.items():
        if sum(s.span_id == key and s.role == role and s.source_id is None for s in bundle.spans) != 1:
            raise EvidenceError("invalid_evidence_role")
    for span in bundle.spans:
        if span.role != "policy" and (span.source_id is not None or
                (span.role == "verified_fact" and not span.span_id.startswith("F:Q")) or
                (span.role != "verified_fact" and span.span_id not in required)):
            raise EvidenceError("invalid_evidence_role")
    if "none" in bundle.risk_profile.critical_categories:
        raise EvidenceError("invalid_risk_profile")
    if len(bundle.model_dump_json()) > MAX_PAYLOAD_CHARS:
        raise EvidenceError("evaluation_input_too_large")
