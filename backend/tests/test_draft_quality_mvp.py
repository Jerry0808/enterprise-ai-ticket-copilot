"""Fake SDK + real API/persistence mechanics; never paid model validation."""
import json
import os
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from sqlmodel import Session, select
from support import BackendTestCase
from document_rag_models import DocumentRagDraft, DocumentRagModel, DocumentRetrievalRun
from quality_models import QualityModel, QualityEvaluation
from services import draft_quality_check_service as check
from services.draft_generation_provider import DraftGenerationError


class DraftCheckContractTests(unittest.TestCase):
    def setUp(self):
        self.data = check.prepare_input("請問處理多久？","公司沒有政策。",{"S1":"本次資料不足需人工確認。"})
        self.issue = dict(type="unsupported_claim",quote="公司沒有政策。",reason="資料範圍不足以證明企業沒有政策。",source_ids=["S1"])

    def test_valid_issue_and_empty_issues(self):
        self.assertTrue(check.validate_issues(json.dumps({"issues":[self.issue]}),self.data)[0]["needs_human_review"])
        self.assertEqual(check.validate_issues('{"issues":[]}',self.data),[])

    def test_invalid_quote_and_unknown_source_rejected_not_repaired(self):
        for change,reason in (({"quote":"虛構原句"},"check_quote_not_in_draft"),
                              ({"source_ids":["S2"]},"check_invalid_source"),
                              ({"source_ids":["S1","S1"]},"check_invalid_source")):
            with self.subTest(reason=reason),self.assertRaisesRegex(DraftGenerationError,reason):
                check.validate_issues(json.dumps({"issues":[dict(self.issue,**change)]}),self.data)

    def test_unknown_fields_types_and_duplicate_issues_rejected(self):
        for value in (dict(self.issue,type="verified_fact"),dict(self.issue,score=100)):
            with self.assertRaises(DraftGenerationError): check.validate_issues(json.dumps({"issues":[value]}),self.data)
        with self.assertRaisesRegex(DraftGenerationError,"duplicate_check_issue"):
            check.validate_issues(json.dumps({"issues":[self.issue,self.issue]}),self.data)

    def test_missing_citation_is_review_not_violation(self):
        issues = check.rule_issues("依目前可取得的資料，仍需確認。",{"S1"})
        self.assertEqual(issues[0]["type"],"citation_review")
        self.assertIn("不因此視為違規",issues[0]["reason"])
        self.assertEqual(issues[0]["quote"],"")

    def test_unclosed_source_label_is_format_error(self):
        issues = check.rule_issues("政策說明[S1",{"S1"})
        self.assertTrue(any(i["type"]=="citation_invalid" and i["quote"]=="[S1" for i in issues))

    def test_unknown_and_malformed_labels_and_internal_words(self):
        issues = check.rule_issues("知識庫[S9]與內部 Prompt[S1,S2]",{"S1"})
        self.assertEqual(sum(i["type"]=="citation_invalid" for i in issues),2)
        self.assertEqual(sum(i["type"]=="internal_wording" for i in issues),2)
        self.assertEqual(check.rule_issues("一般政策[S1]",{"S1"}),[])

    def test_customer_report_never_becomes_verified_fact(self):
        self.assertEqual(self.data["verified_case_records"],[])
        self.assertIn("customer_report",self.data)
        self.assertNotIn("expected",self.data)
        self.assertNotIn("gold",self.data)

    def test_privacy_and_length_boundaries(self):
        data = check.prepare_input("a@example.com","請核對 a@example.com",{"S1":"a@example.com"})
        self.assertNotIn("a@example.com",json.dumps(data))
        with self.assertRaises(DraftGenerationError): check.prepare_input("q","x"*45001,{})

    def fake(self,finish="stop",refusal=None,model=check.EXPECTED_MODEL,raw=None,usage=True):
        client = Mock()
        client.chat.completions.create.return_value=NS(model=model,
            usage=NS(prompt_tokens=12,completion_tokens=8,total_tokens=20) if usage else None,
            choices=[NS(finish_reason=finish,message=NS(refusal=refusal,content=raw or json.dumps({"issues":[self.issue]})))])
        return client

    def test_sdk_single_request_strict_schema_usage_no_retry(self):
        client=self.fake()
        with patch.object(check,"_azure_settings",return_value=("https://offline.invalid","fake","mini")), \
             patch.object(check,"AzureOpenAI",return_value=client) as factory:
            result=check.evaluate(self.data)
        self.assertEqual(factory.call_args.kwargs["max_retries"],0)
        self.assertEqual(result.metadata["total_tokens"],20)
        self.assertGreaterEqual(result.metadata["llm_latency_ms"],0)
        request=client.chat.completions.create.call_args.kwargs
        self.assertTrue(request["response_format"]["json_schema"]["strict"])
        self.assertEqual(request["max_completion_tokens"],1800)
        client.chat.completions.create.assert_called_once()
        client.close.assert_called_once()

    def test_missing_usage_is_null(self):
        with patch.object(check,"_azure_settings",return_value=("https://offline.invalid","fake","mini")), \
             patch.object(check,"AzureOpenAI",return_value=self.fake(usage=False)):
            self.assertIsNone(check.evaluate(self.data).metadata["total_tokens"])

    def test_refusal_truncation_model_and_json_failure(self):
        for kwargs in ({"finish":"length"},{"refusal":"no"},{"model":"other"},{"raw":"not json"}):
            client=self.fake(**kwargs)
            with patch.object(check,"_azure_settings",return_value=("https://offline.invalid","fake","mini")), \
                 patch.object(check,"AzureOpenAI",return_value=client), self.assertRaises(DraftGenerationError) as error:
                check.evaluate(self.data)
            self.assertEqual(error.exception.metadata["total_tokens"],20)
            client.chat.completions.create.assert_called_once()

    def test_http_errors_timeout_safe_no_retry(self):
        for status in (401,429,503,None):
            client=self.fake()
            error=TimeoutError("secret") if status is None else RuntimeError("secret")
            if status: error.status_code=status
            client.chat.completions.create.side_effect=error
            with patch.object(check,"_azure_settings",return_value=("https://offline.invalid","fake","mini")), \
                 patch.object(check,"AzureOpenAI",return_value=client),self.assertRaises(DraftGenerationError) as caught:
                check.evaluate(self.data)
            self.assertNotIn("secret",str(caught.exception))
            client.chat.completions.create.assert_called_once()


class DraftCheckApiTests(BackendTestCase):
    archived_quality_api = True
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine)
        QualityModel.metadata.create_all(self.engine)
        self.ticket=self.create_ticket()
        with Session(self.engine) as session:
            run=DocumentRetrievalRun(ticket_id=self.ticket.id)
            session.add(run);session.flush()
            draft=DocumentRagDraft(ticket_id=self.ticket.id,retrieval_run_id=run.id,
                internal_reply="公司沒有政策。",customer_reply="公司沒有政策。",model="fake-generation",prompt_version="test")
            session.add(draft);session.commit();session.refresh(draft)
            self.draft_id=draft.id
        self.url=f"/tickets/{self.ticket.id}/drafts/{self.draft_id}/quality-check"
        self.source=NS(source_label="S1",document_title="合成來源",version="1",section="限制",content="資料不足時人工核對。")
        self.sources=patch("quality_api.sources_for_run",return_value=[self.source])
        self.sources.start();self.addCleanup(self.sources.stop)

    def test_release_semantics_cannot_be_enabled_by_environment(self):
        with patch.dict(os.environ,{"DRAFT_QUALITY_AI_ENABLED":"true"}),patch.object(check,"evaluate") as ai:
            self.assertFalse(self.client.get(self.url).json()["semantic_enabled"])
            self.assertEqual(self.client.post(self.url).json()["evaluation"]["result"]["semantic_status"],"disabled")
            ai.assert_not_called()

    def test_rules_saved_refresh_same_draft_and_no_ai_call(self):
        with patch.dict(os.environ,{"DRAFT_QUALITY_AI_ENABLED":"false"}),patch.object(check,"evaluate") as ai:
            first=self.client.post(self.url)
            self.assertEqual(first.status_code,200,first.text)
            data=first.json()["evaluation"]
            self.assertEqual(data["result"]["semantic_status"],"disabled")
            self.assertIsNone(data["score"])
            self.assertEqual(self.client.get(self.url).json()["evaluation"]["id"],data["id"])
            self.assertEqual(self.client.post(self.url).json()["evaluation"]["id"],data["id"])
            ai.assert_not_called()

    def test_success_persist_before_sdk_idempotent_no_ticket_changes(self):
        def fake(data):
            with Session(self.engine) as session:
                task=session.exec(select(QualityEvaluation)).one()
                self.assertEqual(task.status,"running")
            return check.CheckCompletion([dict(type="unsupported_claim",quote="公司沒有政策。",reason="範圍不足",source_ids=["S1"],needs_human_review=True)],
                                         dict(evaluator_model="fake",input_tokens=10))
        with patch.object(check,"semantic_enabled",return_value=True),patch.object(check,"evaluate",side_effect=fake) as ai:
            response=self.client.post(self.url)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()["evaluation"]["status"],"completed")
            self.client.post(self.url);ai.assert_called_once()
        self.assertEqual(self.get_ticket(self.ticket.id).status.lower(),"open")
        self.assertFalse(self.get_ticket(self.ticket.id).final_response)

    def test_failure_persists_rules_and_never_retries(self):
        with patch.object(check,"semantic_enabled",return_value=True), \
             patch.object(check,"evaluate",side_effect=DraftGenerationError("timeout")) as ai:
            data=self.client.post(self.url).json()["evaluation"]
            self.assertEqual(data["status"],"failed")
            self.assertIsNone(data["score"])
            self.assertEqual(data["error_type"],"timeout")
            self.assertTrue(data["result"]["rule_issues"])
            self.client.post(self.url);ai.assert_called_once()

    def test_cross_ticket_and_run_rejected_before_ai(self):
        other=self.create_ticket()
        with patch.object(check,"evaluate") as ai:
            self.assertEqual(self.client.post(f"/tickets/{other.id}/drafts/{self.draft_id}/quality-check").status_code,404)
            ai.assert_not_called()

    def test_new_draft_has_no_previous_result(self):
        self.client.post(self.url)
        with Session(self.engine) as session:
            original=session.get(DocumentRagDraft,self.draft_id)
            new=DocumentRagDraft(ticket_id=self.ticket.id,retrieval_run_id=original.retrieval_run_id,
                internal_reply="新草稿",customer_reply="新草稿",model="fake",prompt_version="test")
            session.add(new);session.commit();session.refresh(new)
            new_url=f"/tickets/{self.ticket.id}/drafts/{new.id}/quality-check"
        self.assertIsNone(self.client.get(new_url).json()["evaluation"])

    def test_cloud_auth_and_trusted_write_boundaries(self):
        with patch.dict(os.environ,{"APP_ENV":"cloud_demo","DEMO_ACCESS_USERNAME":"demo","DEMO_ACCESS_PASSWORD":"long-test-password"}):
            self.assertEqual(self.client.get(self.url).status_code,401)
            self.assertEqual(self.client.post(self.url).status_code,401)

    def test_old_quality_view_does_not_parse_new_payload(self):
        self.client.post(self.url)
        old=self.client.get(f"/quality/tickets/{self.ticket.id}").json()
        self.assertIsNone(old["evaluation"])

    def test_legacy_retry_cannot_execute_manual_check_with_wrong_engine(self):
        with patch.dict(os.environ,{"DRAFT_QUALITY_AI_ENABLED":"false"}):
            task = self.client.post(self.url).json()["evaluation"]
        with patch.dict(os.environ,{"QUALITY_EVALUATION_ENABLED":"true"}):
            self.assertEqual(self.client.post(f"/quality/evaluations/{task['id']}/retry").status_code,409)
