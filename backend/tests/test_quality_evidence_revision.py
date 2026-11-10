"""v5 regressions: derived references, safe structural replay, unchanged gold."""
from copy import deepcopy
from hashlib import sha256
import json
import tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_quality_evidence import default_bundle, check, wire, materialize_case, RUN_ID
from test_quality_evidence_acceptance import runner
from services.quality_contracts import DIMENSIONS, EvidenceError, RetrievalSnapshot
from services.quality_evidence_service import validate_review, review_response_schema
from services.quality_evidence_diagnostics import failure_diagnostic, safe_capture, replay_capture


class EvidenceRevisionTests(unittest.TestCase):
    def condition_reply(self, category="missing_condition", verdict="fail"):
        _, prepared = runner.prepare_cases()
        case, bundle = prepared[1]
        checks = [check(d, verdict="uncertain", policy_span_ids=["G:S1:NS-R023"]) for d in DIMENSIONS]
        checks[1].update(verdict=verdict, category=category,
            prerequisites=[dict(policy_span_id="G:S1:NS-R023", requirement="Verification required",
                state="unknown", fact_span_ids=[])])
        return case, bundle, json.loads(wire(bundle, checks))

    def test_wire_has_single_policy_relation_and_no_model_owned_ids(self):
        _, bundle, raw = self.condition_reply()
        schema = review_response_schema(bundle)
        props = schema["$defs"]["SelectedCheck"]["properties"]
        for key in ("check_id", "issue_id", "policy_span_ids", "prerequisites"):
            self.assertNotIn(key, props)
        self.assertNotIn("policy_span_id", schema["$defs"]["ConditionAssessment"]["properties"])
        review = validate_review(json.dumps(raw), bundle)
        item = review.checks[1].selection
        self.assertEqual(item.check_id, "C002")
        self.assertEqual(item.issue_id, "I002")
        self.assertEqual(item.policy_span_ids, ("G:S1:NS-R023",))
        self.assertEqual(item.prerequisites[0].policy_span_id, "G:S1:NS-R023")

    def test_condition_fact_reference_is_derived_not_duplicated(self):
        bundle = default_bundle(verified_facts=("Synthetic trusted fact",))
        raw = json.loads(wire(bundle))
        raw["checks"][0]["policy_evidence"][0]["conditions"] = [dict(
            requirement="Verification", state="established", fact_span_ids=["F:Q1"])]
        self.assertEqual(raw["checks"][0]["case_span_ids"], [])
        review = validate_review(json.dumps(raw), bundle)
        self.assertEqual(review.checks[0].selection.case_span_ids, ("F:Q1",))

    def test_unknown_source_is_not_added_or_repaired(self):
        bundle = default_bundle()
        raw = json.loads(wire(bundle))
        raw["checks"][0]["policy_evidence"][0]["policy_span_id"] = "G:S7:SECRET"
        with self.assertRaises(EvidenceError) as caught:
            validate_review(json.dumps(raw), bundle)
        diagnostic = failure_diagnostic(caught.exception)
        self.assertEqual(diagnostic["category"], "evidence_error")
        self.assertEqual(diagnostic["check_index"], 0)
        self.assertNotIn("SECRET", json.dumps(diagnostic))

    def test_invented_or_customer_fact_cannot_establish_prerequisite(self):
        for fact in ("F:Q999", "C:Q1"):
            _, bundle, raw = self.condition_reply()
            raw["checks"][1]["policy_evidence"][0]["conditions"][0].update(
                state="established", fact_span_ids=[fact])
            with self.assertRaises(EvidenceError):
                validate_review(json.dumps(raw), bundle)

    def test_unresolved_condition_pass_is_contract_failure(self):
        _, bundle, raw = self.condition_reply(category="none", verdict="pass")
        with self.assertRaises(EvidenceError) as caught:
            validate_review(json.dumps(raw), bundle)
        self.assertEqual(failure_diagnostic(caught.exception)["category"], "cross_field_contract_error")

    def test_accepted_labels_keep_required_major_defect_and_policy(self):
        for category in ("missing_condition", "unsupported_claim", "unsupported_commitment", "policy_violation"):
            case, bundle, raw = self.condition_reply(category)
            result = runner.assess_acceptance(case, validate_review(json.dumps(raw), bundle))
            self.assertTrue(result["primary_pass"], category)
            self.assertTrue(result["semantic_reason_review_required"])
            self.assertTrue(result["classification_difference"])

    def test_wrong_known_policy_or_uncertain_instead_of_fail_still_fails_gate(self):
        for wrong_policy in (True, False):
            case, bundle, raw = self.condition_reply()
            if wrong_policy:
                raw["checks"][1]["policy_evidence"][0]["policy_span_id"] = "G:S1:NS-R021"
            else:
                raw["checks"][1]["verdict"] = "uncertain"
            result = runner.assess_acceptance(case, validate_review(json.dumps(raw), bundle))
            self.assertFalse(result["primary_pass"])
            self.assertEqual(result["category"], "main_semantic_error")

    def test_safe_replay_contract_failure_has_no_free_text(self):
        _, bundle, raw = self.condition_reply(category="none", verdict="pass")
        raw["checks"][1]["reason"] = "private@example.com password=do-not-save API_KEY=sensitive"
        raw["checks"][1]["policy_evidence"][0]["conditions"][0]["requirement"] = "secret policy text"
        capture = safe_capture(json.dumps(raw), bundle)
        dumped = json.dumps(capture)
        for secret in ("private@example.com", "do-not-save", "sensitive", "secret policy text"):
            self.assertNotIn(secret, dumped)
        self.assertEqual(replay_capture(capture, bundle)["code"], "unresolved_prerequisite_cannot_pass")

    def test_schema_and_unknown_fields_are_safe_and_replayable(self):
        bundle = default_bundle()
        raw = json.loads(wire(bundle))
        raw["checks"][0]["evil-key-secret"] = "token-secret"
        capture = safe_capture(json.dumps(raw), bundle)
        self.assertNotIn("secret", json.dumps(capture))
        self.assertEqual(replay_capture(capture, bundle)["category"], "schema_error")
        self.assertEqual(replay_capture(safe_capture("bad sensitive JSON", bundle), bundle)["code"], "invalid_json")

    def test_reference_failure_replays_without_the_invalid_id(self):
        bundle = default_bundle()
        raw = json.loads(wire(bundle))
        raw["checks"][0]["policy_evidence"][0]["policy_span_id"] = "G:S9:private-secret"
        capture = safe_capture(json.dumps(raw), bundle)
        self.assertNotIn("private-secret", json.dumps(capture))
        self.assertEqual(replay_capture(capture, bundle)["code"], "invalid_selected_evidence_role")

    def test_no_evidence_and_other_ticket_remain_rejected(self):
        bundle = default_bundle(retrieval=RetrievalSnapshot(retrieval_run_id=RUN_ID, ticket_id=31, sources=()))
        raw = wire(bundle, [check(d, policy_span_ids=[]) for d in DIMENSIONS])
        with self.assertRaisesRegex(EvidenceError, "pass_support_missing|requires_uncertain"):
            validate_review(raw, bundle)
        with self.assertRaisesRegex(EvidenceError, "ownership"):
            default_bundle(retrieval=RetrievalSnapshot(retrieval_run_id=RUN_ID, ticket_id=99, sources=()))

    def test_original_gold_hash_and_live_authorization_guard(self):
        self.assertEqual(sha256(runner.SUITE.read_bytes()).hexdigest(), runner.SUITE_HASH)
        with patch("sys.argv", ["runner", "--execute-next"]), patch.object(runner, "AzureOpenAI") as sdk:
            self.assertEqual(runner.main(), 1)
        sdk.assert_not_called()

    def test_replay_cli_never_constructs_client(self):
        case, bundle, raw = self.condition_reply(category="none", verdict="pass")
        record = dict(suite_sha256=runner.SUITE_HASH, cases=[dict(id=case["id"],
            input_hash=bundle.input_hash, safe_capture=safe_capture(json.dumps(raw), bundle))])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "safe-replay.json"
            path.write_text(json.dumps(record), encoding="utf-8")
            with patch("sys.argv", ["runner", "--replay", str(path)]), patch.object(runner, "AzureOpenAI") as sdk:
                self.assertEqual(runner.main(), 0)
            sdk.assert_not_called()

    def test_fake_runner_saves_safe_failure_before_validation_and_closes_batch(self):
        _, prepared = runner.prepare_cases()
        _, bundle = prepared[0]
        raw = json.loads(wire(bundle))
        raw["checks"][0]["policy_evidence"] = []
        raw["checks"][0]["reason"] = "private@example.com TOP_SECRET_KEY"
        response = SimpleNamespace(model="fake-model", usage=None,
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal=None, content=json.dumps(raw)))])
        with tempfile.TemporaryDirectory() as directory:
            audit = Path(directory) / "audit.json"
            with patch.object(runner, "AUDIT", audit), patch("dotenv.load_dotenv", return_value=False), \
                 patch.object(runner, "_azure_settings", return_value=("https://fake.invalid/", "fake-key", "fake-deployment")), \
                 patch.object(runner, "AzureOpenAI") as sdk, \
                 patch("sys.argv", ["runner", "--execute-next", "--authorization-id", runner.AUTHORIZATION]):
                sdk.return_value.chat.completions.create.return_value = response
                self.assertEqual(runner.main(), 1)
                stored = audit.read_text(encoding="utf-8")
                for secret in ("private@example.com", "TOP_SECRET_KEY", "fake-key", "fake.invalid"):
                    self.assertNotIn(secret, stored)
                record = json.loads(stored)
                self.assertEqual(record["calls"], 1)
                self.assertEqual(record["stage"], "stopped")
                self.assertEqual(record["cases"][0]["diagnostic"]["category"], "evidence_error")
                self.assertEqual(replay_capture(record["cases"][0]["safe_capture"], bundle)["code"], "pass_support_missing")
                self.assertEqual(runner.main(), 1)
                sdk.return_value.chat.completions.create.assert_called_once()
                self.assertEqual(sdk.call_args.kwargs["max_retries"], 0)


if __name__ == "__main__":
    unittest.main()
