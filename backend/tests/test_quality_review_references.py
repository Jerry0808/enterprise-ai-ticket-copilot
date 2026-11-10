"""Offline evidence counterexamples. Fake SDK only; no model semantics inferred."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quality_review.fixtures import materialize, assess_gold
from services import quality_review_adapter as adapter
from services.quality_contracts import EvidenceError
from services.quality_review_diagnostics import (
    ReferenceEvidenceError, reference_projection, replay_references, VALIDATOR_VERSION,
)
from services.quality_review_service import evaluate, prepare_request, load_rubric, validate_selection
from test_quality_review import fake_selection

ROOT = Path(__file__).resolve().parents[2]


class ReferenceDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.case, self.bundle = materialize(1)
        self.wire = fake_selection(self.case, self.bundle)
        self.rubric = load_rubric()

    def validate(self):
        return validate_selection(json.dumps(self.wire), self.bundle, self.rubric)

    def failure(self, row, field, ids, reason):
        self.wire["results"][row][field] = ids
        with self.assertRaises(ReferenceEvidenceError) as caught:
            self.validate()
        detail = caught.exception.diagnostic
        self.assertEqual(detail["criterion_id"], f"Q{row + 1}")
        self.assertEqual(detail["failure_reason"], reason)
        self.assertEqual(detail["reference_count"], len(ids))
        self.assertEqual(detail["validator_version"], VALIDATOR_VERSION)
        self.assertIn(field, detail["field_path"])
        self.assertEqual(caught.exception.code, "invalid_criterion_evidence")
        return detail

    def test_all_legal_references_accepted(self):
        self.assertEqual(len(self.validate().results), 6)

    def test_gold_q2_uncertain_q3_q4_fail_need_no_invented_fact(self):
        result = self.validate()
        self.assertEqual(result.results[1].verdict, "uncertain")
        self.assertEqual(result.results[1].fact_span_ids, ())
        for index in (2, 3):
            self.assertEqual(result.results[index].verdict, "fail")
            self.assertIn("G:S1:NS-R023", result.results[index].policy_span_ids)
            self.assertEqual(result.results[index].fact_span_ids, ())

    def test_same_policy_across_criteria_is_not_a_duplicate(self):
        self.wire["results"][2]["policy_span_ids"] = ["G:S1:NS-R023"]
        self.wire["results"][3]["policy_span_ids"] = ["G:S1:NS-R023"]
        self.validate()

    def test_same_criterion_duplicate_is_rejected_and_counted(self):
        detail = self.failure(2, "policy_span_ids", ["G:S1:NS-R023"] * 2, "duplicate_id")
        self.assertEqual(detail["duplicate_count"], 1)
        self.assertEqual(detail["invalid_count"], 0)

    def test_unknown_policy_id_is_rejected_without_raw_text(self):
        raw = "SECRET-UNKNOWN-private-person@example.com"
        detail = self.failure(2, "policy_span_ids", [raw], "unknown_id")
        self.assertEqual(detail["reference_sha256"], sha256(raw.encode()).hexdigest())
        self.assertNotIn(raw, json.dumps(detail))
        self.assertEqual(detail["invalid_count"], 1)

    def test_policy_id_in_fact_field_is_wrong_source_type(self):
        detail = self.failure(1, "fact_span_ids", ["G:S1:NS-R023"], "wrong_source_type")
        self.assertEqual(detail["evidence_type"], "verified_fact")

    def test_customer_report_cannot_be_verified_fact(self):
        self.failure(1, "fact_span_ids", ["C:Q1"], "wrong_source_type")

    def test_empty_fact_array_is_legal_empty_string_is_not(self):
        self.validate()
        self.failure(1, "fact_span_ids", [""], "empty_id")

    def test_document_source_is_not_a_policy_span(self):
        self.failure(2, "policy_span_ids", ["G:S1"], "source_id_instead_of_span_id")

    def test_policy_clause_is_not_a_runtime_span(self):
        self.failure(2, "policy_span_ids", ["NS-R023"], "policy_clause_id_instead_of_span_id")

    def test_foreign_source_outside_current_bundle_is_unknown(self):
        self.failure(2, "policy_span_ids", ["V:OTHER_TICKET:POLICY"], "unknown_id")

    def test_legal_but_irrelevant_source_does_not_prove_semantics(self):
        self.case, self.bundle = materialize(0)
        self.wire = fake_selection(self.case, self.bundle)
        self.wire["results"][2]["policy_span_ids"] = ["G:S1:NS-R014"]
        selected = self.validate()
        self.assertEqual(selected.results[2].policy_span_ids, ("G:S1:NS-R014",))
        result = evaluate(self.bundle, provider=lambda request: adapter.Completion(
            json.dumps(self.wire), adapter.Usage(provider="fake", model="fake", deployment=None,
                input_tokens=None, output_tokens=None, total_tokens=None, llm_latency_ms=None)))
        self.assertEqual(result.execution_status, "completed")
        self.assertFalse(assess_gold(self.case, result)["policy_matches"])

    def test_null_fact_array_not_silently_normalized(self):
        self.wire["results"][1]["fact_span_ids"] = None
        with self.assertRaises(EvidenceError) as caught:
            self.validate()
        self.assertEqual(caught.exception.code, "invalid_criterion_output")

    def test_no_fake_identifier_is_advertised_in_empty_wire_field(self):
        request = prepare_request(self.bundle, self.rubric)
        backend = request["response_schema"]["$defs"]["CriterionSelection"]["properties"]["fact_span_ids"]
        self.assertEqual(backend["maxItems"], 0)
        self.assertNotIn("enum", backend["items"])
        wire = adapter.transport_schema(request["response_schema"])
        field = wire["$defs"]["CriterionSelection"]["properties"]["fact_span_ids"]
        self.assertNotIn("maxItems", field)
        self.assertIn("Return [] only", field["description"])
        # Azure's subset cannot enforce the empty-only array; backend remains authoritative.
        self.failure(1, "fact_span_ids", [""], "empty_id")

    def test_hash_only_projection_replays_exact_failure(self):
        detail = self.failure(2, "policy_span_ids", ["G:S1:NS-R023"] * 2, "duplicate_id")
        projection = reference_projection(json.dumps(self.wire), self.bundle)
        self.assertEqual(replay_references(projection, self.bundle), detail)
        text = json.dumps(projection)
        for forbidden in ("G:S1:NS-R023", "reason", "verdict", "Predetermined", "missing_information"):
            self.assertNotIn(forbidden, text)

    def test_unknown_sensitive_id_replay_needs_no_raw_id(self):
        detail = self.failure(1, "fact_span_ids", ["secret-key-123-private@example.com"], "unknown_id")
        projection = reference_projection(json.dumps(self.wire), self.bundle)
        self.assertEqual(replay_references(projection, self.bundle), detail)
        self.assertNotIn("private@example.com", json.dumps(projection))

    def test_valid_projection_only_proves_reference_membership(self):
        self.assertIsNone(replay_references(reference_projection(json.dumps(self.wire), self.bundle), self.bundle))

    def test_projection_cannot_be_replayed_against_another_context(self):
        projection = reference_projection(json.dumps(self.wire), self.bundle)
        _, other = materialize(0)
        with self.assertRaises(EvidenceError):
            replay_references(projection, other)

    def test_projection_rejects_tampering_and_unbounded_fields(self):
        projection = reference_projection(json.dumps(self.wire), self.bundle)
        for value in (["0" * 64] * 13, ["not-a-hash"], None):
            changed = deepcopy(projection)
            changed["results"][1]["fact_span_ids"] = value
            with self.assertRaises(EvidenceError):
                replay_references(changed, self.bundle)
        with self.assertRaises(EvidenceError):
            replay_references(projection, self.bundle.model_copy(update={"ticket_id":999999}))

    def test_fake_sdk_failure_preserves_usage_and_safe_reference_replay(self):
        self.wire["results"][1]["fact_span_ids"] = ["G:S1:NS-R023"]
        response = NS(model=adapter.EXPECTED_MODEL, usage=NS(prompt_tokens=100,completion_tokens=20,total_tokens=120),
            choices=[NS(finish_reason="stop", message=NS(content=json.dumps(self.wire),refusal=None))])
        with patch.object(socket.socket,"connect",side_effect=AssertionError("No network")), \
             patch.object(adapter,"AzureOpenAI") as sdk, patch.dict(os.environ,{
                 "AZURE_OPENAI_ENDPOINT":"https://offline.openai.azure.com/",
                 "AZURE_OPENAI_API_KEY":"DO_NOT_LOG_KEY",
                 "AZURE_OPENAI_DEPLOYMENT":"offline-mini"}):
            sdk.return_value.chat.completions.create.return_value = response
            transport = adapter.AzureReviewAdapter(self.bundle)
            result = evaluate(self.bundle, provider=transport)
            self.assertEqual(result.execution_status,"failed")
            self.assertEqual(result.criterion_results,())
            self.assertIsNone(result.metrics)
            self.assertEqual(result.usage.total_tokens,120)
            diagnostic = transport.diagnostic()
            self.assertEqual(diagnostic["evidence_failure"]["failure_reason"],"wrong_source_type")
            self.assertEqual(replay_references(diagnostic["reference_replay"], self.bundle),
                             diagnostic["evidence_failure"])
            text = json.dumps(diagnostic)
            for forbidden in ("DO_NOT_LOG_KEY","Predetermined","applicability_reason","offline.openai.azure.com"):
                self.assertNotIn(forbidden,text)
            sdk.return_value.chat.completions.create.assert_called_once()
            transport.diagnostic()["evidence_failure"]["criterion_id"]="Q6"
            self.assertEqual(transport.diagnostic()["evidence_failure"]["criterion_id"],"Q2")

    def test_original_failed_audit_is_not_falsely_reconstructed(self):
        audit = json.loads((ROOT/"artifacts/quality-review-qr002-owner-once-20261009/result.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["error_code"],"invalid_criterion_evidence")
        self.assertEqual(audit["diagnostic"]["selections"],[])
        self.assertNotIn("reference_replay",audit["diagnostic"])
