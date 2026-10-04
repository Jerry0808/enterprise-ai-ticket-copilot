from dataclasses import asdict
import json
from pathlib import Path
import traceback
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from manual_verify_gemini_boundary import load_synthetic_fixture, PLACEHOLDERS
from services.document_ai_safety_service import DocumentAiSafetyError, prepare_document_for_external_ai
from services.pii_redaction_service import pii_redaction_service


class DocumentAiSafetyTests(unittest.TestCase):
    def test_safe_synthetic_document_passes_unchanged(self):
        content = "NovaShop 合成客服政策。應先確認訂單狀態，不得保證未確認的送達日期。"
        prepared = prepare_document_for_external_ai(content)
        self.assertEqual(prepared.outbound_text, content)
        self.assertEqual(prepared.metadata.redacted_entity_count, 0)
        self.assertNotIn(content, repr(prepared))

    def test_all_thirty_offline_chunks_pass_without_mutating_corpus(self):
        path = Path(__file__).resolve().parents[2] / "output/pdf/novashop/chunking-v1/chunks.json"
        original = path.read_bytes()
        corpus = json.loads(original)
        self.assertEqual(len(corpus["chunks"]), 30)
        for chunk in corpus["chunks"]:
            with self.subTest(chunk=chunk["chunk_id"]):
                content = chunk["content"]
                prepared = prepare_document_for_external_ai(content)
                self.assertEqual(prepared.outbound_text, content)
                self.assertEqual(prepared.metadata.redacted_entity_count, 0)
        self.assertEqual(path.read_bytes(), original)

    def test_existing_checksum_valid_pii_fixture_is_redacted_without_mapping_return(self):
        _, _, raw_values = load_synthetic_fixture()
        content = "\n".join(raw_values)
        with self.assertNoLogs("ticket_copilot.operations", level="DEBUG"), self.assertNoLogs(level="WARNING"):
            prepared = prepare_document_for_external_ai(content)
        for raw in raw_values:
            self.assertNotIn(raw, prepared.outbound_text)
            self.assertNotIn(raw, repr(prepared))
            self.assertNotIn(raw, json.dumps(asdict(prepared.metadata)))
        for placeholder in PLACEHOLDERS:
            self.assertIn(placeholder, prepared.outbound_text)
        self.assertEqual(prepared.metadata.redacted_entity_count, 4)
        self.assertFalse(hasattr(prepared, "placeholder_mapping"))

    def test_processing_failure_blocks_submission_without_raw_error_or_fallback(self):
        raw = "synthetic-private-token-do-not-log"
        detector = Mock()
        detector.redact_text.side_effect = RuntimeError(raw)
        provider = Mock()
        with self.assertNoLogs("ticket_copilot.operations", level="DEBUG"), self.assertNoLogs(level="WARNING"), self.assertRaises(DocumentAiSafetyError) as caught:
            prepared = prepare_document_for_external_ai(raw, pii_service=detector)
            provider.submit(prepared.outbound_text)
        provider.submit.assert_not_called()
        self.assertNotIn(raw, str(caught.exception))
        self.assertNotIn(raw, "".join(traceback.format_exception(caught.exception)))

    def test_incomplete_redaction_result_fails_closed(self):
        _, _, raw_values = load_synthetic_fixture()
        protected = pii_redaction_service.redact_text(raw_values[0])
        detector = Mock()
        detector.redact_text.return_value = SimpleNamespace(
            redacted_text=raw_values[0], detected_entities=protected.detected_entities,
            placeholder_mapping=protected.placeholder_mapping,
        )
        with self.assertRaises(DocumentAiSafetyError):
            prepare_document_for_external_ai(raw_values[0], pii_service=detector)

    def test_empty_and_invalid_content_are_blocked(self):
        for content in ("", "   ", None, 42):
            with self.subTest(kind=type(content).__name__), self.assertRaises(DocumentAiSafetyError):
                prepare_document_for_external_ai(content)
