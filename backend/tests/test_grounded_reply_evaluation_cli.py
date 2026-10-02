import contextlib
from html import escape
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from google import genai

from evaluation import evaluate_grounded_reply_quality as evaluation
from evaluation.evaluate_category_baseline import load_cases
from services import llm_service


class GroundedReplyEvaluationCliTests(unittest.TestCase):
    def test_default_local_mode_preserves_five_case_validation_without_provider(self):
        with patch.object(genai, "Client") as factory, contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(evaluation.main([]), 0)
        factory.assert_not_called()
        self.assertIn("Quality contexts: 5 valid", output.getvalue())
        self.assertIn("no external requests", output.getvalue())

    def test_selected_local_cases_do_not_construct_provider(self):
        for case_id in ("EVAL-017", "EVAL-002"):
            with self.subTest(case_id=case_id), patch.object(genai, "Client") as factory, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(evaluation.main(["--case-id", case_id]), 0)
                factory.assert_not_called()
                self.assertIn("Quality contexts: 1 valid", output.getvalue())
                self.assertIn(f"Selected case: {case_id}", output.getvalue())

    def test_invalid_case_refused_even_in_real_mode(self):
        with patch.object(genai, "Client") as factory, contextlib.redirect_stderr(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as error:
                evaluation.main(["--real-call", "--case-id", "EVAL-999"])
        self.assertEqual(error.exception.code, 2)
        factory.assert_not_called()
        self.assertIn("Unknown --case-id", output.getvalue())
        self.assertIn("EVAL-017", output.getvalue())

    def run_mock_generation(self, argv, failure=None):
        client = MagicMock()
        if failure is not None:
            client.models.generate_content.side_effect = failure
        else:
            client.models.generate_content.return_value = SimpleNamespace(
                parsed=llm_service.SuggestedReply(suggested_reply="您好。\n\n請協助確認，謝謝。"))
        with patch.object(genai, "Client", return_value=client) as factory, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            result = evaluation.main(argv)
        self.assertEqual(factory.call_args.kwargs["http_options"].retry_options.attempts, 1)
        client.close.assert_called_once()
        return result, client.models.generate_content, output.getvalue()

    def test_single_case_generates_once_with_its_fixed_evidence_and_current_model(self):
        gold = {case["case_id"]: case for case in load_cases()}
        contexts = json.loads(Path(evaluation.__file__).with_name(
            "grounded_reply_quality_cases.json").read_text(encoding="utf-8"))
        for case_id in ("EVAL-017", "EVAL-002", "EVAL-013"):
            with self.subTest(case_id=case_id):
                result, provider, output = self.run_mock_generation(["--real-call", "--case-id", case_id])
                self.assertEqual(result, 0)
                provider.assert_called_once()
                call = provider.call_args.kwargs
                self.assertEqual(call["model"], llm_service.LLM_MODEL)
                self.assertEqual(call["config"]["system_instruction"], llm_service.CUSTOMER_REPLY_POLICY)
                self.assertIn(escape(gold[case_id]["subject"]), call["contents"])
                expected = next(context for context in contexts if context["case_id"] == case_id)
                self.assertEqual(call["contents"].count("<article>"), 3)
                for knowledge_id in expected["knowledge_ids"]:
                    self.assertIn(f"Knowledge ID: {knowledge_id}", call["contents"])
                self.assertIn("Completed: 1/1; API requests: 1", output)
                self.assertIn("status: open", output)

    def test_default_real_mode_preserves_original_five_case_order(self):
        result, provider, output = self.run_mock_generation(["--real-call"])
        self.assertEqual(result, 0)
        self.assertEqual(provider.call_count, 5)
        expected_order = ["EVAL-002", "EVAL-017", "EVAL-007", "EVAL-011", "EVAL-013"]
        positions = [output.index(f"{case_id} |") for case_id in expected_order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("Completed: 5/5; API requests: 5", output)

    def test_single_case_failure_does_not_retry_or_run_another_case(self):
        result, provider, output = self.run_mock_generation(
            ["--real-call", "--case-id", "EVAL-017"], RuntimeError("Mock provider unavailable"))
        self.assertEqual(result, 1)
        provider.assert_called_once()
        self.assertIn("attempted requests: 1", output)
        self.assertNotIn("Mock provider unavailable", output)

    def test_default_failure_still_stops_after_first_case(self):
        result, provider, _ = self.run_mock_generation(["--real-call"], RuntimeError("Mock failure"))
        self.assertEqual(result, 1)
        provider.assert_called_once()


if __name__ == "__main__":
    unittest.main()
