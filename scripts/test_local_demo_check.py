"""Offline checks for the read-only readiness utility; no sockets or secrets."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("local_check", Path(__file__).with_name("check-local-demo.py"))
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class LocalCheckTests(unittest.TestCase):
    def run_check(self, argv=(), error=None, endpoint=""):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        output = io.StringIO()
        def data(path, headers=None):
            if error:
                raise RuntimeError(error)
            return {"status":"ok", "rag_mode":"document"} if path == "/health" else {"email_mode":"demo", "quality_enabled":False}
        with patch.dict(os.environ, {}, clear=True), patch.object(checker, "dotenv_values", return_value={
                "GOOGLE_API_KEY":"synthetic-not-a-real-key", "AZURE_OPENAI_ENDPOINT":endpoint}), \
             patch.object(checker, "read_json", side_effect=data), \
             patch.object(checker, "urlopen", return_value=response), \
             patch.object(checker, "tls_probe") as probe, \
             patch("sys.argv", ["check-local-demo.py", *argv]), contextlib.redirect_stdout(output):
            code = checker.main()
        return code, json.loads(output.getvalue()), probe

    def test_ready_no_network_no_model(self):
        code, result, probe = self.run_check()
        self.assertEqual(code, 0)
        self.assertEqual(result["external_ai_calls"], 0)
        self.assertEqual(len(result["checks"]), 4)
        probe.assert_not_called()

    def test_failure_never_echoes_exception_or_secret(self):
        code, result, _ = self.run_check(error="synthetic-private-error-value")
        self.assertEqual(code, 1)
        self.assertNotIn("synthetic-private-error-value", json.dumps(result))

    def test_network_only_approved_hosts_no_arbitrary_endpoint(self):
        code, result, probe = self.run_check(["--network"], endpoint="https://untrusted.example.test/private")
        self.assertEqual(code, 0)
        probe.assert_called_once_with("generativelanguage.googleapis.com")
        self.assertEqual(result["checks"][-1]["status"], "not_checked_endpoint_not_allowlisted")
        self.assertNotIn("untrusted.example", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
