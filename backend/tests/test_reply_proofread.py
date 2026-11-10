"""Three-score contract/manual comparison tests. NOT model semantic validation."""
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from pydantic import ValidationError
from sqlmodel import Session, select
from support import BackendTestCase
from document_rag_models import DocumentRagModel, DocumentRagDraft, DocumentRetrievalRun
from quality_models import QualityModel, QualityEvaluation
from services import draft_quality_check_service as check
from services.draft_generation_provider import DraftGenerationError

ROOT=Path(__file__).resolve().parents[2]

def scores(values=(0,2,2)):
    return {key:{"value":value,"reason":"人工測試輸入，非 AI 實測結果"} for key,value in zip(check.DIMENSIONS,values)}

def output(values=(0,2,2), findings=None):
    return dict(scores=scores(values),findings=findings or [])

def finding(quote="公司沒有政策。",source_ids=None):
    return dict(dimension="policy_accuracy",quote=quote,reason="本次資料不足不能證明企業沒有政策。",
        suggestion="依目前資料尚無法確認，仍需人工核對。",source_ids=source_ids if source_ids is not None else ["S1"])

class ProofreadContractTests(unittest.TestCase):
    def test_total_requires_all_three_scores(self):
        for values,total in (((0,2,2),4),((2,2,2),6),((None,2,2),None),((None,None,None),None)):
            value=check.ProofreadOutput.model_validate(output(values))
            result=check.proofread_metrics([getattr(value.scores,k) for k in check.DIMENSIONS])
            self.assertEqual(result["total"],total)
            self.assertEqual(result["scored_count"],sum(v is not None for v in values))

    def test_score_range_types_and_missing_dimensions_rejected(self):
        for bad in (-1,3,True,1.0,"2"):
            with self.assertRaises(ValidationError): check.ProofreadOutput.model_validate(output((bad,2,2)))
        value=output();del value["scores"]["policy_accuracy"]
        with self.assertRaises(ValidationError): check.ProofreadOutput.model_validate(value)

    def test_quote_sources_and_whitespace_not_repaired(self):
        for value,reason in ((finding(quote="不存在"),"check_quote_not_in_draft"),
            (finding(source_ids=["S9"]),"check_invalid_source"),(finding(source_ids=["S1","S1"]),"check_invalid_source"),
            (dict(finding(),suggestion=" "),"invalid_proofread_finding")):
            with self.assertRaisesRegex(DraftGenerationError,reason):
                check.validate_proofread(output(findings=[value]),"公司沒有政策。",{"S1"})

    def test_saved_tk0042_inputs_without_expected_answers_in_model_data(self):
        old=json.loads((ROOT/'outputs/draft-attribution/tk0042-ab-2/input.json').read_text(encoding='utf-8'))
        c=json.loads((ROOT/'outputs/draft-attribution/tk0042-c-1/result.json').read_text(encoding='utf-8'))
        evidence={s['source_label']:s['content'] for s in old['sources'][3:]}
        question=old['ticket']['description']
        negative=check.prepare_input(question,c['internal_reply'],evidence)
        positive=check.prepare_input(question,'依目前可取得的資料，尚無足夠依據確認日本地區是否提供到府取件、相關費用或七天內完修服務，仍需進一步確認。',evidence)
        self.assertEqual(set(evidence),{'S4','S5'})
        self.assertEqual(negative['verified_case_records'],[])
        self.assertEqual(set(negative),{'customer_report','original_draft','verified_case_records','sources'})
        quote='目前我們尚無明確正式政策文件確認此項服務範圍及費用。'
        # This is a supplied offline judgment, not a model demonstrating H2 detection.
        self.assertTrue(check.validate_proofread(output(findings=[finding(quote,['S4','S5'])]),negative['original_draft'],evidence).findings)
        self.assertEqual(check.validate_proofread(output((2,2,2)),positive['original_draft'],evidence).findings,[])
        # A semantic miss is structurally valid; contract tests cannot certify it.
        self.assertEqual(check.validate_proofread(output((2,2,2)),negative['original_draft'],evidence).findings,[])

    def fake_client(self, value=None, model=check.EXPECTED_MODEL, finish='stop', refusal=None):
        response=NS(model=model,usage=NS(prompt_tokens=100,completion_tokens=20,total_tokens=120),
            choices=[NS(finish_reason=finish,message=NS(refusal=refusal,content=json.dumps(value or output())))])
        return NS(chat=NS(completions=NS(create=Mock(return_value=response))),close=Mock())

    def test_fake_azure_strict_single_call_usage_and_no_gold(self):
        client=self.fake_client()
        data=check.prepare_input('問題','公司沒有政策。',{'S1':'資料不足不能推論全部政策不存在。'})
        with patch.object(check,'_azure_settings',return_value=('https://offline.invalid','fake','mini')),patch.object(check,'AzureOpenAI',return_value=client) as factory:
            result,usage=check.evaluate_proofread(data)
        self.assertEqual(usage['total_tokens'],120)
        self.assertEqual(result.scores.policy_accuracy.value,0)
        self.assertEqual(factory.call_args.kwargs['max_retries'],0)
        client.chat.completions.create.assert_called_once()
        request=client.chat.completions.create.call_args.kwargs
        self.assertTrue(request['response_format']['json_schema']['strict'])
        self.assertEqual(json.loads(request['messages'][1]['content']),data)
        self.assertNotIn('gold',request['messages'][1]['content'].lower())

    def test_fake_azure_errors_refusal_truncation_model_and_bad_json(self):
        data=check.prepare_input('問題','公司沒有政策。',{'S1':'內容'})
        clients=[self.fake_client(finish='length'),self.fake_client(refusal='refused'),self.fake_client(model='wrong-model'),self.fake_client()]
        clients[-1].chat.completions.create.return_value.choices[0].message.content='not-json'
        for client in clients:
            with patch.object(check,'_azure_settings',return_value=('https://offline.invalid','fake','mini')),patch.object(check,'AzureOpenAI',return_value=client),self.assertRaises(DraftGenerationError):
                check.evaluate_proofread(data)
            client.chat.completions.create.assert_called_once()
        for status in (401,429,503,None):
            client=self.fake_client();error=RuntimeError('secret') if status else TimeoutError('secret')
            if status: error.status_code=status
            client.chat.completions.create.side_effect=error
            with patch.object(check,'_azure_settings',return_value=('https://offline.invalid','fake','mini')),patch.object(check,'AzureOpenAI',return_value=client),self.assertRaises(DraftGenerationError) as caught:
                check.evaluate_proofread(data)
            self.assertNotIn('secret',str(caught.exception));client.chat.completions.create.assert_called_once()

class ProofreadApiTests(BackendTestCase):
    archived_quality_api = True
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine);QualityModel.metadata.create_all(self.engine)
        self.ticket=self.create_ticket()
        with Session(self.engine) as session:
            run=DocumentRetrievalRun(ticket_id=self.ticket.id);session.add(run);session.flush()
            draft=DocumentRagDraft(ticket_id=self.ticket.id,retrieval_run_id=run.id,internal_reply='公司沒有政策。',customer_reply='公司沒有政策。',model='fake',prompt_version='test')
            session.add(draft);session.commit();session.refresh(draft);self.draft_id=draft.id
        self.url=f'/tickets/{self.ticket.id}/drafts/{self.draft_id}/proofread'
        self.source=NS(source_label='S1',document_title='測試政策',version='1',section='限制',content='本次資訊不足不等於企業沒有政策。')
        p=patch('quality_api.sources_for_run',return_value=[self.source]);p.start();self.addCleanup(p.stop)
        ai=patch.object(check,'evaluate_proofread',side_effect=AssertionError('No model calls'));self.ai=ai.start();self.addCleanup(ai.stop)

    def save(self,kind='original',content=None,values=(0,2,2),findings=None):
        return self.client.post(self.url,json=dict(kind=kind,content=content,**output(values,findings)))

    def test_roundtrip_exact_content_version_and_original_unchanged(self):
        a=self.save(findings=[finding()]);self.assertEqual(a.status_code,200,a.text)
        b=self.save('edited','依目前資料尚無法確認。',(2,2,2));self.assertEqual(b.status_code,200,b.text)
        history=self.client.get(self.url).json()
        self.assertFalse(history['ai_enabled']);self.assertEqual(len(history['reviews']),2)
        result=b.json()['result'];self.assertEqual(result['total'],6)
        self.assertEqual(result['reviewer_type'],'human')
        self.assertEqual(result['content_hash'],sha256('依目前資料尚無法確認。'.encode()).hexdigest())
        self.assertEqual(result['reply_version'],b.json()['id'])
        self.assertEqual(result['evidence_context_hash'],history['evidence_context_hash'])
        self.assertEqual(history['original_content'],'公司沒有政策。')
        self.assertEqual(self.get_ticket(self.ticket.id).final_response,'');self.ai.assert_not_called()

    def test_duplicate_immutable_revisions_and_no_old_score_on_new_content(self):
        first=self.save().json();self.assertEqual(self.save().json()['id'],first['id'])
        self.assertNotEqual(self.save(values=(1,2,2)).json()['id'],first['id'])
        one=self.save('edited','第一版',(2,2,2)).json()
        two=self.save('edited','第二版',(1,2,2)).json()
        self.assertNotEqual(one['result']['content_hash'],two['result']['content_hash'])
        self.assertEqual(len(self.client.get(self.url).json()['reviews']),4)

    def test_unknown_quote_source_stale_original_and_blank_are_rejected(self):
        self.assertEqual(self.save(content='假原稿').status_code,409)
        self.assertEqual(self.save('edited',' ').status_code,422)
        self.assertEqual(self.save(findings=[finding('不存在')]).status_code,422)
        self.assertEqual(self.save(findings=[finding(source_ids=['S9'])]).status_code,422)
        self.assertEqual(self.client.post(self.url,json=dict(kind='original',mode='ai',**output())).status_code,422)
        self.assertEqual(self.client.get(self.url).json()['reviews'],[])

    def test_uncertain_has_no_total_and_context_changes_invalidate_comparison(self):
        row=self.save(values=(None,2,2)).json();self.assertIsNone(row['result']['total'])
        old=row['result']['evidence_context_hash'];self.source.content='更新後來源'
        self.assertNotEqual(self.client.get(self.url).json()['evidence_context_hash'],old)

    def test_cross_ticket_and_run_and_new_draft_isolation(self):
        other=self.create_ticket()
        self.assertEqual(self.client.post(f'/tickets/{other.id}/drafts/{self.draft_id}/proofread',json=dict(kind='original',**output())).status_code,404)
        self.save()
        with Session(self.engine) as session:
            original=session.get(DocumentRagDraft,self.draft_id)
            new=DocumentRagDraft(ticket_id=self.ticket.id,retrieval_run_id=original.retrieval_run_id,internal_reply='新原稿',customer_reply='新原稿',model='fake',prompt_version='test')
            session.add(new);session.commit();session.refresh(new)
            self.assertEqual(self.client.get(f'/tickets/{self.ticket.id}/drafts/{new.id}/proofread').json()['reviews'],[])
            original.retrieval_run_id=DocumentRetrievalRun(ticket_id=other.id).id
            # Foreign-key-invalid / missing run is rejected, never re-linked.
            session.add(original);session.commit()
        self.assertEqual(self.client.get(self.url).status_code,404)

    def test_legacy_views_retry_and_cloud_auth_do_not_expose_manual_scores(self):
        row=self.save().json()
        self.assertIsNone(self.client.get(f'/quality/tickets/{self.ticket.id}').json()['evaluation'])
        self.assertEqual(self.client.post(f"/quality/evaluations/{row['id']}/retry").status_code,409)
        with patch.dict(os.environ,{'APP_ENV':'cloud_demo','DEMO_ACCESS_USERNAME':'demo','DEMO_ACCESS_PASSWORD':'long-test-password'}):
            self.assertEqual(self.client.get(self.url).status_code,401)
            self.assertEqual(self.save().status_code,401)

    def test_local_demo_origin_guard_remains_required(self):
        from fastapi.testclient import TestClient
        from main import app
        client=TestClient(app,base_url='http://127.0.0.1:8000',client=('127.0.0.1',19999));self.addCleanup(client.close)
        # Parent fixture already owns lifespan; no second document-mode boot on SQLite.
        with patch.dict(os.environ,{'LOCAL_DEMO_NO_AUTH':'true','APP_ENV':'local','RAG_MODE':'document','EMAIL_MODE':'demo','QUALITY_EVALUATION_ENABLED':'false','DEMO_ACCESS_ENABLED':'false'}):
            value=dict(kind='original',**output())
            self.assertEqual(client.post(self.url,json=value).status_code,403)
            self.assertEqual(client.post(self.url,json=value,headers={'Origin':'http://evil.invalid'}).status_code,403)
            self.assertEqual(client.post(self.url,json=value,headers={'Origin':'http://127.0.0.1:5173'}).status_code,200)

if __name__=='__main__': unittest.main()
