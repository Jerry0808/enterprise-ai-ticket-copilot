import base64
import os
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session, select

import main
from document_rag_models import DocumentRagModel
from quality_models import QualityModel, DemoSubmission
from services import demo_session_service as sessions
from support import BackendTestCase
import support_api


class DemoSessionTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine)
        QualityModel.metadata.create_all(self.engine)
        self.settings = patch.dict(os.environ, {"APP_ENV":"local", "DEMO_ACCESS_ENABLED":"true",
            "DEMO_ACCESS_USERNAME":"agent", "DEMO_ACCESS_PASSWORD":"synthetic-agent-password-only",
            "EMAIL_MODE":"demo", "SUPPORT_FORM_ENABLED":"true", "SUPPORT_FORM_CODE":"synthetic-customer-code-only"})
        self.settings.start(); self.addCleanup(self.settings.stop)
        sessions._sessions.clear(); support_api._submissions.clear()
        self.origin = {"Origin":"http://127.0.0.1:5173"}
        self.basic = {"Authorization":"Basic " + base64.b64encode(b"agent:synthetic-agent-password-only").decode()}

    def login(self):
        response = self.client.post('/demo/session', headers=self.basic)
        self.assertEqual(response.status_code, 200)
        return response

    def test_login_opaque_httponly_cookie_refresh_and_independent_customer(self):
        response = self.login()
        cookie = response.headers['set-cookie'].lower()
        self.assertIn('httponly', cookie); self.assertIn('samesite=strict', cookie)
        self.assertIn('max-age=28800', cookie)
        self.assertNotIn('synthetic-agent', response.text)
        self.assertEqual(self.client.get('/demo/session').json(), {'authenticated':True})
        self.assertEqual(self.client.get('/tickets').status_code,200)

    def test_customer_code_cannot_read_or_mutate_agent_data(self):
        customer = TestClient(main.app)
        self.addCleanup(customer.close)
        headers = {'X-Support-Code':'synthetic-customer-code-only'}
        for path in ('/tickets','/quality/summary','/demo/session'):
            self.assertEqual(customer.get(path,headers=headers).status_code,401)
        self.assertEqual(customer.post('/tickets/1/ai-workflow',headers=headers).status_code,401)
        self.login()
        self.assertEqual(customer.get('/tickets').status_code,401)

    def test_logout_revokes_even_previously_copied_cookie(self):
        self.login()
        token = self.client.cookies.get(sessions.COOKIE)
        self.assertEqual(self.client.delete('/demo/session',headers=self.origin).status_code,200)
        self.assertEqual(self.client.get('/tickets').status_code,401)
        self.assertNotIn('www-authenticate', self.client.get('/tickets').headers)
        self.client.cookies.set(sessions.COOKIE,token)
        self.assertEqual(self.client.get('/tickets').status_code,401)

    def test_cookie_writes_need_trusted_origin_and_do_not_enable_smtp(self):
        self.login()
        for headers in ({}, {'Origin':'https://untrusted.example'}, {'Origin':'http://127.0.0.1:9999'}):
            self.assertEqual(self.client.post('/tickets',headers=headers,json={}).status_code,403)
        for path in ('/email/inbound/sync','/tickets/1/email/send-and-resolve','/tickets/1/resolve'):
            self.assertEqual(self.client.post(path,headers=self.origin,json={}).status_code,403)
        self.assertEqual(self.client.delete('/demo/session',headers={'Origin':'https://untrusted.example'}).status_code,403)
        self.assertEqual(self.client.get('/demo/session').status_code,200)

    def test_expiry_restart_and_credential_change_require_login(self):
        self.login()
        with patch.object(sessions,'monotonic',return_value=10**15):
            self.assertEqual(self.client.get('/demo/session').status_code,401)
        self.login()
        with patch.dict(os.environ, {'DEMO_ACCESS_PASSWORD':'changed-synthetic-password'}):
            self.assertEqual(self.client.get('/tickets').status_code,401)
        self.login(); sessions._sessions.clear()
        self.assertEqual(self.client.get('/tickets').status_code,401)

    def test_invalid_login_and_forged_cookie_never_grant_access(self):
        self.assertEqual(self.client.post('/demo/session',headers={'Authorization':'Basic invalid'}).status_code,401)
        self.client.cookies.set(sessions.COOKIE,'forged-synthetic-token')
        self.assertEqual(self.client.get('/tickets').status_code,401)

    def test_browser_can_read_unauthorized_session_without_http_basic_challenge(self):
        response = self.client.get('/demo/session',headers=self.origin)
        self.assertEqual(response.status_code,401)
        self.assertEqual(response.headers.get('access-control-allow-origin'),self.origin['Origin'])
        self.assertEqual(response.headers.get('access-control-allow-credentials'),'true')
        self.assertNotIn('www-authenticate',response.headers)
        denied = self.client.get('/demo/session',headers={'Origin':'https://untrusted.example'})
        self.assertEqual(denied.status_code,401)
        self.assertNotIn('access-control-allow-origin',denied.headers)

    def test_session_store_is_bounded(self):
        first = sessions.issue_session()
        for _ in range(128): sessions.issue_session()
        self.assertEqual(len(sessions._sessions),128)
        self.assertFalse(sessions.valid_session(first))

    def test_manual_demo_send_preserves_exact_reply_and_single_receipt(self):
        ticket = self.create_ticket(channel='web_form')
        self.login()
        reply = '人工核對後回覆。\n第二段，尚待查核的事項不作承諾。'
        with patch('main.create_email_outbound_provider_from_environment') as smtp:
            self.assertEqual(self.client.post(f'/tickets/{ticket.id}/demo-send',headers=self.origin,
                json={'final_response':'   ','response_origin':'manual'}).status_code,422)
            response = self.client.post(f'/tickets/{ticket.id}/demo-send',headers=self.origin,
                json={'final_response':reply,'response_origin':'manual'})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['final_response'],reply)
            self.assertEqual(response.json()['status'],'resolved')
            self.assertFalse(response.json()['email_delivery_submitted'])
            self.assertEqual(self.client.post(f'/tickets/{ticket.id}/demo-send',headers=self.origin,
                json={'final_response':reply,'response_origin':'manual'}).status_code,409)
            smtp.assert_not_called()
        self.assertEqual(self.get_ticket(ticket.id).final_response,reply)
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(DemoSubmission)).all()),1)
