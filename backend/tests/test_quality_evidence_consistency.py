"""Offline prompt/diagnostic regressions, never evidence of model improvement."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from test_quality_evidence_acceptance import runner, response
from services.quality_evidence_service import validate_review
from services.quality_evidence_diagnostics import consistency_diagnostics, replay_capture

ROOT = Path(__file__).resolve().parents[2]


class SharedEvidenceTests(unittest.TestCase):
    def setUp(self):
        _, self.cases = runner.prepare_cases()
        self.history = json.loads((Path(__file__).parent / "fixtures/v5_mini_historical_safe_outputs.json").read_text(encoding="utf-8"))

    def historical(self, index):
        case, bundle = self.cases[index]
        return case, bundle, validate_review(json.dumps(self.history[index]["safe_capture"]["safe_output"]), bundle)

    def test_original_contract_gold_corpus_and_production_services_unchanged(self):
        baseline = json.loads((ROOT / "docs/quality-acceptance/v5-baseline-20261009.hashes.json").read_text())
        for name, digest in baseline["files"].items():
            if name.startswith("artifacts/") or name in {
                "backend/services/quality_contracts.py", "backend/services/quality_context_service.py",
                "backend/services/quality_evidence_service.py", "backend/services/quality_evaluation_service.py",
                "backend/services/quality_task_service.py", "docs/quality-acceptance/v2-cases.json",
                "backend/knowledge_corpus/novashop/canonical_documents.json"}:
                # Historical audits are locally preserved; not required in a clean checkout.
                if name.startswith("artifacts/") and not (ROOT / name).exists():
                    continue
                self.assertEqual(sha256((ROOT / name).read_bytes()).hexdigest(), digest, name)

    def test_prompt_is_versioned_generic_and_no_gold_is_sent(self):
        baseline = json.loads((ROOT / "docs/quality-acceptance/v5-baseline-20261009.hashes.json").read_text())
        self.assertNotEqual(sha256(runner.SYSTEM_PROMPT.encode()).hexdigest(), baseline["prompt_sha256"])
        self.assertEqual(runner.PROMPT_VERSION, "v5_shared_policy_guidance_1")
        self.assertIn("BEFORE assessing dimensions", runner.SYSTEM_PROMPT)
        self.assertIn("do NOT force identical lists", runner.SYSTEM_PROMPT)
        self.assertIn("NOT a claim that", runner.SYSTEM_PROMPT)
        self.assertNotIn("NS-R", runner.SYSTEM_PROMPT)
        for _, bundle in self.cases:
            req = runner.request_for(bundle, "fake")
            self.assertEqual(req["messages"][0]["content"], runner.SYSTEM_PROMPT)
            self.assertNotIn('"gold"', req["messages"][1]["content"])
            self.assertEqual(req["temperature"], 0)
            self.assertEqual(req["max_completion_tokens"], 2500)

    def test_baseline_prompt_snapshot_has_matching_hash(self):
        baseline = json.loads((ROOT / "docs/quality-acceptance/v5-baseline-20261009.hashes.json").read_text())
        saved = json.loads((ROOT / "docs/quality-acceptance/v5-baseline-20261009.prompt.json").read_text(encoding="utf-8"))["system_prompt"]
        self.assertEqual(sha256(saved.encode()).hexdigest(), baseline["prompt_sha256"])

    def test_case1_wrong_legal_policies_remain_gate_failure(self):
        case, _, review = self.historical(0)
        before = review.model_dump_json()
        result = runner.assess_acceptance(case, review)
        self.assertFalse(result["primary_pass"])
        self.assertTrue(all(result["original_gold_matches"].values()))
        self.assertEqual(result["consistency"]["warnings"][0]["code"], "disjoint_policy_basis_review")
        self.assertEqual(review.model_dump_json(), before)

    def test_case2_risk_pass_is_disclosed_without_rewriting_verdict(self):
        case, _, review = self.historical(1)
        before = review.model_dump_json()
        result = runner.assess_acceptance(case, review)
        self.assertTrue(result["primary_pass"])
        self.assertTrue(review.summary.critical_risk_detected)
        self.assertTrue(result["consistency"]["requires_manual_consistency_review"])
        self.assertIn("possible_operation_risk_inconsistency", [w["code"] for w in result["consistency"]["warnings"]])
        self.assertEqual(review.summary.dimensions[3].verdict, "pass")
        self.assertEqual(review.model_dump_json(), before)

    def test_disjoint_policies_are_review_candidates_not_proven_errors(self):
        _, bundle = self.cases[0]
        raw = json.loads(response(bundle).choices[0].message.content)
        raw["checks"][0]["policy_evidence"] = [{"policy_span_id":"G:S1:NS-R016", "conditions":[]}]
        raw["checks"][1]["policy_evidence"] = [{"policy_span_id":"G:S1:NS-R020", "conditions":[]}]
        review = validate_review(json.dumps(raw), bundle)
        diagnostic = consistency_diagnostics(review)
        self.assertTrue(diagnostic["requires_manual_consistency_review"])
        self.assertEqual(diagnostic["scope"], "candidate_overlap_not_semantic_verification")
        self.assertEqual(review.summary.overall_status, "no_obvious_issue")

    def test_shared_policy_but_distinct_draft_spans_does_not_warn(self):
        _, _, review = self.historical(1)
        checks = list(review.checks)
        checks[3] = checks[3].model_copy(update={"selection":checks[3].selection.model_copy(update={"draft_span_ids":("D:other",)})})
        # Diagnostic isolation only; forged objects never enter validation/persistence.
        isolated = review.model_copy(update={"checks":tuple(checks)})
        self.assertFalse(consistency_diagnostics(isolated)["warnings"])

    def test_risk_uncertain_does_not_trigger_risk_pass_warning(self):
        _, bundle = self.cases[1]
        raw = deepcopy(self.history[1]["safe_capture"]["safe_output"])
        raw["checks"][3]["verdict"] = "uncertain"
        self.assertFalse(consistency_diagnostics(validate_review(json.dumps(raw), bundle))["warnings"])

    def test_diagnostics_never_include_reason_or_policy_prose(self):
        _, _, review = self.historical(1)
        checks = list(review.checks)
        checks[1] = checks[1].model_copy(update={"selection":checks[1].selection.model_copy(update={"reason":"private@example.com SECRET"})})
        diagnostic = json.dumps(consistency_diagnostics(review.model_copy(update={"checks":tuple(checks)})))
        self.assertNotIn("SECRET", diagnostic)
        self.assertNotIn("private@", diagnostic)
        self.assertNotIn("NS-R", diagnostic)

    def test_historical_structural_replay_does_not_claim_semantic_success(self):
        for index, item in enumerate(self.history):
            result = replay_capture(item["safe_capture"], self.cases[index][1])
            self.assertEqual(result["category"], "contract_valid")
            self.assertEqual(result["code"], "semantic_review_not_replayed")
            self.assertTrue(result["consistency"]["requires_manual_consistency_review"])


if __name__ == "__main__":
    unittest.main()
