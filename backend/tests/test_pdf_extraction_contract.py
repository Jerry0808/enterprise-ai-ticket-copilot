"""Extraction source contracts using only stdlib; no PDF/runtime dependencies."""
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import unittest

from knowledge_corpus import extract_novashop_corpus as extraction


class ExtractionContractTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((extraction.corpus.DEFAULT_OUTPUT / "manifest.json").read_text(encoding="utf-8"))
        self.documents = extraction.validate_manifest(self.manifest)
        self.document = self.documents[0]
        self.record = self.manifest["documents"][0]
        self.pages = []
        for number in range(1, self.record["page_count"] + 1):
            text = f"NovaShop | payment_policy | 1.0.0\np. {number}\n"
            for section, source in zip(self.document["sections"], self.record["sections"]):
                if source["page_start"] == number:
                    text += f"[{section['id']}] {section['title']}\nSection: {section['section_key']} | Category: {section['category']}\n核心客服規則：{section['note']}\n{section['content']}\n"
            self.pages.append(extraction.PageText(number, text, extraction.text_hash(text)))

    def verify(self, pages=None, record=None):
        return extraction.verify_sections(tuple(pages or self.pages), self.document, record or self.record, "1.0.0")

    def test_exact_policy_text_and_raw_offsets_are_traceable(self):
        sources = self.verify()
        self.assertEqual(len(sources), 5)
        for source, canonical in zip(sources, self.document["sections"]):
            text = self.pages[source.page_start - 1].text[source.body_start_offset:source.body_end_offset]
            self.assertEqual(extraction.corpus.normalize_text(text), extraction.corpus.normalize_text(canonical["content"]))
            self.assertEqual(extraction.text_hash(text), source.extracted_body_sha256)

    def test_changed_conditions_punctuation_and_added_claims_are_rejected(self):
        for kind in ("condition", "punctuation", "extra_claim"):
            original = self.pages[-1].text
            if kind == "condition":
                text = original.replace("若", "無論", 1)
            elif kind == "punctuation":
                text = original.replace("。", "！", 1)
            else:
                text = original + "保證明天完成退款。"
            with self.subTest(kind=kind), self.assertRaises(extraction.PdfExtractionError):
                self.verify(self.pages[:-1] + [replace(self.pages[-1], text=text)])

    def test_wrong_pages_duplicate_sections_and_missing_sections_fail(self):
        record = json.loads(json.dumps(self.record))
        record["sections"][0]["page_start"] = 2
        with self.assertRaises(extraction.PdfExtractionError):
            self.verify(record=record)
        for text in (self.pages[0].text + "[KB-PAY-001]", "NovaShop | payment_policy | 1.0.0 p. 1"):
            with self.subTest(text_length=len(text)), self.assertRaises(extraction.PdfExtractionError):
                self.verify([replace(self.pages[0], text=text), self.pages[1]])

    def test_manifest_is_anchored_to_six_documents_and_canonical_seed(self):
        for kind in ("count", "pages", "source", "policy", "filename"):
            manifest = json.loads(json.dumps(self.manifest))
            if kind == "count":
                manifest["documents"].pop()
            elif kind == "pages":
                manifest["documents"][0]["page_count"] += 1
            elif kind == "source":
                manifest["source_file_hash"] = "0" * 64
            elif kind == "policy":
                manifest["documents"][0]["sections"][0]["content"] += "保證完成。"
            else:
                manifest["documents"][0]["filename"] = "../outside.pdf"
            with self.subTest(kind=kind), self.assertRaises(extraction.PdfExtractionError):
                extraction.validate_manifest(manifest)

    def test_output_encoding_is_stable_utf8_without_dynamic_timestamp(self):
        result = {"text": "退款\n\n請確認。", "page_number": 1}
        encoded = extraction.encode_result(result)
        self.assertEqual(encoded, extraction.encode_result(result))
        self.assertEqual(json.loads(encoded), result)
        self.assertNotIn(b"\r\n", encoded)

    def test_import_does_not_load_pdf_database_or_provider_modules(self):
        result = subprocess.run([sys.executable, "-B", "-c",
            "import sys; from knowledge_corpus import extract_novashop_corpus; assert not {'database','models','main','pypdf','google.genai','seed_knowledge'}.intersection(sys.modules)"],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
