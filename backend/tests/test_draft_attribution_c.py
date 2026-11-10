"""C uses the existing provider, with no network or production persistence."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from services.draft_generation_provider import DraftGenerationResult, DraftGenerationError
from services.document_reply_service import InternalReply

spec=importlib.util.spec_from_file_location("draft_c",Path(__file__).resolve().parents[2]/"scripts/draft-attribution-c.py")
c=importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

class CTests(unittest.TestCase):
    def setUp(self):
        self.parent=json.loads((c.BASE/"input.json").read_text(encoding="utf-8"))
        b=self.parent["requests"]["B"]
        self.request=c.captured_request(b["config"]["system_instruction"],b["contents"],"fake-mini")
        self.bundle=dict(request=self.request)

    def result(self, text="資料需要人工確認。[S4][S5]", model=c.EXPECTED_MODEL):
        return DraftGenerationResult("azure_gpt41_nano",model,"fake-mini",
            InternalReply(internal_reply=text),20,10,30,12.5)

    def test_exact_b_system_user_and_output_contract(self):
        b=self.parent["requests"]["B"]
        self.assertEqual(self.request["messages"],[{"role":"system","content":b["config"]["system_instruction"]},
            {"role":"user","content":b["contents"]}])
        schema=self.request["response_format"]["json_schema"]
        self.assertTrue(schema["strict"])
        self.assertFalse(schema["schema"]["additionalProperties"])
        self.assertEqual(schema["schema"]["required"],["internal_reply"])
        self.assertNotIn("temperature",self.request)
        self.assertNotIn("max_completion_tokens",self.request)

    def test_model_must_actually_be_mini(self):
        with self.assertRaisesRegex(ValueError,"unexpected_actual_model"):
            c.validate_result(self.result(model="gpt-4.1-nano-2025-04-14"),self.request)

    def test_unknown_source_not_repaired(self):
        with self.assertRaisesRegex(ValueError,"unknown_citation"):
            c.validate_result(self.result(text="claim[S1]"),self.request)

    def test_usage_latency_and_actual_citations_preserved(self):
        value=c.validate_result(self.result(),self.request)
        self.assertEqual(value["cited_source_ids"],["S4","S5"])
        self.assertEqual(value["total_tokens"],30)
        self.assertEqual(value["llm_latency_ms"],12.5)
        self.assertNotIn("[S4]",value["customer_reply"])

    def test_missing_usage_remains_none(self):
        result=self.result()
        from dataclasses import replace
        result=replace(result,input_tokens=None,output_tokens=None,total_tokens=None)
        self.assertIsNone(c.validate_result(result,self.request)["total_tokens"])

    def test_no_approval_rejected_before_preflight(self):
        with patch.object(c,"check") as check:
            with self.assertRaisesRegex(ValueError,"approval"):
                c.execute(None)
            check.assert_not_called()

    def test_execute_once_no_resume(self):
        settings={"AZURE_OPENAI_ENDPOINT":"https://fake.openai.azure.com/",
            "AZURE_OPENAI_API_KEY":"offline-secret","AZURE_OPENAI_DEPLOYMENT":"fake-mini"}
        with tempfile.TemporaryDirectory() as directory, patch.object(c,"OUT",Path(directory)), \
             patch.object(c,"check",return_value=(self.bundle,{})), \
             patch("dotenv.dotenv_values",return_value=settings), \
             patch("services.draft_generation_provider.generate_draft",return_value=self.result()) as generate:
            c.execute("offline_approval_only")
            generate.assert_called_once()
            self.assertEqual(generate.call_args.kwargs["provider_id"],"azure_gpt41_nano")
            with self.assertRaises(FileExistsError): c.execute("offline_approval_only")
            generate.assert_called_once()
            saved=(Path(directory)/"result.json").read_text(encoding="utf-8")
            self.assertNotIn("offline-secret",saved)

    def test_provider_failure_stops_once_without_sensitive_context(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(c,"OUT",Path(directory)), \
             patch.object(c,"check",return_value=(self.bundle,{})), \
             patch("dotenv.dotenv_values",return_value={k:"offline-placeholder" for k in
                 ("AZURE_OPENAI_ENDPOINT","AZURE_OPENAI_API_KEY","AZURE_OPENAI_DEPLOYMENT")}), \
             patch("services.draft_generation_provider.generate_draft",side_effect=DraftGenerationError("timeout")) as generate:
            c.execute("offline_approval_only")
            generate.assert_called_once()
            value=json.loads((Path(directory)/"result.json").read_text())
            self.assertEqual(value["error_code"],"timeout")

    def test_contract_failure_keeps_received_usage_and_no_retry(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(c,"OUT",Path(directory)), \
             patch.object(c,"check",return_value=(self.bundle,{})), \
             patch("dotenv.dotenv_values",return_value={k:"offline-placeholder" for k in
                 ("AZURE_OPENAI_ENDPOINT","AZURE_OPENAI_API_KEY","AZURE_OPENAI_DEPLOYMENT")}), \
             patch("services.draft_generation_provider.generate_draft",return_value=self.result(text="claim[S7]")) as generate:
            c.execute("offline_approval_only")
            generate.assert_called_once()
            value=json.loads((Path(directory)/"result.json").read_text())
            self.assertEqual(value["status"],"failed_no_retry")
            self.assertEqual(value["provider_result"]["total_tokens"],30)
