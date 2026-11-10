import os
from unittest.mock import patch

from fastapi.testclient import TestClient
import main
import support_api
from document_rag_models import DocumentRagModel
from quality_models import QualityModel
from services.demo_access_service import validate_cloud_settings
from support import BackendTestCase


class LocalNoAuthTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine)
        QualityModel.metadata.create_all(self.engine)
        self.settings = patch.dict(os.environ, {
            'LOCAL_DEMO_NO_AUTH':'true', 'APP_ENV':'local', 'EMAIL_MODE':'demo',
            'QUALITY_EVALUATION_ENABLED':'false', 'DEMO_ACCESS_ENABLED':'false',
            'SUPPORT_FORM_ENABLED':'true', 'SUPPORT_FORM_CODE':''})
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.local = TestClient(main.app, base_url='http://127.0.0.1:8000', client=('127.0.0.1',12345))
        self.addCleanup(self.local.close)
        support_api._submissions.clear()
        self.payload = dict(customer_name='合成客戶', customer_email='demo@example.com',
                            subject='免密碼驗收', description='請問一般處理時程？')
        self.origin = {'Origin':'http://127.0.0.1:5173'}

    def test_create_and_reload_without_either_credential_or_ai(self):
        with patch('main.execute_ai_workflow') as ai, patch('main.create_email_outbound_provider_from_environment') as smtp:
            response = self.local.post('/support/tickets', json=self.payload, headers=self.origin)
            self.assertEqual(response.status_code,201)
            self.assertTrue(response.json()['ticket_number'].startswith('TK-'))
            self.assertEqual(len(self.local.get('/tickets').json()),1)
            self.assertEqual(len(self.local.get('/tickets').json()),1)
            ai.assert_not_called()
            smtp.assert_not_called()

    def test_remote_peer_host_proxy_and_origin_cannot_use_local_bypass(self):
        self.assertEqual(self.client.get('/tickets').status_code,403)
        for headers in ({'Host':'evil.example'}, {'X-Forwarded-For':'127.0.0.1'}, {'Origin':'https://evil.example'}):
            self.assertEqual(self.local.get('/tickets',headers=headers).status_code,403)
        self.assertEqual(self.local.post('/support/tickets',json=self.payload).status_code,403)

    def test_real_send_resolve_sync_and_session_mutations_remain_blocked(self):
        for path in ('/tickets/1/email/send-and-resolve','/tickets/1/resolve','/email/inbound/sync','/demo/session'):
            self.assertEqual(self.local.post(path,json={},headers=self.origin).status_code,403)

    def test_invalid_settings_fail_closed_at_startup_and_request(self):
        for change in ({'APP_ENV':'cloud_demo'}, {'EMAIL_MODE':'live'},
                       {'QUALITY_EVALUATION_ENABLED':'true'}, {'DEMO_ACCESS_ENABLED':'true'}):
            with patch.dict(os.environ,change):
                with self.assertRaises(RuntimeError): validate_cloud_settings()
                self.assertEqual(self.local.get('/tickets').status_code,403)

    def test_input_validation_rate_limit_and_disabled_form_are_preserved(self):
        self.assertEqual(self.local.post('/support/tickets',json={**self.payload,'customer_email':'bad'},headers=self.origin).status_code,422)
        support_api._submissions.clear()
        for _ in range(5):
            self.assertEqual(self.local.post('/support/tickets',json=self.payload,headers=self.origin).status_code,201)
        self.assertEqual(self.local.post('/support/tickets',json=self.payload,headers=self.origin).status_code,429)
        with patch.dict(os.environ,{'SUPPORT_FORM_ENABLED':'false'}):
            self.assertEqual(self.local.post('/support/tickets',json=self.payload,headers=self.origin).status_code,503)
