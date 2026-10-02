import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import support  # Ensures the existing backend import path and test environment.
import manual_verify_gemini_boundary as verification


class ManualGeminiBoundaryTests(unittest.TestCase):
    def test_production_sdk_boundary_preflight_passes_without_network(self):
        evidence = verification.run_verification()
        self.assertEqual(set(evidence), {"AI Analysis", "Embedding", "Grounded Reply"})
        for result in evidence.values():
            self.assertFalse(result["raw_pii_found"])
            self.assertTrue(result["typed_placeholders_present"])
        self.assertTrue(evidence["Grounded Reply"]["knowledge_context_present"])
        self.assertTrue(evidence["Grounded Reply"]["summary_redacted"])

    def test_unsafe_text_is_rejected_without_disclosing_it(self):
        subject, description, raw_values = verification.load_synthetic_fixture()
        with self.assertRaises(verification.BoundaryVerificationError) as caught:
            verification.verify_text(subject + description, raw_values, require_placeholders=True)
        self.assertFalse(any(value in str(caught.exception) for value in raw_values))

    def test_missing_placeholders_are_rejected(self):
        _, _, raw_values = verification.load_synthetic_fixture()
        with self.assertRaises(verification.BoundaryVerificationError):
            verification.verify_text("Ordinary support text", raw_values, require_placeholders=True)

    def test_failed_preflight_blocks_real_call_and_prints_only_safe_status(self):
        output = io.StringIO()
        with (
            patch("sys.argv", ["manual_verify_gemini_boundary.py", "--real-call"]),
            patch.dict("os.environ", {"GEMINI_API_KEY": "spy-only-test-key"}),
            patch.object(verification, "run_verification", side_effect=verification.BoundaryVerificationError()) as run,
            redirect_stdout(output),
        ):
            self.assertEqual(verification.main(), 1)
        run.assert_called_once_with()
        self.assertIn("External AI call blocked.", output.getvalue())


if __name__ == "__main__":
    unittest.main()
