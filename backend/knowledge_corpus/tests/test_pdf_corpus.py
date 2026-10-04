"""PDF tooling integration tests, run using the separate document runtime."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_novashop_corpus as corpus

FONT = Path(os.getenv("NOVASHOP_CORPUS_FONT", "C:/Windows/Fonts/msjh.ttc"))


class PdfCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not FONT.exists():
            raise unittest.SkipTest("Set NOVASHOP_CORPUS_FONT to a local Chinese TrueType font")

    def test_rebuild_is_identical_and_all_thirty_sections_extract_on_real_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            first = corpus.build_corpus(output, FONT)
            before = {path.name: path.read_bytes() for path in output.iterdir()}
            second = corpus.build_corpus(output, FONT)
            self.assertEqual(first, second)
            self.assertEqual(before, {path.name: path.read_bytes() for path in output.iterdir()})
            documents = corpus.map_documents(corpus.load_canonical_articles(), corpus.load_spec())
            count = 0
            for source, record in zip(documents, second["documents"]):
                self.assertEqual(corpus.verify_pdf(output / record["filename"], source), record["sections"])
                self.assertEqual(record["file_hash"], corpus.digest((output / record["filename"]).read_bytes()))
                count += len(record["sections"])
            self.assertEqual(count, 30)
            self.assertEqual(json.loads((output / "manifest.json").read_text(encoding="utf-8")), second)

    def test_unowned_pdf_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "payment_policy.pdf"
            path.write_bytes(b"owner content")
            with self.assertRaises(ValueError):
                corpus.build_corpus(Path(directory), FONT)
            self.assertEqual(path.read_bytes(), b"owner content")
            self.assertFalse((Path(directory) / "manifest.json").exists())

    def test_edited_pdf_blocks_publish_without_touching_other_files(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            corpus.build_corpus(output, FONT)
            (output / "refund_policy.pdf").write_bytes(b"edited artifact")
            before = {path.name: path.read_bytes() for path in output.iterdir()}
            with self.assertRaises(ValueError):
                corpus.build_corpus(output, FONT)
            self.assertEqual(before, {path.name: path.read_bytes() for path in output.iterdir()})

    def test_changed_policy_layout_or_version_cannot_replace_frozen_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            corpus.build_corpus(output, FONT)
            before = {path.name: path.read_bytes() for path in output.iterdir()}
            for change in ("version", "title", "metadata"):
                spec = corpus.load_spec()
                if change == "version":
                    spec["corpus_version"] = "1.0.1"
                elif change == "title":
                    spec["documents"][0]["title"] += " revised"
                else:
                    spec["status"] = "changed metadata"
                with self.subTest(change=change), patch.object(corpus, "load_spec", return_value=spec):
                    with self.assertRaises(ValueError):
                        corpus.build_corpus(output, FONT)
                self.assertEqual(before, {path.name: path.read_bytes() for path in output.iterdir()})
