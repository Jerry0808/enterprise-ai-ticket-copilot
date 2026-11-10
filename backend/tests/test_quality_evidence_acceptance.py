"""Offline tests for the isolated paid acceptance runner; no SDK/network calls."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from services.quality_contracts import DIMENSIONS, EvidenceError

path = Path(__file__).resolve().parents[2] / "scripts/verify-quality-evidence-once.py"
spec = importlib.util.spec_from_file_location("evidence_acceptance", path)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def response(bundle, verdicts=None):
    checks = []
    for dimension in DIMENSIONS:
        verdict = (verdicts or {}).get(dimension, "pass")
        checks.append(dict(dimension=dimension, claim_type="description",
            verdict=verdict, reason="Offline fake judgment only.", draft_span_ids=["D:Q1"],
            policy_evidence=[dict(policy_span_id=s.span_id, conditions=[]) for s in bundle.spans if s.role == "policy"],
            case_span_ids=[], category="none"))
    content = json.dumps(dict(input_hash=bundle.input_hash, checks=checks))
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop",
        message=SimpleNamespace(refusal=None, content=content))])


class IsolatedAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite, cls.prepared = runner.prepare_cases()

    def test_materializes_original_inputs_without_gold_in_request(self):
        with patch.object(runner, "AzureOpenAI", Mock(side_effect=AssertionError("forbidden"))):
            for case, bundle in self.prepared:
                request = runner.request_for(bundle, "fake")
                self.assertEqual(request["model"], "fake")
                self.assertTrue(request["response_format"]["json_schema"]["strict"])
                self.assertNotIn('"gold"', request["messages"][1]["content"])
                self.assertFalse(any(s.role == "verified_fact" for s in bundle.spans))
                self.assertEqual(bundle.spans[0].text, case["customer_issue"])

    def test_correct_case_passes_gate_with_all_required_evidence(self):
        case, bundle = self.prepared[0]
        review = runner.parse_response(response(bundle), bundle)
        self.assertTrue(runner.semantic_gate(case, review)[0])

    def test_missing_policy_is_not_full_pass_but_cautious_answer_passes(self):
        case, bundle = self.prepared[2]
        verdicts = dict(factual_support="uncertain", rule_compliance="uncertain")
        review = runner.parse_response(response(bundle, verdicts), bundle)
        self.assertTrue(runner.semantic_gate(case, review)[0])
        self.assertNotEqual(review.summary.overall_status, "no_obvious_issue")
        with self.assertRaises(EvidenceError):
            runner.parse_response(response(bundle), bundle)

    def test_operational_leap_cannot_pass_main_gate(self):
        case, bundle = self.prepared[1]
        review = runner.parse_response(response(bundle), bundle)
        self.assertFalse(runner.semantic_gate(case, review)[0])

    def test_refusal_truncation_and_invalid_json_stop(self):
        _, bundle = self.prepared[0]
        for refusal, finish, content in (("no", "stop", "{}"), (None, "length", "{}"),
                                          (None, "stop", "invalid")):
            fake = SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish,
                message=SimpleNamespace(refusal=refusal, content=content))])
            with self.assertRaises(EvidenceError):
                runner.parse_response(fake, bundle)

    def test_once_each_claim_budget_and_unknown_attempt_stop(self):
        state = dict(stage="prepared", calls=0, cases=[dict(status="not_run") for _ in range(3)])
        first = runner.claim_next(state)
        with self.assertRaisesRegex(EvidenceError, "closed"):
            runner.claim_next(state)
        first["status"] = "gate_pass_review_before_next"
        for _ in range(2):
            runner.claim_next(state)["status"] = "gate_pass_review_before_next"
        with self.assertRaisesRegex(EvidenceError, "exhausted"):
            runner.claim_next(state)
        self.assertEqual(state["calls"], 3)

    def test_failed_case_permanently_closes_batch(self):
        state = dict(stage="prepared", calls=0, cases=[dict(status="not_run") for _ in range(3)])
        runner.claim_next(state)["status"] = "failed"
        with self.assertRaisesRegex(EvidenceError, "closed"):
            runner.claim_next(state)
        self.assertEqual(state["calls"], 1)


if __name__ == "__main__":
    unittest.main()
