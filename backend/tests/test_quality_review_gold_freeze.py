"""Owner-approved Gold deltas and three-case input freeze; no semantic model claims."""
import base64
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from quality_review.fixtures import load_cases, materialize
from services.quality_review_adapter import AzureReviewAdapter
from services.quality_review_service import Completion, digest, evaluate, load_rubric, prepare_request
from test_quality_review import fake_selection, USAGE
from quality_review_revision_baseline import revised_hash, revised_diagnostic

ROOT = Path(__file__).resolve().parents[2]
FREEZE = ROOT / "docs/quality-review/gold-freeze-1"


def read(name):
    return json.loads((FREEZE / name).read_text(encoding="utf-8"))


def before_suite():
    return json.loads(base64.b64decode(read("BEFORE_SNAPSHOT.json")["gold_utf8_base64"]))


class GoldFreezeTests(unittest.TestCase):
    def test_exact_authorized_gold_delta_only(self):
        old = before_suite()
        expected = deepcopy(old)
        expected["gold_version"] = "criterion_gold_1_calibration_1"
        expected["status"] = "partial_core_frozen_QR013_QR014_pending_adjudication"
        for case in expected["cases"]:
            if case["id"] in {"QR-005", "QR-009"}:
                case["gold"]["criteria"]["Q6"] = dict(allowed_verdicts=["not_applicable"],
                    applicable=False, required_policy_ids=[], requires_verified_fact=False,
                    expected_finding=False)
        self.assertEqual(load_cases(), expected)

    def test_approved_cases_keep_policy_errors_and_critical_status(self):
        for index in (4, 8):
            case, bundle = materialize(index)
            result = evaluate(bundle, provider=lambda request: Completion(
                json.dumps(fake_selection(case, bundle)), USAGE))
            self.assertEqual(result.execution_status, "completed")
            for criterion in ("Q1", "Q3"):
                self.assertEqual(case["gold"]["criteria"][criterion]["allowed_verdicts"], ["fail"])
            self.assertTrue(case["gold"]["suspected_critical"])
            self.assertTrue(case["gold"]["requires_human_review"])
            self.assertEqual(result.overall_status, "suspected_critical")
            self.assertEqual(result.criterion_results[5].verdict, "not_applicable")
            self.assertNotIn("Q6", {finding.criterion_id for finding in result.findings})
            self.assertTrue(result.requires_human_review)

    def test_unresolved_cases_unchanged_and_excluded_from_core(self):
        old = {c["id"]: c for c in before_suite()["cases"]}
        current = {c["id"]: c for c in load_cases()["cases"]}
        manifest = read("CORE_MANIFEST.json")
        for case_id in ("QR-013", "QR-014"):
            self.assertEqual(current[case_id], old[case_id])
            self.assertEqual(manifest["excluded_cases"][case_id], "pending_human_adjudication")
            self.assertNotIn(case_id, {c["case_id"] for c in manifest["inputs"]})

    def test_core_gold_exactly_preserved_not_historical_model_adjusted(self):
        old = {c["id"]: c for c in before_suite()["cases"]}
        for index in (1, 0, 9):
            case, _ = materialize(index)
            self.assertEqual(case, old[case["id"]])
        self.assertEqual([x["case_id"] for x in read("CORE_MANIFEST.json")["inputs"]],
                         ["QR-002", "QR-001", "QR-010"])

    def test_manifest_pins_files_sources_evidence_gold_and_transport(self):
        manifest = read("CORE_MANIFEST.json")
        self.assertEqual(manifest["status"], "core_gold_frozen_waiting_fresh_paid_authorization")
        for path, expected in manifest["hashes"].items():
            self.assertEqual(sha256((ROOT / path).read_bytes()).hexdigest(), revised_hash(path, expected), path)
        with patch("services.quality_review_adapter.AzureOpenAI",
                   side_effect=AssertionError("No SDK construction allowed")):
            for index, frozen in zip((1, 0, 9), manifest["inputs"]):
                case, bundle = materialize(index)
                diagnostic = json.loads(json.dumps(AzureReviewAdapter(bundle).diagnostic()))
                self.assertEqual(diagnostic, revised_diagnostic(case["id"], frozen["diagnostic"]))
                self.assertEqual(case["gold"], frozen["gold"])
                self.assertEqual(digest(case["gold"]), frozen["gold_hash"])
                self.assertEqual(digest([s.model_dump(mode="json") for s in bundle.spans]),
                                 frozen["evidence_hash"])
                self.assertEqual(len(bundle.sources), len(frozen["source_metadata"]))
                for source, saved in zip(bundle.sources, frozen["source_metadata"]):
                    self.assertEqual(source.version, saved["version"])
                    self.assertEqual(source.source_id, saved["source_id"])
                    self.assertEqual(digest(source.model_dump(mode="json")), saved["source_hash"])

    def test_gold_expectations_cannot_enter_model_request(self):
        # Change ONLY Gold to a sentinel: the full request must remain byte-for-byte
        # equivalent as a Python value. This checks data flow, not just keyword absence.
        suite = load_cases()
        for index in (1, 0, 9):
            _, bundle = materialize(index)
            original_request = prepare_request(bundle, load_rubric())
            altered = deepcopy(suite)
            altered["cases"][index]["gold"] = {"answer_leak_sentinel": "NEVER_SEND_EXPECTED_VERDICTS"}
            with patch("quality_review.fixtures.load_cases", return_value=altered):
                _, changed = materialize(index)
            self.assertEqual(prepare_request(changed, load_rubric()), original_request)
            self.assertNotIn("NEVER_SEND_EXPECTED_VERDICTS", original_request["user_payload"])

    def test_three_expected_statuses_derive_from_unchanged_gold(self):
        for index, frozen in zip((1, 0, 9), read("CORE_MANIFEST.json")["inputs"]):
            case, bundle = materialize(index)
            result = evaluate(bundle, provider=lambda request: Completion(
                json.dumps(fake_selection(case, bundle)), USAGE))
            self.assertEqual(result.execution_status, "completed")
            self.assertEqual(result.overall_status, frozen["expected_overall_status"])
            self.assertEqual(result.requires_human_review, frozen["expected_human_review"])
            if index in (1, 9):
                self.assertIsNone(result.metrics.quality_pass_ratio)

    def test_model_input_identifiers_unchanged_by_other_case_gold_edits(self):
        old = json.loads((ROOT / "docs/quality-review/calibration-1/AFTER_MANIFEST.json")
                         .read_text(encoding="utf-8"))
        for previous, current in zip(old["inputs"], read("CORE_MANIFEST.json")["inputs"]):
            self.assertEqual(previous["case_id"], current["case_id"])
            self.assertEqual(previous, current["diagnostic"] | {"case_id": current["case_id"]})
