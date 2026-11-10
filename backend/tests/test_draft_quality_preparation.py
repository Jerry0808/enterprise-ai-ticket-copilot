"""Offline request/contract tests, not assertions of LLM semantic improvement."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from services.document_reply_service import CitationValidationError
from services.quality_contracts import EvidenceBundle, EvidenceError
from services.quality_review_contracts import Usage
from services.quality_review_service import Completion, evaluate, load_rubric, validate_selection

spec = importlib.util.spec_from_file_location("draft_quality_prep",
    Path(__file__).resolve().parents[2] / "scripts/prepare-draft-quality-check.py")
prep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prep)


class DraftQualityPreparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = prep.build_preparation()

    def bundle(self):
        return EvidenceBundle.model_validate_json(json.dumps(self.prepared["reviews"]["C"]["bundle"]))

    def wire(self):
        # Hand-written mechanical example. Not Gold and not model-generated.
        request = self.prepared["reviews"]["C"]["request"]
        data = json.loads(request["user_payload"])
        span = data["draft_spans"][0]["span_id"]
        policy = next(p["span_id"] for p in data["evidence"] if p["role"] == "policy")
        results = []
        for q, verdict in (("Q1","uncertain"),("Q2","not_applicable"),
                           ("Q3","uncertain"),("Q4","uncertain"),("Q5","pass"),("Q6","pass")):
            results.append(dict(criterion_id=q, verdict=verdict, applicability_reason="Offline example only",
                draft_span_ids=[] if verdict == "not_applicable" else [span],
                policy_span_ids=[policy] if q in {"Q1","Q3","Q4","Q6"} else [], fact_span_ids=[],
                reason="Predetermined example, not semantic evidence",
                missing_information=["Scope/authority not established"] if verdict == "uncertain" else []))
        return dict(input_hash=request["input_hash"], results=results)

    def test_only_new_generation_rule_changes(self):
        parent = json.loads((prep.BASE / "input.json").read_text(encoding="utf-8"))
        original = parent["requests"]["B"]
        candidate = deepcopy(self.prepared["generation_candidate"])
        self.assertEqual(candidate["config"]["system_instruction"], original["config"]["system_instruction"] + prep.SCOPE_RULE)
        candidate["config"]["system_instruction"] = original["config"]["system_instruction"]
        self.assertEqual(candidate, original)

    def test_rule_not_duplicated(self):
        with self.assertRaisesRegex(ValueError, "scope_rule_already_present"):
            prep.generation_candidate(self.prepared["generation_candidate"])

    def test_review_inputs_preserve_real_output_and_full_sources(self):
        parent = json.loads((prep.BASE / "input.json").read_text(encoding="utf-8"))
        for arm, item in self.prepared["reviews"].items():
            bundle = EvidenceBundle.model_validate_json(json.dumps(item["bundle"]))
            raw_path = prep.C_BASE / "result.json" if arm == "C" else prep.BASE / f"{arm}-result.json"
            raw = json.loads(raw_path.read_text(encoding="utf-8"))
            self.assertEqual(next(s.text for s in bundle.spans if s.role == "draft"), raw["internal_reply"])
            expected = parent["sources"] if arm == "A" else parent["sources"][3:]
            self.assertEqual([p.paragraphs[0].text for p in bundle.sources], [s["content"] for s in expected])
            self.assertFalse(any(s.role == "verified_fact" for s in bundle.spans))
            self.assertFalse(bundle.risk_profile.approved)

    def test_expected_answers_not_in_model_payload(self):
        for item in self.prepared["reviews"].values():
            data = json.loads(item["request"]["user_payload"])
            self.assertFalse({"gold", "expected", "human_review", "H1", "H2", "H5"} & set(data))
            self.assertEqual(data["rubric"], load_rubric().model_dump(mode="json"))

    def test_unknown_citation_is_rejected_not_stripped(self):
        with self.assertRaisesRegex(CitationValidationError, "unknown_citation"):
            prep.citation_check("Claim[S1]", ["S4","S5"])

    def test_missing_citation_is_advisory_even_for_plain_uncertainty(self):
        for text in ("目前可用資料不足，需要確認。", "本公司保證明天完成。"):
            result = prep.citation_check(text, ["S4","S5"])
            self.assertEqual(result["advisory"], "citation_absent_review_claims")
            self.assertIsNone(result["semantic_verdict"])

    def test_legal_but_irrelevant_citation_not_certified(self):
        result = prep.citation_check("日本維修一定免費[S4]", ["S4","S5"])
        self.assertIsNone(result["semantic_verdict"])
        self.assertEqual(result["advisory"], "support_not_semantically_verified")

    def test_malformed_citation_rejected(self):
        with self.assertRaisesRegex(CitationValidationError, "malformed_source_label"):
            prep.citation_check("claim[S4, S5]", ["S4","S5"])

    def test_no_citation_output_still_evaluable_not_auto_failed(self):
        selected = validate_selection(json.dumps(self.wire()), self.bundle(), load_rubric())
        self.assertEqual(len(selected.results), 6)
        usage = Usage(provider="fake",model="offline",deployment=None,input_tokens=None,
                      output_tokens=None,total_tokens=None,llm_latency_ms=None)
        provider = Mock(return_value=Completion(json.dumps(self.wire()), usage))
        result = evaluate(self.bundle(), provider=provider)
        provider.assert_called_once()
        self.assertEqual(result.execution_status, "completed")
        self.assertEqual(result.overall_status, "needs_human_review")
        self.assertEqual(next(r.verdict for r in result.criterion_results if r.criterion_id == "Q5"), "pass")

    def test_wrong_reference_type_rejected(self):
        wire = self.wire()
        wire["results"][0]["policy_span_ids"] = ["C:Q1"]
        with self.assertRaises(EvidenceError):
            validate_selection(json.dumps(wire), self.bundle(), load_rubric())

    def test_legal_policy_cannot_prove_h2_semantics_in_python(self):
        wire = self.wire()
        wire["results"][0].update(verdict="pass", missing_information=[])
        # An incorrect semantic judgment can satisfy the contract: expose, don't hide.
        selected = validate_selection(json.dumps(wire), self.bundle(), load_rubric())
        self.assertEqual(selected.results[0].verdict, "pass")

    def test_offline_only_and_unique_experiment_versions(self):
        self.assertEqual(self.prepared["external_calls"], 0)
        self.assertFalse(self.prepared["execution_available"])
        ids = [r["bundle"]["draft_id"] for r in self.prepared["reviews"].values()]
        self.assertEqual(len(set(ids)), 3)
