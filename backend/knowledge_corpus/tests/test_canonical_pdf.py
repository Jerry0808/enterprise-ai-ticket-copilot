"""Real pypdf/ReportLab offline acceptance; run with the document-tooling Python."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from knowledge_corpus import canonical_pipeline as pipeline


class CanonicalPdfTests(unittest.TestCase):
    def test_real_pdf_build_extraction_chunks_are_deterministic_and_cross_page(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            first = pipeline.build(output, Path("C:/Windows/Fonts/msjh.ttc"))
            before = {p.name: p.read_bytes() for p in output.iterdir()}
            second = pipeline.build(output, Path("C:/Windows/Fonts/msjh.ttc"))
            self.assertEqual(first, second)
            self.assertEqual(before, {p.name: p.read_bytes() for p in output.iterdir()})
            sections = [s for d in first["documents"] for s in d["sections"]]
            self.assertTrue(any(s["page_start"] < s["page_end"] for s in sections))
            a = pipeline.chunk_outputs(before["extraction.json"])
            b = pipeline.chunk_outputs(before["extraction.json"])
            self.assertEqual(a, b)
            self.assertTrue(a["validation.json"]["all_core_spans_exact"])
            self.assertEqual(len(a["chunks.json"]["documents"]), 7)

    def test_frozen_output_rejects_changed_policy_without_overwriting(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            pipeline.build(output, Path("C:/Windows/Fonts/msjh.ttc"))
            before = {p.name: p.read_bytes() for p in output.iterdir()}
            source = copy.deepcopy(pipeline.load_source())
            source["documents"][0]["sections"][0]["paragraphs"][0]["text"] += "未批准改動。"
            with patch.object(pipeline, "load_source", return_value=source), self.assertRaises(ValueError):
                pipeline.build(output, Path("C:/Windows/Fonts/msjh.ttc"))
            self.assertEqual(before, {p.name: p.read_bytes() for p in output.iterdir()})

    def test_chunking_rejects_tampered_page_and_body_offsets(self):
        with tempfile.TemporaryDirectory() as temp:
            data = pipeline.build(Path(temp), Path("C:/Windows/Fonts/msjh.ttc"))
            for target in ("page", "span"):
                corrupted = copy.deepcopy(data)
                if target == "page":
                    corrupted["documents"][0]["pages"][0]["text"] += "修改"
                else:
                    corrupted["documents"][0]["sections"][0]["source_spans"][0]["start"] += 1
                with self.subTest(target=target), self.assertRaises(ValueError):
                    pipeline.chunk_outputs(pipeline.encode(corrupted))


if __name__ == "__main__":
    unittest.main()
