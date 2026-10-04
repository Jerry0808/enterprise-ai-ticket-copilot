"""Actual pypdf extraction and failures; run in the document-tooling runtime."""
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import extract_novashop_corpus as extraction


def pdf_bytes(writer):
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


class PdfExtractionTests(unittest.TestCase):
    def test_actual_corpus_is_deterministic_and_every_page_and_body_has_valid_hash(self):
        first = extraction.extract_corpus(extraction.corpus.DEFAULT_OUTPUT)
        second = extraction.extract_corpus(extraction.corpus.DEFAULT_OUTPUT)
        self.assertEqual(extraction.encode_result(first), extraction.encode_result(second))
        self.assertEqual((first["document_count"], first["page_count"], first["section_count"]), (6, 13, 30))
        for document in first["documents"]:
            reader = PdfReader(extraction.corpus.DEFAULT_OUTPUT / document["filename"], strict=True)
            for page, pdf_page in zip(document["pages"], reader.pages):
                self.assertEqual(page["text"], pdf_page.extract_text(extraction_mode="plain"))
                self.assertEqual(page["text_sha256"], extraction.text_hash(page["text"]))
            for section in document["sections"]:
                page = document["pages"][section["page_start"] - 1]
                body = page["text"][section["body_start_offset"]:section["body_end_offset"]]
                self.assertEqual(section["extracted_body_sha256"], extraction.text_hash(body))
                self.assertEqual(section["normalized_content_sha256"], extraction.text_hash(extraction.corpus.normalize_text(body)))

    def test_empty_corrupt_and_zero_page_pdf_are_rejected(self):
        for content, code in ((b"", "empty_pdf"), (b"not a PDF", "invalid_pdf_structure"),
                              (b"%PDF-1.7\nbroken\n%%EOF", "invalid_pdf_structure"),
                              (pdf_bytes(PdfWriter()), "zero_page_pdf")):
            with self.subTest(code=code), self.assertRaises(extraction.PdfExtractionError) as caught:
                extraction.extract_pdf(content)
            self.assertEqual(caught.exception.code, code)

    def test_encrypted_pdf_is_rejected_even_with_empty_password(self):
        for password in ("", "synthetic-password"):
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.encrypt(password)
            with self.subTest(empty_password=not password), self.assertRaises(extraction.PdfExtractionError) as caught:
                extraction.extract_pdf(pdf_bytes(writer))
            self.assertEqual(caught.exception.code, "encrypted_pdf")

    def test_blank_and_image_only_pages_fail_without_ocr(self):
        for image_only in (False, True):
            writer = PdfWriter()
            page = writer.add_blank_page(width=100, height=100)
            if image_only:
                image = DecodedStreamObject()
                image.set_data(b"\xff\xff\xff")
                image.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
                              NameObject("/Width"): NumberObject(1), NameObject("/Height"): NumberObject(1),
                              NameObject("/ColorSpace"): NameObject("/DeviceRGB"), NameObject("/BitsPerComponent"): NumberObject(8)})
                page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject({NameObject("/Im1"): writer._add_object(image)})})
                content = DecodedStreamObject()
                content.set_data(b"q 100 0 0 100 0 0 cm /Im1 Do Q")
                page[NameObject("/Contents")] = writer._add_object(content)
            with self.subTest(image_only=image_only), self.assertRaises(extraction.PdfExtractionError) as caught:
                extraction.extract_pdf(pdf_bytes(writer))
            self.assertEqual(caught.exception.code, "empty_or_unextractable_page")
            self.assertEqual(caught.exception.page_number, 1)

    def test_page_extraction_errors_do_not_echo_raw_error_or_text(self):
        page = SimpleNamespace(extract_text=lambda **kwargs: (_ for _ in ()).throw(RuntimeError("synthetic-secret-content")))
        with patch("pypdf.PdfReader", return_value=SimpleNamespace(is_encrypted=False, pages=[page])):
            with self.assertRaises(extraction.PdfExtractionError) as caught:
                extraction.extract_pdf(b"%PDF-1.7\n%%EOF")
        self.assertEqual(caught.exception.code, "page_extraction_failed")
        self.assertNotIn("synthetic-secret", str(caught.exception))

    def test_unextractable_or_invalid_characters_block_the_entire_pdf(self):
        good_page = SimpleNamespace(extract_text=lambda **kwargs: "synthetic page text")
        for value, code in ((None, "empty_or_unextractable_page"), (" ", "empty_or_unextractable_page"),
                            ("bad\ufffdtext", "invalid_extracted_characters"), ("bad\x00text", "invalid_extracted_characters")):
            bad_page = SimpleNamespace(extract_text=lambda **kwargs: value)
            with self.subTest(code=code), patch("pypdf.PdfReader", return_value=SimpleNamespace(is_encrypted=False, pages=[good_page, bad_page])):
                with self.assertRaises(extraction.PdfExtractionError) as caught:
                    extraction.extract_pdf(b"%PDF-1.7\n%%EOF")
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(caught.exception.page_number, 2)

    def test_policy_text_changes_are_detected_independently_of_snapshot_hash(self):
        manifest = json.loads((extraction.corpus.DEFAULT_OUTPUT / "manifest.json").read_text(encoding="utf-8"))
        documents = extraction.validate_manifest(manifest)
        for index, old, new in ((0, "不得", "可以"), (1, "10", "1")):
            document = documents[index]
            pages = extraction.extract_pdf((extraction.corpus.DEFAULT_OUTPUT / document["filename"]).read_bytes())
            altered = pages[0].text.replace(old, new, 1)
            self.assertNotEqual(altered, pages[0].text)
            with self.subTest(document=document["document_key"]), self.assertRaises(extraction.PdfExtractionError):
                extraction.verify_sections((replace(pages[0], text=altered), *pages[1:]), document, manifest["documents"][index], "1.0.0")

    def test_failed_last_document_publishes_nothing_and_retains_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            for source in extraction.corpus.DEFAULT_OUTPUT.iterdir():
                if source.suffix == ".pdf" or source.name == "manifest.json":
                    shutil.copy2(source, target / source.name)
            (target / "customer_service_sop.pdf").write_bytes(b"broken")
            output = target / "result.json"
            for existing in (False, True):
                if existing:
                    output.write_bytes(b"existing-owner-output")
                with patch.object(sys, "argv", ["extract", "--corpus-dir", str(target), "--output", str(output)]), patch("builtins.print") as printer:
                    self.assertEqual(extraction.main(), 1)
                self.assertTrue(any("FAILED" in str(call) for call in printer.call_args_list))
                self.assertEqual(output.exists(), existing)
                if existing:
                    self.assertEqual(output.read_bytes(), b"existing-owner-output")

    def test_rerun_does_not_overwrite_or_touch_output_and_changed_output_is_refused(self):
        result = extraction.extract_corpus(extraction.corpus.DEFAULT_OUTPUT)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "extraction.json"
            extraction.publish_result(result, output)
            before = output.stat().st_mtime_ns
            extraction.publish_result(result, output)
            self.assertEqual(before, output.stat().st_mtime_ns)
            self.assertEqual(output.read_bytes(), extraction.encode_result(result))
            output.write_bytes(b"owner modified content")
            with self.assertRaises(extraction.PdfExtractionError) as caught:
                extraction.publish_result(result, output)
            self.assertEqual(caught.exception.code, "existing_output_differs")
            self.assertEqual(output.read_bytes(), b"owner modified content")
