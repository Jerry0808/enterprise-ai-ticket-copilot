"""No SDK/network invocation: test captured production requests and Fake responses."""
import copy
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import json
import unittest
from unittest.mock import patch

from services.document_reply_service import InternalReply

spec = importlib.util.spec_from_file_location("draft_ab", Path(__file__).resolve().parents[2] / "scripts/draft-attribution-ab.py")
ab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ab)


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.ticket = dict(id=42, subject="Synthetic issue", description="Unknown availability and fees", ai_summary="")
        self.sources = [dict(source_label=f"S{i}", document_title=f"Policy {i}", version="2.0.0",
            section="Test", page_start=1, page_end=1, source_type="policy", content=f"Policy sentence {i}") for i in range(1,6)]
        self.a = ab.capture(self.ticket, self.sources, "frozen-model")
        self.b = ab.capture(self.ticket, self.sources[3:], "frozen-model")
        self.bundle = dict(ticket_id=42, verified_facts=[], ticket=self.ticket, sources=self.sources,
                           requests=dict(A=self.a, B=self.b))

    def response(self, text="Further review needed.[S4]", usage=True, finish="STOP", parsed=True):
        return NS(model_version="actual-model", usage_metadata=NS(prompt_token_count=12,
            candidates_token_count=7,total_token_count=19) if usage else None,
            prompt_feedback=None, candidates=[NS(finish_reason=finish)],
            parsed=InternalReply(internal_reply=text) if parsed else None)

    def test_only_evidence_differs_and_original_labels_remain(self):
        ab.validate_pair(self.bundle)
        self.assertNotIn("[S1] Document:",self.b["contents"])
        self.assertIn("[S4] Document:",self.b["contents"])
        self.assertIn("[S5] Document:",self.b["contents"])
        self.assertEqual(self.a["config"],self.b["config"])

    def test_changed_customer_rejected(self):
        self.b["contents"]="changed"+self.b["contents"]
        with self.assertRaisesRegex(ValueError,"customer"): ab.validate_pair(self.bundle)

    def test_changed_config_rejected(self):
        self.b["config"]["temperature"]=0
        with self.assertRaisesRegex(ValueError,"config"): ab.validate_pair(self.bundle)

    def test_modified_evidence_rejected(self):
        self.b["contents"] += "secret gold answer"
        with self.assertRaisesRegex(ValueError,"reconstruction"): ab.validate_pair(self.bundle)

    def test_one_callback_and_real_usage_mapping(self):
        calls=[]
        def fake(req): calls.append(req); return self.response()
        result=ab.run_once(self.b,fake)
        self.assertEqual(len(calls),1)
        self.assertEqual(result["status"],"generated_pending_human_review")
        self.assertEqual(result["usage"]["total_tokens"],19)
        self.assertEqual(result["actual_model"],"actual-model")
        self.assertGreaterEqual(result["llm_latency_ms"],0)
        self.assertNotIn("[S4]",result["customer_reply"])

    def test_missing_usage_is_null_not_zero(self):
        result=ab.run_once(self.b,lambda req:self.response(usage=False))
        self.assertTrue(all(v is None for v in result["usage"].values()))

    def test_illegal_source_not_silently_removed(self):
        result=ab.run_once(self.b,lambda req:self.response(text="claim[S1]"))
        self.assertEqual(result["error_code"],"unknown_citation_not_repaired")
        self.assertEqual(result["internal_reply"],"claim[S1]")

    def test_truncation_keeps_usage(self):
        result=ab.run_once(self.b,lambda req:self.response(finish="MAX_TOKENS"))
        self.assertEqual(result["status"],"contract_failed")
        self.assertEqual(result["usage"]["total_tokens"],19)

    def test_invalid_json_contract_keeps_usage(self):
        result=ab.run_once(self.b,lambda req:self.response(parsed=False))
        self.assertEqual(result["error_code"],"invalid_structured_output")

    def test_unknown_api_outcome_not_retried(self):
        calls=[]
        def fake(req): calls.append(1); raise TimeoutError("sensitive payload")
        with self.assertRaises(TimeoutError): ab.run_once(self.b,fake)
        self.assertEqual(len(calls),1)

    def test_claim_cannot_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/"claim.json"
            ab.save_new(target,{"claimed":True})
            with self.assertRaises(FileExistsError): ab.save_new(target,{"claimed":False})

    def test_no_approval_rejected_before_sdk(self):
        with self.assertRaisesRegex(ValueError,"authorization"):
            ab.execute(Path("does-not-exist"),None)

    def test_source_mutation_cannot_change_frozen_request(self):
        original=copy.deepcopy(self.bundle)
        self.bundle["sources"][3]["content"]="changed rule"
        with self.assertRaisesRegex(ValueError,"reconstruction"): ab.validate_pair(self.bundle)
        self.assertNotEqual(ab.digest(original),ab.digest(self.bundle))

    def execute_fake(self, directory, responses):
        calls=[]
        def generate_content(**kwargs):
            calls.append(kwargs)
            response=responses[len(calls)-1]
            if isinstance(response,Exception): raise response
            return response
        client=NS(models=NS(generate_content=generate_content),close=lambda:None)
        manifest=dict(input_hash=ab.digest(self.bundle),sdk_options=dict(timeout_ms=60000,attempts=1))
        with patch.object(ab,"load_checked",return_value=(self.bundle,manifest)), \
             patch("dotenv.load_dotenv",return_value=False), \
             patch.dict(ab.os.environ,{"GOOGLE_API_KEY":"fake-key"}), \
             patch("google.genai.Client",return_value=client) as sdk:
            ab.execute(directory,"offline_approval_fixture")
            self.assertEqual(sdk.call_args.kwargs["http_options"].retry_options.attempts,1)
        return calls

    def test_execute_two_calls_only_no_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory)
            calls=self.execute_fake(directory,[self.response(),self.response()])
            self.assertEqual(len(calls),2)
            self.assertTrue((directory/"A-request.json").exists())
            self.assertTrue((directory/"B-result.json").exists())
            with self.assertRaises(FileExistsError):
                self.execute_fake(directory,[self.response(),self.response()])

    def test_api_failure_stops_batch_and_does_not_leak(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory)
            calls=self.execute_fake(directory,[TimeoutError("secret key or sensitive body")])
            self.assertEqual(len(calls),1)
            self.assertFalse((directory/"B-request.json").exists())
            saved=(directory/"A-result.json").read_text()
            self.assertNotIn("secret",saved)
            self.assertIn("generation_failed_no_retry",saved)

    def test_contract_failure_stops_batch(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory)
            calls=self.execute_fake(directory,[self.response(parsed=False)])
            self.assertEqual(len(calls),1)
            self.assertFalse((directory/"B-call-claim.json").exists())

    def test_changed_actual_model_invalidates_comparison(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory)
            other=self.response(); other.model_version="different-model"
            self.execute_fake(directory,[self.response(),other])
            self.assertIn("actual_model_mismatch",(directory/"B-result.json").read_text())

    def test_client_initialization_failure_has_safe_stage(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(ab,"load_checked",return_value=(self.bundle,{"input_hash":"fixture"})), \
             patch("dotenv.load_dotenv",return_value=False), \
             patch.dict(ab.os.environ,{"GOOGLE_API_KEY":"fake"}), \
             patch("google.genai.Client",side_effect=ValueError("sensitive credential")):
            ab.execute(Path(directory),"offline_approval_fixture")
            saved=json.loads((Path(directory)/"initialization-result.json").read_text())
            self.assertEqual(saved["diagnostic"]["failure_stage"],"client_initialization")
            self.assertNotIn("sensitive",json.dumps(saved))

    def test_sdk_exception_stage_and_safe_class(self):
        with tempfile.TemporaryDirectory() as directory:
            self.execute_fake(Path(directory),[TimeoutError("secret")])
            saved=json.loads((Path(directory)/"A-result.json").read_text())
            self.assertEqual(saved["diagnostic"]["failure_stage"],"sdk_generate_content")
            self.assertEqual(saved["diagnostic"]["exception_class"],"TimeoutError")
            self.assertEqual(saved["diagnostic"]["error_category"],"timeout")
            self.assertIsNotNone(saved["diagnostic"]["location"])

    def test_response_property_failure_is_distinct(self):
        class BrokenResponse:
            model_version=None
            @property
            def usage_metadata(self): raise ValueError("sensitive response")
        with tempfile.TemporaryDirectory() as directory:
            self.execute_fake(Path(directory),[BrokenResponse()])
            saved=json.loads((Path(directory)/"A-result.json").read_text())
            self.assertEqual(saved["diagnostic"]["failure_stage"],"response_validation")
            self.assertNotIn("sensitive",json.dumps(saved))

    def test_real_sdk_frozen_request_and_production_reach_fake_transport(self):
        # Real SDK request construction, but send is replaced BEFORE generation.
        from google import genai
        from google.genai import types
        import httpx
        from services import llm_service
        from services.document_reply_service import generate_document_reply
        bundle=json.loads((ab.DEFAULT_DIR/"input.json").read_text(encoding="utf-8"))
        with patch.dict(ab.os.environ,{"GOOGLE_GENAI_USE_VERTEXAI":"false"}):
            client=genai.Client(api_key="offline-placeholder",http_options=types.HttpOptions(
                timeout=60000,retry_options=types.HttpRetryOptions(attempts=1)))
        payload={"candidates":[{"content":{"parts":[{"text":'{"internal_reply":"Further review needed.[S4]"}'}],
            "role":"model"},"finishReason":"STOP"}],"modelVersion":"offline-model",
            "usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":7,"totalTokenCount":19}}
        sent=[]
        def send(request, **kwargs):
            sent.append(json.loads(request.content))
            return httpx.Response(200,json=payload,request=request)
        try:
            with patch.object(client._api_client._httpx_client,"send",side_effect=send):
                for arm in ("A","B"):
                    req=bundle["requests"][arm]
                    result=ab.run_once(req,lambda r:client.models.generate_content(model=r["model"],
                        contents=r["contents"],config=dict(r["config"],response_schema=InternalReply)))
                    self.assertEqual(result["status"],"generated_pending_human_review")
                with patch.object(llm_service,"LLM_MODEL",bundle["requests"]["A"]["model"]):
                    generate_document_reply(NS(**bundle["ticket"]),[NS(**s) for s in bundle["sources"]],client=client)
            self.assertEqual(len(sent),3)
            self.assertEqual(sent[0],sent[2])
        finally: client.close()

    def test_real_sdk_invalid_parameter_rejected_before_transport(self):
        from google import genai
        from pydantic import ValidationError
        with patch.dict(ab.os.environ,{"GOOGLE_GENAI_USE_VERTEXAI":"false"}):
            client=genai.Client(api_key="offline-placeholder")
        try:
            with patch.object(client._api_client._httpx_client,"send") as send:
                with self.assertRaises(ValidationError) as caught:
                    client.models.generate_content(model="offline",contents="test",config={"temperature":{}})
                send.assert_not_called()
                diagnostic=ab.safe_diagnostic(caught.exception,"sdk_generate_content")
                self.assertEqual(diagnostic["error_category"],"parameter_or_schema_validation")
        finally: client.close()
