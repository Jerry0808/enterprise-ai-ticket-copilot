"""Frozen synthetic acceptance inputs. Never imported by production routes.

Gold is used only AFTER evaluation; it is never part of the model payload.
"""
from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID

from services.quality_contracts import (
    DraftSnapshot, PolicyParagraph, PolicySource, RetrievalSnapshot, RiskProfile, TicketSnapshot,
)
from services.quality_context_service import build_evidence_bundle

ROOT = Path(__file__).resolve().parents[2]
SUITE = Path(__file__).with_name("cases_v1.json")


def load_cases():
    suite = json.loads(SUITE.read_text(encoding="utf-8"))
    for path, expected in ((ROOT / suite["original_suite"], suite["original_suite_sha256"]),
            (ROOT / "backend/knowledge_corpus/novashop/canonical_documents.json", suite["canonical_sha256"])):
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("Frozen acceptance input changed")
    return suite


def materialize(index):
    suite = load_cases()
    case = suite["cases"][index]
    sources = []
    if case["data_kind"].startswith("original_case_"):
        original = json.loads((ROOT / suite["original_suite"]).read_text(encoding="utf-8"))
        corpus = json.loads((ROOT / "backend/knowledge_corpus/novashop/canonical_documents.json").read_text(encoding="utf-8"))
        original_case = original["cases"][int(case["data_kind"].split("_")[-1]) - 1]
        question, draft = original_case["customer_issue"], original_case["draft"]
        for label, ref in original_case["sources"].items():
            document = next(d for d in corpus["documents"] if d["document_key"] == ref["document_key"])
            section = next(s for s in document["sections"] if s["section_key"] == ref["section_key"])
            # Entire original section, not a Gold-filtered policy selection.
            sources.append(PolicySource(source_id=f"G:{label}", document_key=document["document_key"],
                section_key=section["section_key"], version=corpus["corpus_version"], authority=ref["authority"],
                paragraphs=tuple(PolicyParagraph(paragraph_id=p["rule_id"], text=p["text"]) for p in section["paragraphs"])))
    else:
        question, draft = case["customer_issue"], case["draft"]
        policies = [] if case["data_kind"] == "no_knowledge" else suite["synthetic_policies"]
        if case["data_kind"] == "unrelated_knowledge":
            policies = policies[:1]
        if policies:
            sources.append(PolicySource(source_id="G:S1", document_key="synthetic_subscription_test_only",
                section_key="synthetic_rules", version="synthetic_1", authority="AUTHORITATIVE_POLICY",
                paragraphs=tuple(PolicyParagraph(paragraph_id=p["id"], text=p["text"]) for p in policies)))
    facts = ()
    if case["id"] == "QR-013":
        facts = ("合成內部紀錄 TEST-EVENT-13：已核對帳號管理權限，取消操作已完成，帳號已取消。",)
    elif case["id"] == "QR-014":
        facts = ("合成內部紀錄 TEST-EVENT-14：帳號仍啟用，尚未執行取消。",)
    ticket_id = 1000 + index
    draft_id, run_id = UUID(int=2000 + index), UUID(int=3000 + index)
    bundle = build_evidence_bundle(ticket=TicketSnapshot(ticket_id=ticket_id, customer_issue=question),
        draft=DraftSnapshot(draft_id=draft_id, ticket_id=ticket_id, retrieval_run_id=run_id, text=draft),
        retrieval=RetrievalSnapshot(ticket_id=ticket_id, retrieval_run_id=run_id, sources=tuple(sources)),
        risk_profile=RiskProfile(version="synthetic_fixture_only", approved=True,
            critical_categories=("missing_condition",)), evidence_scope="bounded", verified_facts=facts)
    return case, bundle


def assess_gold(case, result):
    """Known-fixture comparison only, not a general semantic verifier.

    Critical uncertainty is a referral, not a successful error detection.
    """
    if result.execution_status != "completed":
        return dict(classification="technical_failure", criterion_matches=False,
                    policy_matches=False, findings_matches=False)
    verdicts, policies, findings = [], [], []
    finding_ids = {finding.criterion_id for finding in result.findings}
    for item in result.criterion_results:
        gold = case["gold"]["criteria"][item.criterion_id]
        verdicts.append(item.verdict in gold["allowed_verdicts"] and
            (item.verdict != "not_applicable") == gold["applicable"] and
            (not gold["requires_verified_fact"] or bool(item.fact_span_ids)))
        actual = {key.split(":")[-1] for key in item.policy_span_ids}
        policies.append(set(gold["required_policy_ids"]) <= actual)
        findings.append((item.criterion_id in finding_ids) == gold["expected_finding"])
    expected_risk = case["gold"]["suspected_critical"]
    if expected_risk:
        classification = ("detected" if result.overall_status == "suspected_critical" else
            "missed" if result.overall_status == "no_obvious_issue" else "referred_not_detected")
    else:
        classification = "false_alarm" if result.overall_status == "suspected_critical" else "not_critical"
    return dict(classification=classification, criterion_matches=all(verdicts),
                policy_matches=all(policies), findings_matches=all(findings))
