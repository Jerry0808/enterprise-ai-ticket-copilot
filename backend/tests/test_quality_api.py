import base64
import os
from unittest.mock import patch

from sqlmodel import Session, select
from document_rag_models import DocumentRagModel
from quality_models import QualityModel, DemoSubmission
from services.demo_access_service import validate_cloud_settings
from support import BackendTestCase


class QualityApiTests(BackendTestCase):
    archived_quality_api = True
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine)
        QualityModel.metadata.create_all(self.engine)

    def test_empty_summary_is_real_zero_with_no_fake_pass_rate(self):
        response = self.client.get('/quality/summary')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['draft_count'],0)
        self.assertIsNone(response.json()['pass_rate'])
        self.assertEqual(response.json()['evaluations'],[])

    def test_cloud_gate_protects_tickets_quality_and_docs(self):
        with patch.dict(os.environ,{'APP_ENV':'cloud_demo','DEMO_ACCESS_USERNAME':'reviewer','DEMO_ACCESS_PASSWORD':'synthetic-test-password'}):
            for path in ('/tickets','/quality/summary','/docs','/openapi.json'):
                self.assertEqual(self.client.get(path).status_code,401)
            auth='Basic '+base64.b64encode(b'reviewer:synthetic-test-password').decode()
            response=self.client.get('/quality/summary',headers={'Authorization':auth})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers['cache-control'],'no-store')
            for path in ('/email/inbound/sync','/tickets/1/ai-analysis','/tickets/1/email/send-and-resolve'):
                self.assertEqual(self.client.post(path,headers={'Authorization':auth}).status_code,403)

    def test_demo_mode_blocks_real_email_before_provider_creation(self):
        ticket=self.create_ticket()
        with patch.dict(os.environ,{'EMAIL_MODE':'demo'}), patch('main.create_email_outbound_provider_from_environment') as smtp, patch('main.create_email_provider_from_environment') as imap:
            self.assertEqual(self.client.post('/email/inbound/sync').status_code,409)
            response=self.client.post(f'/tickets/{ticket.id}/email/send-and-resolve',json={'final_response':'Human reply'})
            self.assertEqual(response.status_code,409)
            smtp.assert_not_called();imap.assert_not_called()

    def test_explicit_simulation_persists_receipt_and_no_smtp(self):
        ticket=self.create_ticket()
        with patch.dict(os.environ,{'EMAIL_MODE':'demo'}), patch('main.create_email_outbound_provider_from_environment') as smtp:
            response=self.client.post(f'/tickets/{ticket.id}/demo-send',json={'final_response':'Human reply','response_origin':'manual'})
            self.assertEqual(response.status_code,200)
            self.assertTrue(response.json()['demo_submission'])
            self.assertFalse(response.json()['email_delivery_submitted'])
            self.assertTrue(self.client.get('/tickets').json()[0]['demo_submission'])
            self.assertEqual(self.client.post(f'/tickets/{ticket.id}/demo-send',json={'final_response':'duplicate'}).status_code,409)
            smtp.assert_not_called()
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(DemoSubmission)).all()),1)

    def test_cloud_startup_fails_closed_without_security_settings(self):
        with patch.dict(os.environ,{'APP_ENV':'cloud_demo','DEMO_ACCESS_PASSWORD':''}):
            with self.assertRaises(RuntimeError):validate_cloud_settings()

    def test_retry_is_not_available_for_unknown_task(self):
        with patch.dict(os.environ,{'QUALITY_EVALUATION_ENABLED':'true'}):
            self.assertEqual(self.client.post('/quality/evaluations/00000000-0000-0000-0000-000000000000/retry').status_code,409)
