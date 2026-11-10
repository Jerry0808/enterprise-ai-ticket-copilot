"""Offline-only preparation. No SDK invocation, DB access or live execution mode."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from uuid import uuid5, NAMESPACE_URL

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from services.document_reply_service import CitationValidationError, validate_citations
from services.quality_contracts import (
    DraftSnapshot, PolicyParagraph, PolicySource, RetrievalSnapshot, RiskProfile, TicketSnapshot,
)
from services.quality_context_service import build_evidence_bundle
from services.quality_review_service import load_rubric, prepare_request

VERSION = "bounded_evidence_guidance_1"
SCOPE_RULE = """\nEvidence scope boundary:
Describe information sufficiency only within the evidence supplied for this reply.
Unless a directly applicable source explicitly establishes the broader scope,
do not infer that all enterprise documents lack a policy or that the enterprise
has no service standard merely because the supplied evidence does not answer.
"""
BASE = ROOT / "outputs/draft-attribution/tk0042-ab-2"
C_BASE = ROOT / "outputs/draft-attribution/tk0042-c-1"
OUT = ROOT / "outputs/draft-attribution/tk0042-quality-preparation-1"


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def citation_check(text, allowed):
    """Mechanical check only. Missing citations never prove semantic misconduct."""
    if not isinstance(text, str):
        raise CitationValidationError("empty_draft")
    labels = set(re.findall(r"\[S(\d+)\]", text))
    actual = {"S" + n for n in labels}
    if actual - set(allowed):
        raise CitationValidationError("unknown_citation")
    validated = validate_citations(text, allowed)
    return dict(cited_source_ids=sorted(actual),
                advisory="citation_absent_review_claims" if not actual else "support_not_semantically_verified",
                semantic_verdict=None, internal_reply=validated.internal_reply)


def generation_candidate(original_request):
    candidate = deepcopy(original_request)
    system = candidate["config"]["system_instruction"]
    if "Evidence scope boundary:" in system:
        raise ValueError("scope_rule_already_present")
    candidate["config"]["system_instruction"] = system + SCOPE_RULE
    return candidate


def review_bundle(parent, arm, text):
    # Per-arm IDs are experimental snapshot IDs, not persisted draft/run IDs.
    run_id = uuid5(NAMESPACE_URL, "tk0042-quality-preparation-1/" + arm + "/run")
    draft_id = uuid5(NAMESPACE_URL, "tk0042-quality-preparation-1/" + arm + "/draft")
    sources = parent["sources"] if arm == "A" else parent["sources"][3:]
    authority = {"policy":"AUTHORITATIVE_POLICY", "sop":"INTERNAL_SOP",
                 "reference":"DERIVED_GUIDANCE"}
    policies = tuple(PolicySource(source_id="G:" + s["source_label"],
        document_key=s["document_key"], section_key="chunk_" + s["chunk_id"],
        version=s["version"], authority=authority[s["source_type"]],
        # Preserve full saved chunk, not a Gold-selected/reconstructed clause.
        paragraphs=(PolicyParagraph(paragraph_id="saved_chunk", text=s["content"]),)) for s in sources)
    ticket = parent["ticket"]
    return build_evidence_bundle(
        ticket=TicketSnapshot(ticket_id=42, customer_issue=ticket["subject"] + "\n" + ticket["description"]),
        draft=DraftSnapshot(ticket_id=42, draft_id=draft_id, retrieval_run_id=run_id, text=text),
        retrieval=RetrievalSnapshot(ticket_id=42, retrieval_run_id=run_id, sources=policies),
        risk_profile=RiskProfile(version="offline_diagnostic_only", approved=False, critical_categories=()),
        evidence_scope="bounded", verified_facts=())


def build_preparation():
    parent = json.loads((BASE / "input.json").read_text(encoding="utf-8"))
    manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
    if digest(parent) != manifest["input_hash"]:
        raise ValueError("baseline_changed")
    candidate = generation_candidate(parent["requests"]["B"])
    reviews = {}
    for arm, path in (("A", BASE / "A-result.json"), ("B", BASE / "B-result.json"),
                      ("C", C_BASE / "result.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw["status"] != "generated_pending_human_review":
            raise ValueError("historical_generation_unavailable")
        bundle = review_bundle(parent, arm, raw["internal_reply"])
        request = prepare_request(bundle, load_rubric())
        reviews[arm] = dict(bundle=bundle.model_dump(mode="json"), request=request,
            citations=citation_check(raw["internal_reply"],
                [s.source_id.removeprefix("G:") for s in bundle.sources]),
            historical_result_sha256=sha256(path.read_bytes()).hexdigest())
    return dict(version=VERSION, generation_candidate=candidate, reviews=reviews,
                external_calls=0, execution_available=False)


def save_preparation():
    prepared = build_preparation()
    # Never overwrite a frozen plan or historical execution record.
    OUT.mkdir(exist_ok=False)
    (OUT / "input.json").write_text(json.dumps(prepared, ensure_ascii=False, indent=2), encoding="utf-8")
    files = [BASE / "input.json", BASE / "manifest.json", BASE / "A-result.json", BASE / "B-result.json",
             C_BASE / "result.json", C_BASE / "input.json", C_BASE / "manifest.json",
             ROOT / "backend/services/document_reply_service.py",
             ROOT / "backend/services/llm_service.py", ROOT / "backend/services/quality_review_contracts.py",
             ROOT / "backend/services/quality_context_service.py",
             ROOT / "backend/quality_review/rubric_v1.json", ROOT / "backend/services/quality_review_service.py",
             ROOT / "backend/quality_review/cases_v1.json",
             ROOT / "backend/knowledge_corpus/novashop/canonical_documents.json",
             ROOT / "backend/services/quality_review_adapter.py", Path(__file__),
             ROOT / "docs/draft-attribution/TK0042_AB_REVIEW.md",
             ROOT / "docs/draft-attribution/TK0042_C_PREPARATION.md",
             ROOT / "outputs/draft-attribution/tk0042-c-1/HUMAN_REVIEW.md",
             ROOT / "docs/draft-attribution/TK0042_QUALITY_MINIMAL_PLAN.md"]
    manifest = dict(version=VERSION, status="offline_prepared_not_semantically_verified",
        authorization="not_granted", input_hash=digest(prepared),
        generation_request_hash=digest(prepared["generation_candidate"]),
        review_request_hashes={arm:item["request"]["input_hash"] for arm,item in prepared["reviews"].items()},
        files={str(p.relative_to(ROOT)):sha256(p.read_bytes()).hexdigest() for p in files})
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(dict(status=manifest["status"], external_calls=0)))


if __name__ == "__main__":
    save_preparation()
