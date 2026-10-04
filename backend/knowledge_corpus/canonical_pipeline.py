"""Offline canonical-document adapter over the existing extraction/chunking core.

No application, DB or provider imports. Registry stores pointers, not policy text.
The legacy six-document pipeline remains available only for historical snapshots.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import tempfile

from .build_novashop_corpus import digest, normalize_text
from .extract_novashop_corpus import extract_pdf, compact_with_offsets
from .chunk_novashop_sections import section_chunks, percentile, encode, publish_outputs

SOURCE = Path(__file__).with_name("novashop") / "canonical_documents.json"
OUTPUT = Path(__file__).resolve().parents[2] / "output/pdf/novashop-canonical-v2.0.0-accepted"
VERSION = "canonical_section_v2"
THRESHOLD = 1000


def load_source(path: Path = SOURCE) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["schema_version"] != "novashop_canonical_documents_v1":
        raise ValueError("Unsupported canonical source")
    document_ids, section_ids, rule_ids = set(), set(), set()
    for doc in data["documents"]:
        if doc["document_key"] in document_ids or Path(doc["filename"]).name != doc["filename"]:
            raise ValueError("Duplicate or unsafe document")
        document_ids.add(doc["document_key"])
        expected = {"policy": "AUTHORITATIVE_POLICY", "sop": "INTERNAL_SOP", "reference": "DERIVED_GUIDANCE"}[doc["document_type"]]
        for section in doc["sections"]:
            if section["section_key"] in section_ids or not section["paragraphs"]:
                raise ValueError("Duplicate or empty section")
            section_ids.add(section["section_key"])
            for rule in section["paragraphs"]:
                if rule["rule_id"] in rule_ids or rule["authority_level"] != expected or not rule["text"].strip():
                    raise ValueError("Invalid rule ownership")
                rule_ids.add(rule["rule_id"])
    if len(data["legacy_classification"]) != 30:
        raise ValueError("Incomplete legacy classification")
    return data


def registry(data: dict) -> dict:
    """All semantic fields resolve to the exact owning paragraph, never a paraphrase."""
    rules = []
    for doc in data["documents"]:
        for section in doc["sections"]:
            for index, paragraph in enumerate(section["paragraphs"]):
                pointer = f"/documents/{data['documents'].index(doc)}/sections/{doc['sections'].index(section)}/paragraphs/{index}/text"
                rules.append({"policy_rule_id": paragraph["rule_id"], "domain": section["category"],
                              "title": section["title"], "rule_text_ref": pointer,
                              "condition_ref": pointer, "exception_ref": pointer,
                              "allowed_action_ref": pointer, "prohibited_action_ref": pointer,
                              "authority_level": paragraph["authority_level"],
                              "owning_document": doc["document_key"], "owning_section": section["section_key"],
                              "legacy_kb_mapping": paragraph["legacy_kb_ids"], "status": "approved_limited_scope",
                              "version": data["corpus_version"], "text_hash": digest(paragraph["text"].encode())})
    return {"schema_version": "policy_registry_index_v1", "source_sha256": digest(encode(data)),
            "field_contract": "References point to complete rule paragraphs; absent conditions/actions are not invented.",
            "source_precedence": data["source_precedence"], "rules": rules}


def render(path: Path, doc: dict, data: dict, font_path: Path) -> None:
    from html import escape
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

    pdfmetrics.registerFont(TTFont("CanonicalTC", str(font_path), subfontIndex=0))
    body = ParagraphStyle("body", fontName="CanonicalTC", fontSize=11, leading=21, wordWrap="CJK", spaceAfter=12)
    heading = ParagraphStyle("heading", parent=body, fontSize=15, leading=24, spaceBefore=16, keepWithNext=True)
    meta = ParagraphStyle("meta", parent=body, fontSize=8, leading=12)
    marker_style = ParagraphStyle("section_marker", parent=meta, keepWithNext=True)
    for section in doc["sections"]:
        for paragraph in section["paragraphs"]:
            if any(ord(c) not in pdfmetrics.getFont("CanonicalTC").face.charToGlyph for c in paragraph["text"] if not c.isspace()):
                raise ValueError("Font lacks canonical glyphs")
    story = [Paragraph(escape(doc["title"]), heading), Paragraph(f"{data['corpus_version']} | NovaShop 合成企業語料 | 限定範圍", meta)]
    for section in doc["sections"]:
        story.extend([Paragraph(escape(section["title"]), heading), Paragraph(f"[NS:{section['section_key']}]", marker_style)])
        for paragraph in section["paragraphs"]:
            story.append(Paragraph(escape(paragraph["text"]), body))
        story.extend([Paragraph(f"[/NS:{section['section_key']}]", meta), Spacer(1, 8)])

    def footer(canvas, document):
        canvas.setFont("CanonicalTC", 8)
        canvas.drawString(45, 28, f"NovaShop | {doc['document_key']} | {data['corpus_version']} | p.{document.page}")

    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=48, rightMargin=48, topMargin=45,
                      bottomMargin=55, title=doc["title"], author="NovaShop Synthetic Corpus").build(
        story, onFirstPage=footer, onLaterPages=footer,
        canvasmaker=lambda *a, **kw: Canvas(*a, **{**kw, "invariant": 1}))


def locate_sections(pages: list[dict], doc: dict, version: str) -> list[dict]:
    """Page-local offsets survive cross-page sections; only exact footer is removed."""
    streams = []
    for page in pages:
        compact, offsets = compact_with_offsets(page["text"])
        footer = normalize_text(f"NovaShop | {doc['document_key']} | {version} | p.{page['page_number']}")
        if compact.count(footer) != 1:
            raise ValueError("Page identity mismatch")
        start = compact.index(footer)
        compact = compact[:start] + compact[start + len(footer):]
        offsets = offsets[:start] + offsets[start + len(footer):]
        streams.append((page, compact, offsets))
    joined = "".join(compact for _, compact, _ in streams)
    sections = []
    for section in doc["sections"]:
        begin, finish = f"[NS:{section['section_key']}]", f"[/NS:{section['section_key']}]"
        if joined.count(begin) != 1 or joined.count(finish) != 1:
            raise ValueError("Section marker mismatch")
        left, right = joined.index(begin) + len(begin), joined.index(finish)
        canonical = "\n\n".join(p["text"] for p in section["paragraphs"])
        if joined[left:right] != normalize_text(canonical):
            raise ValueError("Policy text mismatch")
        spans, cursor, pieces, body_offset = [], 0, [], 0
        for page, compact, offsets in streams:
            a, b = max(left - cursor, 0), min(right - cursor, len(compact))
            if a < b:
                start, end = offsets[a], offsets[b - 1] + 1
                piece = page["text"][start:end]
                # A footer inside this span would break the raw source-slice contract.
                if normalize_text(piece) != compact[a:b]:
                    raise ValueError("Non-contiguous body span")
                if pieces:
                    pieces.append("\n")
                    body_offset += 1
                spans.append({"page": page["page_number"], "start": start, "end": end,
                              "body_start": body_offset, "body_end": body_offset + len(piece)})
                pieces.append(piece)
                body_offset += len(piece)
            cursor += len(compact)
        body = "".join(pieces)
        if normalize_text(body) != normalize_text(canonical):
            raise ValueError("Extraction reconstruction mismatch")
        sections.append({"section_key": section["section_key"], "title": section["title"],
                         "category": section["category"], "authority_level": section["paragraphs"][0]["authority_level"],
                         "legacy_kb_ids": sorted({kb for p in section["paragraphs"] for kb in p["legacy_kb_ids"]}),
                         "rule_ids": [p["rule_id"] for p in section["paragraphs"]],
                         "text": body, "text_hash": digest(body.encode()), "canonical_hash": digest(canonical.encode()),
                         "normalized_hash": digest(normalize_text(body).encode()), "source_spans": spans,
                         "page_start": spans[0]["page"], "page_end": spans[-1]["page"]})
    return sections


def build(directory: Path, font_path: Path) -> dict:
    data = load_source()
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        documents = []
        for doc in data["documents"]:
            path = stage / doc["filename"]
            render(path, doc, data, font_path)
            pages = [p.__dict__ for p in extract_pdf(path.read_bytes())]
            documents.append({k: doc[k] for k in ("document_key", "filename", "title", "document_type")} | {
                "version": data["corpus_version"], "file_hash": digest(path.read_bytes()), "pages": pages,
                "sections": locate_sections(pages, doc, data["corpus_version"])})
        manifest = {"schema_version": "canonical_manifest_v2", "company": data["company"],
                    "version": data["corpus_version"], "source_hash": digest(SOURCE.read_bytes()),
                    "font_hash": digest(font_path.read_bytes()), "documents": [
                        {"document_key": d["document_key"], "filename": d["filename"], "file_hash": d["file_hash"],
                         "page_count": len(d["pages"]), "sections": [{k: s[k] for k in ("section_key", "page_start", "page_end", "canonical_hash", "normalized_hash")} for s in d["sections"]]}
                        for d in documents]}
        extraction = {"schema_version": "canonical_extraction_v2", "company": data["company"],
                      "version": data["corpus_version"], "source_hash": digest(SOURCE.read_bytes()),
                      "manifest_hash": digest(encode(manifest)), "documents": documents}
        outputs = {"manifest.json": manifest, "extraction.json": extraction, "policy-registry.json": registry(data),
                   "legacy-mapping.json": {"classification": data["legacy_classification"], "rules": registry(data)["rules"]}}
        # Fail before publishing anything if any frozen output differs.
        payloads = {doc["filename"]: (stage / doc["filename"]).read_bytes() for doc in documents}
        payloads.update({name: encode(value) for name, value in outputs.items()})
        for name, payload in payloads.items():
            if (directory / name).exists() and (directory / name).read_bytes() != payload:
                raise ValueError("Versioned output differs; choose a new version/directory")
        directory.mkdir(parents=True, exist_ok=True)
        for name, payload in payloads.items():
            if not (directory / name).exists():
                (directory / name).write_bytes(payload)
        return extraction


def chunk_outputs(extraction_bytes: bytes) -> dict:
    data = json.loads(extraction_bytes)
    if data["schema_version"] != "canonical_extraction_v2":
        raise ValueError("Expected canonical extraction artifact")
    chunks, lengths, coverage = [], [], []
    for doc in data["documents"]:
        for page in doc["pages"]:
            if digest(page["text"].encode()) != page["text_sha256"]:
                raise ValueError("Page hash mismatch")
        for section in doc["sections"]:
            text = section["text"]
            reconstructed = []
            for span in section["source_spans"]:
                page = doc["pages"][span["page"] - 1]
                piece = page["text"][span["start"]:span["end"]]
                if text[span["body_start"]:span["body_end"]] != piece:
                    raise ValueError("Source offsets mismatch")
                reconstructed.append(piece)
            if "\n".join(reconstructed) != text or digest(text.encode()) != section["text_hash"]:
                raise ValueError("Section provenance mismatch")
            if digest(normalize_text(text).encode()) != section["normalized_hash"]:
                raise ValueError("Normalized hash mismatch")
            lengths.append(len(normalize_text(text)))
            units = section_chunks(text, threshold=THRESHOLD, overlap_limit=120)
            for unit in units:
                used = [s for s in section["source_spans"] if s["body_end"] > unit["source_start"] and s["body_start"] < unit["source_end"]]
                chunks.append({**unit, "chunk_id": digest(f"{VERSION}|{doc['document_key']}|{doc['version']}|{section['section_key']}|{unit['core_start']}|{unit['content_sha256']}".encode()),
                               "document_key": doc["document_key"], "document_title": doc["title"], "document_type": doc["document_type"],
                               "version": doc["version"], "filename": doc["filename"], "pdf_hash": doc["file_hash"],
                               "section_key": section["section_key"], "section_title": section["title"],
                               "authority_level": section["authority_level"], "legacy_kb_ids": section["legacy_kb_ids"],
                               "rule_ids": section["rule_ids"], "page_start": used[0]["page"], "page_end": used[-1]["page"],
                               "section_hash": section["text_hash"], "source_spans": section["source_spans"]})
            coverage.append({"section_key": section["section_key"], "exact_core_coverage": True, "chunk_count": len(units)})
    return {"chunks.json": {"schema_version": "canonical_chunks_v2", "chunking_version": VERSION,
                            "company": data["company"], "version": data["version"], "extraction_hash": digest(extraction_bytes),
                            "documents": [{k: d[k] for k in ("document_key", "filename", "title", "document_type", "version", "file_hash")} for d in data["documents"]],
                            "chunks": chunks, "split_threshold": THRESHOLD, "overlap_limit": 120},
            "length-profile.json": {"lengths": lengths, "min": min(lengths), "median": percentile(lengths, .5), "p90": percentile(lengths, .9), "max": max(lengths),
                                    "decision": "Observed first-build range 112-924 characters across 12 sections. 1000 retains intact sections; larger future sections use complete paragraphs/sentences, not a chunk-count target."},
            "validation.json": {"sections": coverage, "all_core_spans_exact": True, "chunk_count": len(chunks)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--extraction", type=Path, help="Chunk only; never reread PDF or canonical source")
    args = parser.parse_args()
    if args.extraction:
        publish_outputs(chunk_outputs(args.extraction.read_bytes()), args.output / "chunking-v2")
    elif args.font:
        build(args.output, args.font)
    else:
        parser.error("Provide --font to build or --extraction to chunk")


if __name__ == "__main__":
    main()
