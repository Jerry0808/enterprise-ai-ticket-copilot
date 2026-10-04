"""Offline Phase 4 contracts: exact coverage, provenance and safe publication."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from knowledge_corpus import chunk_novashop_sections as chunker


class SectionChunkingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = chunker.DEFAULT_INPUT.read_bytes()
        cls.outputs = chunker.build_outputs(cls.snapshot)

    def test_real_corpus_profile_and_whole_sections(self):
        profile = self.outputs['length-profile.json']
        self.assertEqual((profile['section_count'], profile['min'], profile['median'], profile['max']), (30, 155, 172.5, 217))
        self.assertEqual(profile['distribution'], {'up_to_200': 28, '201_to_400': 2, 'over_400': 0})
        report = self.outputs['validation.json']
        self.assertEqual((report['chunk_count'], report['split_sections'], report['overlap_chunks']), (30, 0, 0))
        self.assertTrue(all(row['exact_text_preserved'] and row['source_sha256'] == row['reconstructed_core_sha256'] for row in report['sections']))

    def test_all_source_offsets_hashes_and_metadata(self):
        sources = chunker.validate_extraction(json.loads(self.snapshot))
        chunks = self.outputs['chunks.json']['chunks']
        self.assertEqual(len({item['chunk_id'] for item in chunks}), 30)
        for source, item in zip(sources, chunks):
            self.assertEqual(item['content'], source.text)
            self.assertEqual(item['content'], source.page['text'][item['source_page_start_offset']:item['source_page_end_offset']])
            self.assertEqual(item['content_sha256'], chunker.text_hash(item['content']))
            self.assertEqual(item['knowledge_id'], source.source['knowledge_id'])
            self.assertEqual(item['canonical_content_sha256'], source.source['canonical_content_sha256'])
            self.assertEqual(item['pdf_sha256'], source.document['file_sha256'])
            self.assertEqual(item['version'], source.document['version'])
            self.assertEqual(item['page_start'], source.source['page_start'])
            self.assertEqual(item['section_title'], source.source['title'])
            self.assertEqual(item['applicability'], source.source['applicability'])
            self.assertEqual(item['chunking_version'], chunker.CHUNKING_VERSION)

    def test_byte_determinism_and_idempotent_publication(self):
        repeated = chunker.build_outputs(self.snapshot)
        self.assertEqual({key: chunker.encode(value) for key, value in self.outputs.items()}, {key: chunker.encode(value) for key, value in repeated.items()})
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            chunker.publish_outputs(self.outputs, target)
            before = {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in target.iterdir()}
            chunker.publish_outputs(repeated, target)
            self.assertEqual(before, {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in target.iterdir()})

    def test_conflicting_output_refused_without_partial_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target / 'validation.json').write_text('existing owner data', encoding='utf-8')
            with self.assertRaisesRegex(chunker.ChunkingError, 'existing_output_differs'):
                chunker.publish_outputs(self.outputs, target)
            self.assertEqual([path.name for path in target.iterdir()], ['validation.json'])

    def test_long_section_paragraph_boundaries_and_exact_coverage(self):
        paragraphs = ['甲' * 45 + '。', '乙' * 45 + '。', '丙' * 45 + '。']
        text = '\n\n'.join(paragraphs)
        chunks = chunker.section_chunks(text, threshold=70)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(''.join(text[item['core_start']:item['core_end']] for item in chunks), text)
        for paragraph, item in zip(paragraphs, chunks):
            self.assertEqual(text[item['core_start']:item['core_end']].strip(), paragraph)

    def test_oversize_paragraph_splits_sentences_and_overlap_is_complete(self):
        text = ''.join(letter * 35 + '。\n' for letter in '甲乙丙丁戊己')
        chunks = chunker.section_chunks(text, threshold=80, overlap_limit=40)
        self.assertEqual(len(chunks), 3)
        complete_spans = {(left, right) for left, right, complete in chunker.sentence_spans(text) if complete}
        self.assertEqual(chunks[0]['source_start'], chunks[0]['core_start'])
        for item in chunks[1:]:
            overlap = text[item['source_start']:item['core_start']]
            self.assertLessEqual(chunker.non_whitespace_length(overlap), 40)
            self.assertIn((item['source_start'], item['core_start']), complete_spans)
        chunker.validate_core_coverage(text, chunks)

    def test_whole_section_has_no_overlap_and_threshold_is_inclusive(self):
        text = '甲' * 399 + '。\n'
        chunks = chunker.section_chunks(text)
        self.assertEqual(len(chunks), 1)
        self.assertFalse(chunks[0]['split_section'])
        self.assertEqual(chunks[0]['source_start'], 0)

    def test_atomic_long_sentence_not_cut_and_overlap_omitted(self):
        text = '甲' * 450 + '。\n短句。'
        chunks = chunker.section_chunks(text)
        self.assertEqual(len(chunks), 2)
        self.assertTrue(chunks[0]['oversize_atomic_unit'])
        self.assertEqual(chunks[1]['source_start'], chunks[1]['core_start'])
        chunker.validate_core_coverage(text, chunks)

    def test_unterminated_paragraph_never_used_as_overlap(self):
        text = '甲' * 65 + '\n\n' + '乙' * 65 + '。'
        chunks = chunker.section_chunks(text, threshold=70)
        self.assertEqual(chunks[1]['source_start'], chunks[1]['core_start'])

    def test_sentence_quotes_decimal_email_and_whitespace_preserved(self):
        text = '版本 1.2 與 a@example.com 不應拆開。「完成確認。」\n\nNext step. End!'
        spans = chunker.sentence_spans(text)
        self.assertEqual(''.join(text[left:right] for left, right, _ in spans), text)
        self.assertIn('a@example.com', text[spans[0][0]:spans[0][1]])
        self.assertTrue(text[spans[1][0]:spans[1][1]].rstrip().endswith('」'))

    def test_coverage_rejects_gaps_overlap_and_rewritten_content(self):
        text = '甲' * 45 + '。乙' * 45 + '。'
        original = chunker.section_chunks(text, threshold=50)
        for field, value in [('core_start', 1), ('core_end', len(text) + 1), ('content', '改寫'), ('core_sha256', '0' * 64)]:
            with self.subTest(field=field):
                chunks = copy.deepcopy(original)
                chunks[0][field] = value
                with self.assertRaises(chunker.ChunkingError):
                    chunker.validate_core_coverage(text, chunks)
        with self.assertRaises(chunker.ChunkingError):
            chunker.validate_core_coverage(text, original[:-1])

    def test_invalid_snapshot_fails_closed(self):
        data = json.loads(self.snapshot)
        mutations = [lambda d: d.update(section_count=29),
                     lambda d: d['documents'][0]['pages'][0].update(text='altered'),
                     lambda d: d['documents'][0]['sections'][0].update(body_end_offset=999999),
                     lambda d: d['documents'][0]['sections'][0].update(page_end=2),
                     lambda d: d['documents'][0]['sections'][0].update(extracted_body_sha256='0' * 64)]
        for mutate in mutations:
            changed = copy.deepcopy(data)
            mutate(changed)
            with self.assertRaises(chunker.ChunkingError):
                chunker.build_outputs(json.dumps(changed).encode())
        with self.assertRaisesRegex(chunker.ChunkingError, 'duplicate_json_key'):
            chunker.build_outputs(b'{"company":"NovaShop","company":"other"}')

    def test_cli_needs_only_json_and_no_pdf_or_production_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'extraction.json'
            source.write_bytes(self.snapshot)
            result = subprocess.run([sys.executable, '-B', str(Path(chunker.__file__).resolve()), '--input', str(source)], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual((source.parent / 'chunking-v1' / 'chunks.json').read_bytes(), chunker.encode(self.outputs['chunks.json']))
        check = "import sys; from knowledge_corpus import chunk_novashop_sections; assert not any(k.startswith(('pypdf','database','services','seed_knowledge','knowledge_corpus.extract_','knowledge_corpus.build_')) for k in sys.modules)"
        result = subprocess.run([sys.executable, '-B', '-c', check], capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
