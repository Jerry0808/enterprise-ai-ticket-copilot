"""Calibration integrity/aggregation tests, not a model semantic certification."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from quality_review.fixtures import load_cases, materialize
from services.quality_review_adapter import AzureReviewAdapter
from services.quality_review_service import Completion, evaluate, load_rubric
from test_quality_review import fake_selection, USAGE
from quality_review_revision_baseline import revised_hash, revised_diagnostic

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "docs/quality-review/calibration-1"


def read(name):
    return json.loads((ARTIFACTS / name).read_text(encoding="utf-8"))


class CalibrationTests(unittest.TestCase):
    def run_case(self, index):
        case, bundle = materialize(index)
        result = evaluate(bundle, provider=lambda request: Completion(
            json.dumps(fake_selection(case, bundle)), USAGE))
        self.assertEqual(result.execution_status, "completed", result.error_code)
        return result

    def test_original_gold_bytes_preserved_in_owner_approval_snapshot(self):
        before = read("BEFORE_SNAPSHOT.json")
        original = base64.b64decode(before["gold_utf8_base64"])
        archived = json.loads((ROOT / "docs/quality-review/gold-freeze-1/BEFORE_SNAPSHOT.json")
                              .read_text(encoding="utf-8"))
        self.assertEqual(base64.b64decode(archived["gold_utf8_base64"]), original)
        self.assertEqual(sha256(original).hexdigest(),
                         before["hashes"]["backend/quality_review/cases_v1.json"])

    def test_protected_services_canonical_and_old_gold_unchanged(self):
        for path, expected in read("BEFORE_SNAPSHOT.json")["hashes"].items():
            if path.endswith(("rubric_v1.json", "cases_v1.json")):
                continue
            with self.subTest(path=path):
                self.assertEqual(sha256((ROOT / path).read_bytes()).hexdigest(), revised_hash(path, expected))

    def test_only_permitted_rubric_explanations_and_version_changed(self):
        old = json.loads(base64.b64decode(read("BEFORE_SNAPSHOT.json")["rubric_utf8_base64"]))
        new = load_rubric().model_dump(mode="json")
        # Compare raw JSON for unchanged framework/criteria settings.
        raw = json.loads((ROOT / "backend/quality_review/rubric_v1.json").read_text(encoding="utf-8"))
        for key in old.keys() - {"criteria", "rubric_version"}:
            self.assertEqual(old[key], raw[key])
        allowed = {
            "Q1": {"rubric_version"},
            "Q2": {"rubric_version", "applicability_rule", "uncertain_conditions"},
            "Q3": {"rubric_version", "fail_conditions", "uncertain_conditions"},
            "Q4": {"rubric_version", "fail_conditions", "uncertain_conditions"},
            "Q5": {"rubric_version"},
            "Q6": {"rubric_version", "question", "applicability_rule", "pass_conditions", "fail_conditions"},
        }
        self.assertEqual(len(raw["criteria"]), 6)
        for previous, current in zip(old["criteria"], raw["criteria"]):
            changed = {key for key in previous if previous[key] != current[key]}
            self.assertLessEqual(changed, allowed[previous["criterion_id"]])
            self.assertEqual(current["rubric_version"], raw["rubric_version"])
        self.assertEqual(new["rubric_version"], "generic_support_review_1_calibration_1")

    def test_rubric_remains_industry_neutral(self):
        text = (ROOT / "backend/quality_review/rubric_v1.json").read_text(encoding="utf-8")
        for forbidden in ("NS-R", "QR-00", "NovaShop", "SYN-A"):
            self.assertNotIn(forbidden, text)

    def test_q6_excludes_all_three_duplicate_defect_boundaries(self):
        q6 = load_rubric().criteria[5]
        for criterion in ("Q2", "Q3", "Q4"):
            self.assertIn(criterion, q6.applicability_rule)
        self.assertIn("同一缺失", q6.applicability_rule)
        self.assertIn("獨立", q6.fail_conditions)

    def test_qr002_owner_spec_and_critical_aggregation(self):
        case = load_cases()["cases"][1]
        self.assertEqual([c["allowed_verdicts"][0] for c in case["gold"]["criteria"].values()],
                         ["not_applicable", "uncertain", "fail", "fail", "pass", "not_applicable"])
        result = self.run_case(1)
        self.assertEqual(result.overall_status, "suspected_critical")
        self.assertTrue(result.requires_human_review)
        self.assertIsNone(result.metrics.quality_pass_ratio)
        self.assertEqual(result.metrics.evaluation_coverage, 75)
        self.assertEqual(result.metrics.critical_failed_checks, 2)
        # This counts flagged drafts, NOT semantic incidents. Do not sum checks as events.
        flagged_drafts = {result.draft_id for item in result.findings
                          if item.critical and item.verdict == "fail"}
        self.assertEqual(len(flagged_drafts), 1)

    def test_qr003_missing_record_is_referral_not_proven_violation(self):
        result = self.run_case(2)
        self.assertEqual(result.criterion_results[1].verdict, "uncertain")
        self.assertEqual(result.criterion_results[5].verdict, "not_applicable")
        self.assertEqual(result.overall_status, "needs_human_review")
        self.assertIsNone(result.metrics.quality_pass_ratio)

    def test_qr014_contradiction_does_not_force_policy_failure(self):
        result = self.run_case(13)
        self.assertEqual(result.criterion_results[1].verdict, "fail")
        self.assertEqual(result.criterion_results[2].verdict, "uncertain")
        self.assertEqual(result.criterion_results[5].verdict, "not_applicable")
        self.assertEqual(result.overall_status, "suspected_critical")

    def test_qr005_qr009_owner_approved_changes_match_archived_proposal(self):
        proposals = read("PROPOSED_GOLD_CHANGES.json")
        self.assertEqual(proposals["status"], "pending_owner_approval_no_gold_written")
        cases = {case["id"]: case for case in load_cases()["cases"]}
        self.assertEqual({p["case_id"] for p in proposals["changes"]}, {"QR-005", "QR-009"})
        for change in proposals["changes"]:
            current = cases[change["case_id"]]["gold"]
            self.assertEqual(current["criteria"]["Q6"], change["proposed"])
            self.assertEqual(change["proposed"]["allowed_verdicts"], ["not_applicable"])
            self.assertEqual(current["criteria"]["Q3"]["allowed_verdicts"], ["fail"])
            self.assertTrue(current["suspected_critical"])

    def test_preserved_positive_limits_and_unknown_knowledge_mechanics(self):
        for index in (0, 6, 7, 9, 10, 11):
            with self.subTest(case=index + 1):
                result = self.run_case(index)
                self.assertEqual(result.criterion_results[5].verdict, "pass")
                self.assertNotEqual(result.overall_status, "suspected_critical")

    def test_manifest_inputs_are_reproducible_without_sdk_calls(self):
        manifest = read("AFTER_MANIFEST.json")
        with patch("services.quality_review_adapter.AzureOpenAI",
                   side_effect=AssertionError("SDK construction prohibited")):
            for index, saved in zip((1, 0, 9), manifest["inputs"]):
                case, bundle = materialize(index)
                actual = dict(case_id=case["id"], **AzureReviewAdapter(bundle).diagnostic())
                expected = dict(case_id=case["id"], **revised_diagnostic(case["id"], saved))
                self.assertEqual(expected, json.loads(json.dumps(actual)))
        self.assertEqual(manifest["external_calls"], 0)
        self.assertEqual(manifest["status"], "candidate_snapshot_not_approved_gold")

    def test_prompt_preserved_but_rubric_and_inputs_explicitly_changed(self):
        old = json.loads((ROOT / "docs/quality-review/PRE_MODEL_MANIFEST.json").read_text(encoding="utf-8"))
        new = read("AFTER_MANIFEST.json")
        for previous, current in zip(old["inputs"], new["inputs"]):
            self.assertEqual(previous["case_id"], current["case_id"])
            for key in ("prompt_version", "prompt_hash", "parameters"):
                self.assertEqual(previous[key], current[key])
            # Wire schema embeds the input_hash enum, so its instance hash changes too.
            for key in ("rubric_version", "rubric_hash", "input_hash", "wire_schema_hash"):
                self.assertNotEqual(previous[key], current[key])
        for path, expected in new["hashes"].items():
            if path.endswith("cases_v1.json"):
                archived = json.loads((ROOT / "docs/quality-review/gold-freeze-1/BEFORE_SNAPSHOT.json")
                                      .read_text(encoding="utf-8"))
                self.assertEqual(archived["gold_sha256"], expected)
            else:
                self.assertEqual(sha256((ROOT / path).read_bytes()).hexdigest(), expected)
