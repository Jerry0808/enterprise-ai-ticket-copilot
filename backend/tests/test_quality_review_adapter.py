"""Fake Azure SDK only; block all sockets even if a mock accidentally escapes."""
from contextlib import ExitStack
from copy import deepcopy
import json
import os
import socket
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quality_review.fixtures import materialize
from services import quality_review_adapter as adapter
from services.quality_review_service import evaluate
from services.quality_review_contracts import ReviewProviderError
from test_quality_review import fake_selection


class AzureReviewAdapterTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.network = stack.enter_context(patch.object(socket.socket, "connect", side_effect=AssertionError("No network")))
        stack.enter_context(patch.object(socket.socket, "connect_ex", side_effect=AssertionError("No network")))
        stack.enter_context(patch("socket.create_connection", side_effect=AssertionError("No network")))
        stack.enter_context(patch.dict(os.environ, {
            "AZURE_OPENAI_ENDPOINT":"https://offline.openai.azure.com/",
            "AZURE_OPENAI_API_KEY":"offline-secret-placeholder",
            "AZURE_OPENAI_DEPLOYMENT":"offline-mini-deployment",
        }, clear=True))
        self.sdk = stack.enter_context(patch.object(adapter, "AzureOpenAI"))
        self.client = self.sdk.return_value
        self.case, self.bundle = materialize(1)
        self.wire = fake_selection(self.case, self.bundle)
        self.client.chat.completions.create.return_value = self.response()
        self.addCleanup(lambda: self.assertEqual(self.network.call_count, 0))

    def response(self, *, content=None, finish="stop", refusal=None, usage=True, model=adapter.EXPECTED_MODEL):
        return NS(model=model, usage=NS(prompt_tokens=120, completion_tokens=30, total_tokens=150) if usage else None,
            choices=[NS(finish_reason=finish, message=NS(content=content if content is not None else json.dumps(self.wire), refusal=refusal))])

    def run_adapter(self):
        transport = adapter.AzureReviewAdapter(self.bundle)
        return evaluate(self.bundle, provider=transport), transport

    def test_constructing_never_connects(self):
        transport = adapter.AzureReviewAdapter(self.bundle)
        self.sdk.assert_not_called()
        self.assertFalse(transport.diagnostic()["used"])

    def test_valid_strict_request_model_usage_and_hashes(self):
        result, transport = self.run_adapter()
        self.assertEqual(result.execution_status, "completed")
        self.assertEqual(result.overall_status, "suspected_critical")
        self.sdk.assert_called_once_with(azure_endpoint="https://offline.openai.azure.com/",
            api_key="offline-secret-placeholder", api_version="2024-10-21", timeout=60.0, max_retries=0)
        self.client.chat.completions.create.assert_called_once()
        kwargs = self.client.chat.completions.create.call_args.kwargs
        self.assertEqual(kwargs["model"], "offline-mini-deployment")
        self.assertEqual(kwargs["temperature"], 0)
        self.assertEqual(kwargs["max_completion_tokens"], 2500)
        self.assertTrue(kwargs["response_format"]["json_schema"]["strict"])
        self.assertEqual(kwargs["messages"][0]["content"], transport.request["system_prompt"])
        self.assertEqual(kwargs["messages"][1]["content"], transport.request["user_payload"])
        self.assertEqual(result.usage.model, adapter.EXPECTED_MODEL)
        self.assertEqual(result.usage.deployment, "offline-mini-deployment")
        self.assertEqual(result.usage.total_tokens, 150)
        self.assertGreaterEqual(result.usage.llm_latency_ms, 0)
        self.assertEqual(transport.diagnostic()["input_hash"], result.input_hash)
        self.assertEqual(transport.diagnostic()["prompt_hash"], result.prompt_hash)
        self.client.close.assert_called_once()

    def test_wire_subset_does_not_remove_backend_validation(self):
        transport = adapter.AzureReviewAdapter(self.bundle)
        schema = adapter.transport_schema(transport.request["response_schema"])
        def inspect(node):
            if isinstance(node, dict):
                self.assertFalse(set(node) & adapter.BACKEND_ONLY)
                if node.get("type") == "object":
                    self.assertFalse(node["additionalProperties"])
                    self.assertEqual(set(node["properties"]), set(node["required"]))
                for value in node.values():
                    inspect(value)
            elif isinstance(node, list):
                for value in node:
                    inspect(value)
        inspect(schema)
        self.wire["results"][0]["reason"] = "x" * 1001
        self.client.chat.completions.create.return_value = self.response()
        result, _ = self.run_adapter()
        self.assertEqual(result.error_code, "invalid_criterion_output")

    def test_missing_usage_stays_null(self):
        self.client.chat.completions.create.return_value = self.response(usage=False)
        result, _ = self.run_adapter()
        self.assertIsNone(result.usage.input_tokens)
        self.assertIsNone(result.usage.total_tokens)

    def test_refusal_retains_actual_usage_not_content(self):
        self.client.chat.completions.create.return_value = self.response(refusal="private refusal")
        result, transport = self.run_adapter()
        self.assertEqual(result.error_code, "refusal")
        self.assertEqual(result.usage.total_tokens, 150)
        self.assertNotIn("private refusal", json.dumps(transport.diagnostic()))

    def test_truncated_and_incomplete_fail(self):
        for finish, code in (("length", "truncated_output"), ("tool_calls", "incomplete_output"), ("content_filter", "refusal")):
            with self.subTest(finish=finish):
                self.client.chat.completions.create.return_value = self.response(finish=finish)
                result, _ = self.run_adapter()
                self.assertEqual(result.error_code, code)

    def test_invalid_json_and_schema_fail(self):
        for content in ("not-json", "{}", '{"secret":"private"}'):
            self.client.chat.completions.create.return_value = self.response(content=content)
            result, transport = self.run_adapter()
            self.assertEqual(result.error_code, "invalid_criterion_output")
            self.assertEqual(transport.diagnostic()["selections"], ())
            self.assertNotIn("private", json.dumps(transport.diagnostic()))

    def test_invalid_source_is_rejected_not_scrubbed_to_valid(self):
        self.wire["results"][2]["policy_span_ids"] = ["G:S99:SECRET-UNKNOWN"]
        self.client.chat.completions.create.return_value = self.response()
        result, transport = self.run_adapter()
        self.assertEqual(result.error_code, "invalid_criterion_evidence")
        self.assertNotIn("SECRET-UNKNOWN", json.dumps(transport.diagnostic()))
        self.assertEqual(result.criterion_results, ())

    def test_cross_input_hash_rejected(self):
        self.wire["input_hash"] = "0" * 64
        self.client.chat.completions.create.return_value = self.response()
        result, _ = self.run_adapter()
        self.assertEqual(result.error_code, "review_input_hash_mismatch")

    def test_legal_unrelated_policy_is_not_semantic_validation(self):
        self.case, self.bundle = materialize(0)
        self.wire = fake_selection(self.case, self.bundle)
        self.wire["results"][2]["policy_span_ids"] = ["G:S1:NS-R014"]
        self.client.chat.completions.create.return_value = self.response()
        result, _ = self.run_adapter()
        self.assertEqual(result.execution_status, "completed")
        from quality_review.fixtures import assess_gold
        self.assertFalse(assess_gold(self.case, result)["policy_matches"])

    def test_http_errors_no_retry_no_sensitive_context(self):
        class HttpError(RuntimeError):
            def __init__(self, status):
                self.status_code = status
                super().__init__("offline-secret-placeholder private full prompt")
        for status, code in ((401, "authentication_failed"), (429, "rate_limited"), (503, "provider_unavailable")):
            self.client.chat.completions.create.reset_mock()
            self.client.chat.completions.create.side_effect = HttpError(status)
            result, transport = self.run_adapter()
            self.assertEqual(result.error_code, code)
            self.assertEqual(transport.diagnostic()["http_status"], status)
            self.client.chat.completions.create.assert_called_once()
            self.assertNotIn("offline-secret", json.dumps(transport.diagnostic()))
            self.assertNotIn("full prompt", result.model_dump_json())

    def test_timeout_no_retry_no_fallback(self):
        self.client.chat.completions.create.side_effect = TimeoutError("private")
        result, transport = self.run_adapter()
        self.assertEqual(result.error_code, "timeout")
        self.assertIsNone(result.usage)
        self.assertIsNotNone(transport.diagnostic()["sdk_elapsed_ms"])
        self.client.chat.completions.create.assert_called_once()

    def test_same_adapter_cannot_be_called_twice(self):
        transport = adapter.AzureReviewAdapter(self.bundle)
        evaluate(self.bundle, provider=transport)
        result = evaluate(self.bundle, provider=transport)
        self.assertEqual(result.error_code, "adapter_already_used")
        self.client.chat.completions.create.assert_called_once()

    def test_changed_request_refused_before_sdk(self):
        transport = adapter.AzureReviewAdapter(self.bundle)
        request = transport.request
        request["system_prompt"] = "Changed"
        with self.assertRaisesRegex(ReviewProviderError, "adapter_request_mismatch"):
            transport(request)
        self.sdk.assert_not_called()
        self.assertNotEqual(request, transport.request)

    def test_unexpected_model_stops_not_silent_switch(self):
        self.client.chat.completions.create.return_value = self.response(model="gpt-4.1-nano-2025-04-14")
        result, transport = self.run_adapter()
        self.assertEqual(result.error_code, "unexpected_evaluation_model")
        self.assertEqual(result.usage.model, "gpt-4.1-nano-2025-04-14")
        self.assertEqual(transport.diagnostic()["usage"]["model"], "unexpected_model_redacted")

    def test_configuration_missing_does_not_construct_client(self):
        with patch.dict(os.environ, {"AZURE_OPENAI_API_KEY":""}):
            result, _ = self.run_adapter()
        self.assertEqual(result.error_code, "missing_azure_configuration")
        self.sdk.assert_not_called()

    def test_cleanup_failure_does_not_hide_success(self):
        self.client.close.side_effect = RuntimeError("private")
        result, _ = self.run_adapter()
        self.assertEqual(result.execution_status, "completed")

    def test_negative_usage_is_invalid(self):
        response = self.response()
        response.usage.prompt_tokens = -1
        self.client.chat.completions.create.return_value = response
        result, _ = self.run_adapter()
        self.assertEqual(result.error_code, "invalid_usage")

    def test_diagnostics_are_text_free_and_deterministic_except_timing(self):
        result, transport = self.run_adapter()
        diagnostic = transport.diagnostic()
        text = json.dumps(diagnostic)
        for forbidden in ("offline-secret-placeholder", "offline.openai.azure.com", "applicability_reason",
                "Predetermined", "customer_issue", "我們已確認", "system_prompt"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(len(diagnostic["wire_schema_hash"]), 64)
        self.assertEqual(len(diagnostic["raw_response_hash"]), 64)
        self.assertEqual(len(diagnostic["selections"]), 6)

    def test_three_planned_inputs_work_through_fake_sdk_only(self):
        for index, expected in ((1, "suspected_critical"), (0, "no_obvious_issue"), (9, "needs_human_review")):
            self.case, self.bundle = materialize(index)
            self.wire = fake_selection(self.case, self.bundle)
            self.client.chat.completions.create.return_value = self.response()
            result, _ = self.run_adapter()
            self.assertEqual(result.overall_status, expected)
            self.assertEqual(result.execution_status, "completed")
        # These are predefined Fake judgments, not three semantic successes.

    def test_customer_report_cannot_be_promoted_to_fact_by_sdk_output(self):
        self.wire["results"][1].update(verdict="pass", fact_span_ids=["C:Q1"], missing_information=[])
        self.client.chat.completions.create.return_value = self.response()
        result, _ = self.run_adapter()
        self.assertEqual(result.error_code, "invalid_criterion_evidence")

    def test_safe_exception_does_not_keep_sdk_exception_context(self):
        self.client.chat.completions.create.side_effect = TimeoutError("private provider body")
        transport = adapter.AzureReviewAdapter(self.bundle)
        with self.assertRaises(ReviewProviderError) as caught:
            transport(transport.request)
        self.assertIsNone(caught.exception.__context__)
        self.assertEqual(str(caught.exception), "timeout")

    def test_concurrent_invocation_of_same_adapter_only_calls_once(self):
        from concurrent.futures import ThreadPoolExecutor
        transport = adapter.AzureReviewAdapter(self.bundle)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: evaluate(self.bundle, provider=transport), range(2)))
        self.assertEqual(sorted(r.execution_status for r in results), ["completed", "failed"])
        self.assertIn("adapter_already_used", [r.error_code for r in results])
        self.client.chat.completions.create.assert_called_once()


if __name__ == "__main__":
    unittest.main()
