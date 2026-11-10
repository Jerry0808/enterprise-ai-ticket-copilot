"""Offline provider contract tests. Socket access is forbidden, including regressions."""
import json
import os
import socket
import traceback
import unittest
from contextlib import ExitStack
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import httpx2
from google.genai import types
from openai import AzureOpenAI as RealAzureOpenAI

# Import the existing response model without reading local dotenv secrets or
# constructing its unrelated legacy Gemini client. No production code is patched.
with patch('dotenv.load_dotenv', return_value=False), patch('google.genai.Client'):
    from services.document_reply_service import InternalReply
    from services import llm_service
    from services import draft_generation_provider as provider


class DraftGenerationProviderTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.network = self.stack.enter_context(patch.object(
            socket.socket, 'connect', side_effect=AssertionError('Network prohibited')))
        self.stack.enter_context(patch.object(
            socket.socket, 'connect_ex', side_effect=AssertionError('Network prohibited')))
        self.stack.enter_context(patch('socket.create_connection',
                                      side_effect=AssertionError('Network prohibited')))
        self.stack.enter_context(patch.dict(os.environ, {
            'AZURE_OPENAI_ENDPOINT': 'https://offline-test.openai.azure.com/',
            'AZURE_OPENAI_API_KEY': 'unit-test-placeholder',
            'AZURE_OPENAI_DEPLOYMENT': 'synthetic-nano-deployment',
        }, clear=True))
        self.azure = self.stack.enter_context(patch.object(provider, 'AzureOpenAI'))
        self.gemini = self.stack.enter_context(patch.object(provider.genai, 'Client'))
        self.azure.return_value.chat.completions.create.return_value = self.azure_response()
        self.gemini.return_value.models.generate_content.return_value = self.gemini_response()
        self.addCleanup(lambda: self.assertEqual(self.network.call_count, 0))

    @staticmethod
    def azure_response(content='{"internal_reply":"核准後通常五至十天。[S1]"}',
                       finish='stop', refusal=None):
        return NS(model='gpt-4.1-nano-2025-04-14', usage=NS(
            prompt_tokens=30, completion_tokens=12, total_tokens=42), choices=[NS(
                finish_reason=finish, message=NS(content=content, refusal=refusal))])

    @staticmethod
    def gemini_response():
        return NS(parsed=InternalReply(internal_reply='如核准，依政策處理。[S2]'),
            candidates=[NS(finish_reason=types.FinishReason.STOP)], prompt_feedback=None,
            model_version='synthetic-gemini-response-version', usage_metadata=NS(
                prompt_token_count=11, candidates_token_count=7, total_token_count=18))

    def generate(self, selected='azure_gpt41_nano'):
        return provider.generate_draft(provider_id=selected,
            system_prompt='Synthetic unchanged policy', user_prompt='Synthetic prepared context [S1]')

    def assert_reason(self, reason, selected='azure_gpt41_nano'):
        with self.assertRaises(provider.DraftGenerationError) as caught:
            self.generate(selected)
        self.assertEqual(caught.exception.reason, reason)
        self.assertIsNone(caught.exception.__context__)
        return caught.exception

    def test_azure_dispatch_schema_deployment_and_validated_content(self):
        result = self.generate()
        self.gemini.assert_not_called()
        self.azure.assert_called_once_with(azure_endpoint='https://offline-test.openai.azure.com/',
            api_key='unit-test-placeholder', api_version='2024-10-21', timeout=60.0, max_retries=0)
        sent = self.azure.return_value.chat.completions.create.call_args.kwargs
        self.assertEqual(sent['model'], 'synthetic-nano-deployment')
        self.assertEqual(sent['messages'][0]['content'], 'Synthetic unchanged policy')
        schema = sent['response_format']['json_schema']
        self.assertTrue(schema['strict'])
        self.assertFalse(schema['schema']['additionalProperties'])
        self.assertEqual(schema['schema']['required'], ['internal_reply'])
        self.assertEqual(result.provider_id, 'azure_gpt41_nano')
        self.assertEqual(result.deployment_name, 'synthetic-nano-deployment')
        self.assertEqual(result.model_name, 'gpt-4.1-nano-2025-04-14')
        self.assertIsInstance(result.content, InternalReply)
        self.assertIn('[S1]', result.content.internal_reply)
        self.azure.return_value.close.assert_called_once()

    def test_gemini_dispatch_reuses_model_and_existing_schema(self):
        result = self.generate('existing_gemini')
        self.azure.assert_not_called()
        options = self.gemini.call_args.kwargs['http_options']
        self.assertEqual(options.timeout, 60000)
        self.assertEqual(options.retry_options.attempts, 1)
        sent = self.gemini.return_value.models.generate_content.call_args.kwargs
        self.assertEqual(sent['model'], llm_service.LLM_MODEL)
        self.assertIs(sent['config']['response_schema'], InternalReply)
        self.assertEqual(sent['config']['system_instruction'], 'Synthetic unchanged policy')
        self.assertEqual(result.model_name, 'synthetic-gemini-response-version')
        self.assertIsNone(result.deployment_name)
        self.assertEqual((result.input_tokens, result.output_tokens, result.total_tokens), (11, 7, 18))
        self.gemini.return_value.close.assert_called_once()

    def test_invalid_provider_rejected_before_sdk_and_configuration(self):
        for value in ('unknown', '', 'https://arbitrary.invalid', None):
            with self.subTest(value=value):
                self.assert_reason('unsupported_provider', value)
        self.azure.assert_not_called()
        self.gemini.assert_not_called()

    def test_empty_prompt_rejected_before_sdk(self):
        with self.assertRaises(provider.DraftGenerationError):
            provider.generate_draft(provider_id='existing_gemini', system_prompt='', user_prompt='data')
        self.gemini.assert_not_called()

    def test_missing_azure_configuration_rejected_before_sdk(self):
        for name in ('AZURE_OPENAI_ENDPOINT', 'AZURE_OPENAI_API_KEY', 'AZURE_OPENAI_DEPLOYMENT'):
            with self.subTest(name=name), patch.dict(os.environ, {name: ' '}):
                self.assert_reason('missing_azure_configuration')
        self.azure.assert_not_called()

    def test_unsafe_endpoint_rejected(self):
        for endpoint in ('http://offline.invalid', 'https://user:pass@offline.invalid',
                         'https://offline.invalid/?credential=synthetic', 'https://[bad'):
            with self.subTest(endpoint=endpoint), patch.dict(os.environ, {'AZURE_OPENAI_ENDPOINT': endpoint}):
                self.assert_reason('invalid_azure_configuration')
        self.azure.assert_not_called()

    def test_usage_and_sdk_only_latency(self):
        with patch.object(provider, 'perf_counter', side_effect=[10.0, 10.125]):
            result = self.generate()
        self.assertEqual((result.input_tokens, result.output_tokens, result.total_tokens), (30, 12, 42))
        self.assertEqual(result.llm_latency_ms, 125.0)
        self.azure.return_value.chat.completions.create.assert_called_once()

    def test_missing_and_partial_usage_is_none_not_zero(self):
        for selected, response in (('azure_gpt41_nano', self.azure_response()),
                                   ('existing_gemini', self.gemini_response())):
            with self.subTest(selected=selected):
                if selected == 'azure_gpt41_nano':
                    response.usage = None
                    self.azure.return_value.chat.completions.create.return_value = response
                else:
                    response.usage_metadata = None
                    self.gemini.return_value.models.generate_content.return_value = response
                result = self.generate(selected)
                self.assertEqual((result.input_tokens, result.output_tokens, result.total_tokens), (None, None, None))
        response = self.azure_response()
        response.usage = NS(prompt_tokens=0, completion_tokens=None, total_tokens=None)
        self.azure.return_value.chat.completions.create.return_value = response
        result = self.generate()
        self.assertEqual(result.input_tokens, 0)
        self.assertIsNone(result.total_tokens)

    def test_invalid_usage_not_accepted_as_measurement(self):
        for value in (-1, True, '12'):
            response = self.azure_response()
            response.usage.prompt_tokens = value
            self.azure.return_value.chat.completions.create.return_value = response
            self.assert_reason('invalid_usage')

    def test_azure_refusal_truncation_and_unfinished_response(self):
        for finish, refusal, reason in (('stop', 'sensitive refusal', 'refusal'),
                ('content_filter', None, 'refusal'), ('length', None, 'truncated_output'),
                ('tool_calls', None, 'incomplete_output')):
            with self.subTest(finish=finish):
                self.azure.return_value.chat.completions.create.return_value = self.azure_response(
                    finish=finish, refusal=refusal)
                self.assert_reason(reason)

    def test_invalid_json_missing_wrong_extra_and_empty_fields(self):
        for content, reason in (('raw sensitive text', 'invalid_json'),
                ('{}', 'invalid_structured_output'), ('{"internal_reply":12}', 'invalid_structured_output'),
                ('{"internal_reply":"ok", "extra":"no"}', 'invalid_structured_output'),
                ('{"internal_reply":" "}', 'empty_draft'), (None, 'invalid_structured_output')):
            with self.subTest(content=content):
                self.azure.return_value.chat.completions.create.return_value = self.azure_response(content=content)
                self.assert_reason(reason)

    def test_empty_azure_choices_and_missing_model(self):
        response = self.azure_response()
        response.choices = []
        self.azure.return_value.chat.completions.create.return_value = response
        self.assert_reason('invalid_provider_response')
        response = self.azure_response()
        response.model = ''
        self.azure.return_value.chat.completions.create.return_value = response
        self.assert_reason('invalid_provider_response')

    def test_gemini_refusal_truncation_and_invalid_parsed_output(self):
        for finish, reason in ((types.FinishReason.SAFETY, 'refusal'),
                (types.FinishReason.MAX_TOKENS, 'truncated_output'), (None, 'incomplete_output')):
            response = self.gemini_response()
            response.candidates[0].finish_reason = finish
            self.gemini.return_value.models.generate_content.return_value = response
            self.assert_reason(reason, 'existing_gemini')
        response = self.gemini_response()
        response.parsed = None
        self.gemini.return_value.models.generate_content.return_value = response
        self.assert_reason('invalid_structured_output', 'existing_gemini')

    def test_sdk_error_payload_is_not_retained_and_no_fallback(self):
        raw = 'unit-test-placeholder PRIVATE CUSTOMER PAYLOAD'
        for status, reason in ((401, 'authentication_failed'), (429, 'rate_limited'),
                               (503, 'provider_unavailable')):
            with self.subTest(status=status):
                error = RuntimeError(raw)
                error.status_code = status
                self.azure.return_value.chat.completions.create.side_effect = error
                caught = self.assert_reason(reason)
                self.assertEqual(caught.http_status, status)
                self.assertNotIn(raw, ''.join(traceback.format_exception(caught)))
                self.assertIsNone(caught.__cause__)
        self.gemini.assert_not_called()

    def test_timeout_safe_and_no_second_call(self):
        self.azure.return_value.chat.completions.create.side_effect = TimeoutError('private payload')
        self.assert_reason('timeout')
        self.azure.return_value.chat.completions.create.assert_called_once()
        self.gemini.assert_not_called()

    def test_requests_do_not_mutate_global_model_or_environment(self):
        original_model = llm_service.LLM_MODEL
        original_env = dict(os.environ)
        first = self.generate('existing_gemini')
        second = self.generate('azure_gpt41_nano')
        third = self.generate('existing_gemini')
        self.assertEqual(first.provider_id, third.provider_id)
        self.assertNotEqual(first.provider_id, second.provider_id)
        self.assertEqual(llm_service.LLM_MODEL, original_model)
        self.assertEqual(dict(os.environ), original_env)
        self.assertEqual(self.gemini.call_count, 2)
        self.assertEqual(self.azure.call_count, 1)

    def test_real_azure_sdk_mock_transport_strict_request_and_usage(self):
        requests = []
        def handle(request):
            requests.append(request)
            body = json.loads(request.content)
            self.assertEqual(body['model'], 'synthetic-nano-deployment')
            self.assertTrue(body['response_format']['json_schema']['strict'])
            self.assertIn('api-version=2024-10-21', str(request.url))
            return httpx2.Response(200, json={'id': 'offline', 'object': 'chat.completion',
                'created': 0, 'model': 'gpt-4.1-nano-2025-04-14',
                'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {
                    'role': 'assistant', 'content': '{"internal_reply":"政策。[S1]"}'}}],
                'usage': {'prompt_tokens': 8, 'completion_tokens': 4, 'total_tokens': 12}})
        self.azure.side_effect = lambda **kwargs: RealAzureOpenAI(**kwargs,
            http_client=httpx2.Client(transport=httpx2.MockTransport(handle)))
        result = self.generate()
        self.assertEqual(len(requests), 1)
        self.assertEqual(result.total_tokens, 12)

    def test_real_sdk_401_429_503_are_one_attempt_and_sanitized(self):
        for status, reason in ((401, 'authentication_failed'), (429, 'rate_limited'),
                               (503, 'provider_unavailable')):
            with self.subTest(status=status):
                requests = []
                def handle(request):
                    requests.append(request)
                    return httpx2.Response(status, json={'error': {
                        'message': 'unit-test-placeholder PRIVATE PAYLOAD', 'code': 'synthetic'}})
                self.azure.side_effect = lambda **kwargs: RealAzureOpenAI(**kwargs,
                    http_client=httpx2.Client(transport=httpx2.MockTransport(handle)))
                caught = self.assert_reason(reason)
                self.assertEqual(caught.http_status, status)
                self.assertEqual(len(requests), 1)
                self.assertNotIn('PRIVATE PAYLOAD', ''.join(traceback.format_exception(caught)))

    def test_real_sdk_timeout_is_one_attempt_and_sanitized(self):
        requests = []
        def handle(request):
            requests.append(request)
            raise httpx2.ReadTimeout('PRIVATE PAYLOAD', request=request)
        self.azure.side_effect = lambda **kwargs: RealAzureOpenAI(**kwargs,
            http_client=httpx2.Client(transport=httpx2.MockTransport(handle)))
        caught = self.assert_reason('timeout')
        self.assertEqual(len(requests), 1)
        self.assertNotIn('PRIVATE PAYLOAD', ''.join(traceback.format_exception(caught)))


if __name__ == '__main__':
    unittest.main()
