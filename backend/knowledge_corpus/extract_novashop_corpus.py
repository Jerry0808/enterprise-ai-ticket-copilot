"""Offline, fail-closed text extraction for the verified NovaShop PDF corpus.

No OCR, chunking, application imports, database access or provider calls.
pypdf is loaded only when extracting; use the separate document-tooling Python.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import importlib.metadata
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile

if __package__:
    from . import build_novashop_corpus as corpus
else:
    import build_novashop_corpus as corpus


SCHEMA_VERSION = "novashop_pdf_extraction_v1"
EXPECTED_PAGE_COUNT = 13
SECTION_MARKER = re.compile(r"\[KB-[A-Z]+-\d{3}\]")


class PdfExtractionError(ValueError):
    """Stable diagnostics without PDF text, absolute paths or exception dumps."""

    def __init__(self, code: str, page_number: int | None = None):
        self.code = code
        self.page_number = page_number
        super().__init__(f"PDF extraction failed: {code}")


@dataclass(frozen=True)
class PageText:
    page_number: int
    text: str
    text_sha256: str


@dataclass(frozen=True)
class SectionSource:
    knowledge_id: str
    section_key: str
    title: str
    category: str
    page_start: int
    page_end: int
    body_start_offset: int
    body_end_offset: int
    canonical_content_sha256: str
    extracted_body_sha256: str
    normalized_content_sha256: str
    applicability: str
    scope_note: str


@dataclass(frozen=True)
class DocumentText:
    document_key: str
    filename: str
    title: str
    document_type: str
    version: str
    file_sha256: str
    page_count: int
    pages: tuple[PageText, ...]
    sections: tuple[SectionSource, ...]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_hash(text: str) -> str:
    return sha256(text.encode("utf-8"))


def compact_with_offsets(text: str) -> tuple[str, list[int]]:
    """Ignore only whitespace for verification, retaining raw text offsets."""
    offsets = [index for index, char in enumerate(text) if not char.isspace()]
    return "".join(text[index] for index in offsets), offsets


def extract_pdf(pdf_bytes: bytes) -> tuple[PageText, ...]:
    """Reject encrypted, empty, broken and textless PDFs; never try OCR/repair."""
    if not pdf_bytes:
        raise PdfExtractionError("empty_pdf")
    if not pdf_bytes.startswith(b"%PDF-") or not pdf_bytes.rstrip().endswith(b"%%EOF"):
        raise PdfExtractionError("invalid_pdf_structure")
    from pypdf import PdfReader
    try:
        reader = PdfReader(BytesIO(pdf_bytes), strict=True)
        if reader.is_encrypted:
            raise PdfExtractionError("encrypted_pdf")
        if not reader.pages:
            raise PdfExtractionError("zero_page_pdf")
        pages = []
        for number, page in enumerate(reader.pages, 1):
            try:
                text = page.extract_text(extraction_mode="plain")
            except Exception:
                raise PdfExtractionError("page_extraction_failed", number) from None
            if not isinstance(text, str) or not text.strip():
                raise PdfExtractionError("empty_or_unextractable_page", number)
            if "\ufffd" in text or "\x00" in text:
                raise PdfExtractionError("invalid_extracted_characters", number)
            pages.append(PageText(number, text, text_hash(text)))
        return tuple(pages)
    except PdfExtractionError:
        raise
    except Exception:
        raise PdfExtractionError("invalid_pdf_structure") from None


def verify_sections(pages: tuple[PageText, ...], document: dict, record: dict, version: str) -> tuple[SectionSource, ...]:
    expected = {section["id"]: section for section in document["sections"]}
    recorded = {section["knowledge_id"]: section for section in record["sections"]}
    found = {}
    for page in pages:
        compact, offsets = compact_with_offsets(page.text)
        footer = corpus.normalize_text(f"NovaShop | {document['document_key']} | {version} p. {page.page_number}")
        if compact.count(footer) != 1:
            raise PdfExtractionError("page_identity_mismatch", page.page_number)
        markers = list(SECTION_MARKER.finditer(compact))
        if not markers:
            raise PdfExtractionError("page_has_no_canonical_section", page.page_number)
        for index, marker in enumerate(markers):
            knowledge_id = marker.group()[1:-1]
            if knowledge_id not in expected or knowledge_id in found:
                raise PdfExtractionError("unexpected_or_duplicate_section", page.page_number)
            section = expected[knowledge_id]
            scope = "核心客服規則" if section["applicability"] == "core" else "適用範圍提醒 / 歷史相容"
            prefix = corpus.normalize_text(f"[{knowledge_id}] {section['title']} Section: {section['section_key']} | Category: {section['category']} {scope}：{section['note']}")
            end = markers[index + 1].start() if index + 1 < len(markers) else len(compact)
            # ReportLab may draw a footer before or after the page body. Preserve
            # all page text; exclude only an exact trailing footer from body QA.
            if compact[:end].endswith(footer):
                end -= len(footer)
            segment = compact[marker.start():end]
            if not segment.startswith(prefix):
                raise PdfExtractionError("section_metadata_mismatch", page.page_number)
            body_start = marker.start() + len(prefix)
            normalized_body = compact[body_start:end]
            if normalized_body != corpus.normalize_text(section["content"]):
                raise PdfExtractionError("policy_text_mismatch", page.page_number)
            source = recorded[knowledge_id]
            if source["page_start"] != page.page_number or source["page_end"] != page.page_number:
                raise PdfExtractionError("section_page_mismatch", page.page_number)
            start_offset, end_offset = offsets[body_start], offsets[end - 1] + 1
            found[knowledge_id] = SectionSource(
                knowledge_id, section["section_key"], section["title"], section["category"],
                page.page_number, page.page_number, start_offset, end_offset,
                text_hash(section["content"]), text_hash(page.text[start_offset:end_offset]),
                text_hash(normalized_body), section["applicability"], section["note"],
            )
    if set(found) != set(expected):
        raise PdfExtractionError("missing_canonical_section")
    return tuple(found[section["id"]] for section in document["sections"])


def validate_manifest(manifest: dict) -> list[dict]:
    """Anchor the snapshot to current literal sources, not manifest text alone."""
    spec = corpus.load_spec()
    documents = corpus.map_documents(corpus.load_canonical_articles(), spec)
    for key in ("company", "corpus_version", "effective_date", "status"):
        if manifest.get(key) != spec[key]:
            raise PdfExtractionError("manifest_identity_mismatch")
    if manifest.get("source") != "backend/seed_knowledge.py" or manifest.get("source_file_hash") != sha256(corpus.SEED_PATH.read_bytes()) or manifest.get("spec_hash") != sha256(corpus.SPEC_PATH.read_bytes()):
        raise PdfExtractionError("canonical_source_hash_mismatch")
    records = manifest.get("documents")
    if not isinstance(records, list) or len(records) != 6:
        raise PdfExtractionError("document_count_mismatch")
    page_count = 0
    for document, record in zip(documents, records):
        for key in ("document_key", "filename", "title", "document_type"):
            if record[key] != document[key]:
                raise PdfExtractionError("document_metadata_mismatch")
        if type(record["page_count"]) is not int or record["page_count"] < 1:
            raise PdfExtractionError("page_count_mismatch")
        page_count += record["page_count"]
        if len(record["sections"]) != len(document["sections"]):
            raise PdfExtractionError("section_count_mismatch")
        for section, source in zip(document["sections"], record["sections"]):
            required = {"knowledge_id": section["id"], "section_key": section["section_key"],
                        "title": section["title"], "category": section["category"], "content": section["content"],
                        "content_hash": text_hash(section["content"]), "applicability": section["applicability"], "scope_note": section["note"]}
            if any(source[key] != value for key, value in required.items()):
                raise PdfExtractionError("canonical_section_mismatch")
            if any(type(source[key]) is not int for key in ("page_start", "page_end")):
                raise PdfExtractionError("section_page_mismatch")
    if page_count != EXPECTED_PAGE_COUNT:
        raise PdfExtractionError("page_count_mismatch")
    return documents


def extract_corpus(directory: Path) -> dict:
    """Validate every document before returning any corpus output."""
    directory = directory.resolve()
    try:
        manifest_bytes = (directory / "manifest.json").read_bytes()
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        documents = validate_manifest(manifest)
        results = []
        for document, record in zip(documents, manifest["documents"]):
            path = directory / document["filename"]
            if path.resolve().parent != directory:
                raise PdfExtractionError("source_path_outside_corpus")
            pdf_bytes = path.read_bytes()
            if sha256(pdf_bytes) != record["file_hash"]:
                raise PdfExtractionError("pdf_source_hash_mismatch")
            pages = extract_pdf(pdf_bytes)
            if len(pages) != record["page_count"]:
                raise PdfExtractionError("page_count_mismatch")
            sections = verify_sections(pages, document, record, manifest["corpus_version"])
            results.append(DocumentText(document["document_key"], document["filename"], document["title"],
                                        document["document_type"], manifest["corpus_version"], sha256(pdf_bytes),
                                        len(pages), pages, sections))
        if sum(len(document.pages) for document in results) != 13 or sum(len(document.sections) for document in results) != 30:
            raise PdfExtractionError("corpus_totals_mismatch")
        return {"schema_version": SCHEMA_VERSION, "company": manifest["company"],
                "corpus_version": manifest["corpus_version"], "manifest_sha256": sha256(manifest_bytes),
                "canonical_source_sha256": manifest["source_file_hash"], "spec_sha256": manifest["spec_hash"],
                "extractor": {"library": "pypdf", "version": importlib.metadata.version("pypdf"), "mode": "plain", "strict": True},
                "document_count": 6, "page_count": 13, "section_count": 30,
                "documents": [asdict(document) for document in results]}
    except PdfExtractionError:
        raise
    except OSError:
        raise PdfExtractionError("source_read_failed") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise PdfExtractionError("manifest_invalid") from None


def encode_result(result: dict) -> bytes:
    return (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def publish_result(result: dict, output: Path) -> None:
    """Atomic first publication; identical reruns do not touch an existing file."""
    payload = encode_result(result)
    if output.exists():
        if output.read_bytes() != payload:
            raise PdfExtractionError("existing_output_differs")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        staging = Path(directory) / "extraction.json"
        staging.write_bytes(payload)
        # Link publishes atomically without overwriting a concurrent creator.
        try:
            os.link(staging, output)
        except FileExistsError:
            if output.read_bytes() != payload:
                raise PdfExtractionError("existing_output_differs") from None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-dir", type=Path, default=corpus.DEFAULT_OUTPUT)
    parser.add_argument("--output", type=Path, help="Default: corpus-dir/extraction.json")
    args = parser.parse_args()
    try:
        result = extract_corpus(args.corpus_dir)
        publish_result(result, args.output or args.corpus_dir / "extraction.json")
    except PdfExtractionError as error:
        print(f"NovaShop extraction: FAILED; error_type={error.code}; page={error.page_number}")
        return 1
    except Exception:
        print("NovaShop extraction: FAILED; error_type=extraction_tool_error")
        return 1
    print("NovaShop extraction: PASS; documents=6; pages=13; canonical_sections=30; policy_text_mismatch=false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
