"""Fake SDK audit transport tests; never contact Gemini."""
import os
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from google import genai
from google.genai import types
from services import quality_demo_intake_service as intake


class RehearsalAuditTests(unittest.TestCase):
    def test_real_sdk_boundary_is_one_shot_and_preserves_returned_response(self):
        with tempfile.TemporaryDirectory() as folder:
            response = SimpleNamespace(model_version='fake-model', usage_metadata=None,
                                       model_dump=lambda **kw: {'synthetic_fake_response': True})
            generated = Mock(return_value=response)
            factory = Mock(side_effect=lambda *args, **kwargs: SimpleNamespace(models=SimpleNamespace(
                generate_content=generated, embed_content=Mock(return_value=response))))
            with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_CONTROLLED_INTAKE': 'true'}), \
                 patch.object(intake, 'STORE', Path(folder)), patch.object(genai, 'Client', factory), patch('uvicorn.run'):
                runpy.run_path(str(Path(__file__).resolve().parents[2] / 'scripts/quality-workspace-acceptance-server.py'), run_name='__main__')
                client = genai.Client(http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)))
                self.assertIs(client.models.generate_content(model='fake', contents='合成退款新工單驗收 / 1', config={}), response)
                with self.assertRaises(FileExistsError):
                    client.models.generate_content(model='fake', contents='合成退款新工單驗收 / 1', config={})
                self.assertEqual(generated.call_count, 1)
                with self.assertRaises(RuntimeError):
                    client.models.generate_content(model='fake', contents='unapproved content', config={})
                unsafe = genai.Client(http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=3)))
                with self.assertRaises(RuntimeError):
                    unsafe.models.generate_content(model='fake', contents='合成退款新工單驗收 / 2', config={})
                self.assertEqual(generated.call_count, 1)
