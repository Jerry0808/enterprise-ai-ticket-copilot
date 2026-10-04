"""Deterministic section-aware chunking; extraction.json is the ONLY input.

Stdlib only. Never imports the extractor, PDF readers, seed, models or services.
Core spans partition each exact extracted body; overlap is context, not coverage.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / "output" / "pdf" / "novashop" / "extraction.json"
CHUNKING_VERSION = "novashop_section_aware_v1"
SPLIT_THRESHOLD = 400
OVERLAP_LIMIT = 120
HASH = re.compile(r"[0-9a-f]{64}\Z")
SENTENCE_END = re.compile(r"(?:[。！？]+[”’」』\"')）]*|[.!?]+[”’\"')]*?(?=\s|$))")
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)*")


class ChunkingError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(f"Section chunking failed: {code}")


@dataclass(frozen=True)
class SectionInput:
    document: dict
    source: dict
    page: dict
    text: str


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_hash(text: str) -> str:
    return digest(text.encode("utf-8"))


def non_whitespace_length(text: str) -> int:
    return sum(not char.isspace() for char in text)


def normalized(text: str) -> str:
    return "".join(char for char in text if not char.isspace())


def require(condition: bool, code: str) -> None:
    if not condition:
        raise ChunkingError(code)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_json_key")
        result[key] = value
    return result


def validate_extraction(data: dict) -> list[SectionInput]:
    """Verify the Phase 3 snapshot internally without reopening any source."""
    try:
        require(data["schema_version"] == "novashop_pdf_extraction_v1" and data["company"] == "NovaShop", "input_schema_mismatch")
        require((data["document_count"], data["page_count"], data["section_count"]) == (6, 13, 30), "input_count_mismatch")
        require(all(type(data[key]) is int for key in ("document_count", "page_count", "section_count")), "input_count_mismatch")
        for key in ("manifest_sha256", "canonical_source_sha256", "spec_sha256"):
            require(bool(HASH.fullmatch(data[key])), "invalid_source_hash")
        require(len(data["documents"]) == 6, "input_count_mismatch")
        sections, document_keys, filenames, knowledge_ids = [], set(), set(), set()
        total_pages = 0
        for document in data["documents"]:
            require(document["document_key"] not in document_keys and document["filename"] not in filenames, "duplicate_document")
            document_keys.add(document["document_key"])
            filenames.add(document["filename"])
            require(document["version"] == data["corpus_version"] and bool(HASH.fullmatch(document["file_sha256"])), "document_source_mismatch")
            require(type(document["page_count"]) is int and len(document["pages"]) == document["page_count"], "input_page_mismatch")
            for key in ("document_key", "filename", "title", "document_type", "version"):
                require(isinstance(document[key], str) and bool(document[key].strip()), "invalid_document_metadata")
            require(Path(document["filename"]).name == document["filename"] and document["filename"].endswith(".pdf"), "invalid_document_metadata")
            total_pages += len(document["pages"])
            for number, page in enumerate(document["pages"], 1):
                require(type(page["page_number"]) is int and page["page_number"] == number, "input_page_mismatch")
                require(isinstance(page["text"], str) and bool(page["text"].strip()) and "\ufffd" not in page["text"] and "\x00" not in page["text"], "invalid_page_text")
                require(text_hash(page["text"]) == page["text_sha256"], "page_hash_mismatch")
            page_spans = {}
            for source in document["sections"]:
                knowledge_id = source["knowledge_id"]
                require(bool(re.fullmatch(r"KB-[A-Z]+-\d{3}", knowledge_id)) and knowledge_id not in knowledge_ids, "duplicate_or_invalid_knowledge_id")
                knowledge_ids.add(knowledge_id)
                for key in ("section_key", "title", "category", "applicability", "scope_note"):
                    require(isinstance(source[key], str) and bool(source[key].strip()), "invalid_section_metadata")
                require(source["section_key"] == knowledge_id.lower(), "invalid_section_metadata")
                require(source["applicability"] in {"core", "mixed_legacy_context", "legacy_evaluation_only", "internal_agent_only"}, "invalid_section_metadata")
                start_page, end_page = source["page_start"], source["page_end"]
                require(type(start_page) is int and type(end_page) is int and 1 <= start_page == end_page <= len(document["pages"]), "unsupported_section_page_range")
                page = document["pages"][start_page - 1]
                start, end = source["body_start_offset"], source["body_end_offset"]
                require(type(start) is int and type(end) is int and 0 <= start < end <= len(page["text"]), "invalid_source_offsets")
                spans = page_spans.setdefault(start_page, [])
                require(all(end <= prior_start or start >= prior_end for prior_start, prior_end in spans), "overlapping_section_sources")
                spans.append((start, end))
                body = page["text"][start:end]
                require(bool(body.strip()), "empty_section")
                require(text_hash(body) == source["extracted_body_sha256"] and text_hash(normalized(body)) == source["normalized_content_sha256"], "section_hash_mismatch")
                require(bool(HASH.fullmatch(source["canonical_content_sha256"])), "invalid_source_hash")
                sections.append(SectionInput(document, source, page, body))
        require(total_pages == 13 and len(sections) == 30, "input_count_mismatch")
        return sections
    except ChunkingError:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, IndexError):
        raise ChunkingError("invalid_extraction") from None


def percentile(values: list[int], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower, upper = math.floor(position), math.ceil(position)
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower), 2)


def paragraph_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for match in PARAGRAPH_BREAK.finditer(text):
        spans.append((start, match.end()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def sentence_spans(text: str) -> list[tuple[int, int, bool]]:
    """Punctuation boundaries, preserving closing quotes and all whitespace."""
    spans, start = [], 0
    for match in SENTENCE_END.finditer(text):
        end = match.end()
        while end < len(text) and text[end].isspace():
            end += 1
        if end > start:
            spans.append((start, end, True))
            start = end
    if start < len(text):
        spans.append((start, len(text), False))
    return spans


def core_spans(text: str, threshold: int = SPLIT_THRESHOLD) -> list[tuple[int, int]]:
    require(type(threshold) is int and threshold > 0, "invalid_chunking_config")
    require(bool(text.strip()), "empty_section")
    if non_whitespace_length(text) <= threshold:
        return [(0, len(text))]
    units = []
    for start, end in paragraph_spans(text):
        paragraph = text[start:end]
        if non_whitespace_length(paragraph) <= threshold:
            units.append((start, end))
        else:
            units.extend((start + left, start + right) for left, right, _ in sentence_spans(paragraph))
    result, current_start, current_end = [], 0, 0
    for start, end in units:
        if current_end > current_start and non_whitespace_length(text[current_start:end]) > threshold:
            result.append((current_start, current_end))
            current_start = start
        current_end = end
    if current_end > current_start:
        result.append((current_start, current_end))
    return result


def section_chunks(text: str, threshold: int = SPLIT_THRESHOLD, overlap_limit: int = OVERLAP_LIMIT) -> list[dict]:
    require(type(overlap_limit) is int and overlap_limit >= 0, "invalid_chunking_config")
    cores = core_spans(text, threshold)
    sentences = sentence_spans(text)
    result = []
    for index, (start, end) in enumerate(cores):
        context_start = start
        if len(cores) > 1 and index > 0:
            candidates = [(left, right) for left, right, complete in sentences if complete and right <= start]
            for left, right in reversed(candidates):
                if right != context_start or non_whitespace_length(text[left:start]) > overlap_limit:
                    break
                context_start = left
        result.append({"section_chunk_index": index, "split_section": len(cores) > 1,
                       "source_start": context_start, "source_end": end, "core_start": start, "core_end": end,
                       "content": text[context_start:end], "content_sha256": text_hash(text[context_start:end]),
                       "core_sha256": text_hash(text[start:end]), "core_length": non_whitespace_length(text[start:end]),
                       "content_length": non_whitespace_length(text[context_start:end]),
                       "oversize_atomic_unit": non_whitespace_length(text[start:end]) > threshold})
    validate_core_coverage(text, result)
    return result


def validate_core_coverage(text: str, chunks: list[dict]) -> None:
    cursor, reconstructed = 0, []
    for index, chunk in enumerate(chunks):
        start, end = chunk["core_start"], chunk["core_end"]
        require(start == cursor and start < end <= len(text), "core_coverage_gap_or_overlap")
        require(0 <= chunk["source_start"] <= start and chunk["source_end"] == end, "invalid_chunk_offsets")
        require(chunk["content"] == text[chunk["source_start"]:end], "chunk_text_mismatch")
        require(chunk["content_sha256"] == text_hash(chunk["content"]) and chunk["core_sha256"] == text_hash(text[start:end]), "chunk_hash_mismatch")
        require(chunk["section_chunk_index"] == index, "chunk_order_mismatch")
        reconstructed.append(text[start:end])
        cursor = end
    require(cursor == len(text) and "".join(reconstructed) == text, "core_coverage_incomplete")


def length_profile(sections: list[SectionInput]) -> dict:
    rows = [{"document_key": section.document["document_key"], "knowledge_id": section.source["knowledge_id"],
             "raw_characters": len(section.text), "non_whitespace_characters": non_whitespace_length(section.text),
             "cjk_characters": sum("\u4e00" <= char <= "\u9fff" for char in section.text),
             "paragraph_count": len(paragraph_spans(section.text)),
             "complete_sentence_count": sum(complete for _, _, complete in sentence_spans(section.text))} for section in sections]
    values = [row["non_whitespace_characters"] for row in rows]
    return {"section_count": len(rows), "length_unit": "unicode_non_whitespace_characters",
            "min": min(values), "median": percentile(values, 0.5), "p90": percentile(values, 0.9),
            "p95": percentile(values, 0.95), "max": max(values), "total": sum(values),
            "distribution": {"up_to_200": sum(value <= 200 for value in values),
                             "201_to_400": sum(200 < value <= 400 for value in values),
                             "over_400": sum(value > 400 for value in values)}, "sections": rows}


def build_outputs(input_bytes: bytes) -> dict[str, dict]:
    try:
        data = json.loads(input_bytes.decode("utf-8"), object_pairs_hook=unique_object)
        sections = validate_extraction(data)
    except ChunkingError:
        raise
    except (ValueError, UnicodeError):
        raise ChunkingError("invalid_extraction_json") from None
    profile = length_profile(sections)
    input_hash = digest(input_bytes)
    chunks, coverage = [], []
    for section in sections:
        units = section_chunks(section.text)
        document, source = section.document, section.source
        for unit in units:
            identity = f"{CHUNKING_VERSION}|{input_hash}|{document['document_key']}|{document['version']}|{source['knowledge_id']}|{unit['source_start']}:{unit['source_end']}|{unit['core_start']}:{unit['core_end']}|{unit['content_sha256']}"
            chunks.append({**unit, "chunk_id": text_hash(identity), "chunking_version": CHUNKING_VERSION,
                           "company": data["company"], "document_key": document["document_key"], "document_title": document["title"],
                           "document_type": document["document_type"], "filename": document["filename"], "version": document["version"],
                           "pdf_sha256": document["file_sha256"], "source_page_sha256": section.page["text_sha256"],
                           "knowledge_id": source["knowledge_id"], "section_key": source["section_key"], "section_title": source["title"],
                           "category": source["category"], "page_start": source["page_start"], "page_end": source["page_end"],
                           "source_page_start_offset": source["body_start_offset"] + unit["source_start"],
                           "source_page_end_offset": source["body_start_offset"] + unit["source_end"],
                           "core_page_start_offset": source["body_start_offset"] + unit["core_start"],
                           "core_page_end_offset": source["body_start_offset"] + unit["core_end"],
                           "canonical_content_sha256": source["canonical_content_sha256"],
                           "section_body_sha256": source["extracted_body_sha256"], "normalized_content_sha256": source["normalized_content_sha256"],
                           "applicability": source["applicability"], "scope_note": source["scope_note"]})
        coverage.append({"knowledge_id": source["knowledge_id"], "chunk_count": len(units), "source_raw_characters": len(section.text),
                         "covered_core_characters": sum(unit["core_end"] - unit["core_start"] for unit in units),
                         "source_sha256": text_hash(section.text),
                         "reconstructed_core_sha256": text_hash("".join(section.text[unit["core_start"]:unit["core_end"]] for unit in units)),
                         "exact_text_preserved": True})
    root = {"chunking_version": CHUNKING_VERSION, "extraction_sha256": input_hash}
    output = {**root, "schema_version": "novashop_section_chunks_v1", "company": data["company"],
              "corpus_version": data["corpus_version"], "source_extraction_schema": data["schema_version"],
              "manifest_sha256": data["manifest_sha256"], "canonical_source_sha256": data["canonical_source_sha256"], "spec_sha256": data["spec_sha256"],
              "configuration": {"split_threshold": SPLIT_THRESHOLD, "core_target": SPLIT_THRESHOLD, "overlap_limit": OVERLAP_LIMIT,
                                "length_unit": "unicode_non_whitespace_characters", "cross_section_merge": False},
              "document_count": 6, "page_count": 13, "section_count": 30, "chunk_count": len(chunks), "chunks": chunks}
    validation = {**root, "validated_sections": len(coverage), "split_sections": sum(item["chunk_count"] > 1 for item in coverage),
                  "chunk_count": len(chunks), "overlap_chunks": sum(chunk["source_start"] < chunk["core_start"] for chunk in chunks),
                  "oversize_atomic_units": sum(chunk["oversize_atomic_unit"] for chunk in chunks),
                  "all_core_spans_exact": True, "all_chunk_text_is_source_slice": True, "sections": coverage}
    return {"chunks.json": output, "length-profile.json": {**root, **profile}, "validation.json": validation}


def encode(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def publish_outputs(outputs: dict[str, dict], directory: Path) -> None:
    payloads = {filename: encode(value) for filename, value in outputs.items()}
    for filename, payload in payloads.items():
        path = directory / filename
        require(not path.exists() or path.read_bytes() == payload, "existing_output_differs")
    directory.mkdir(parents=True, exist_ok=True)
    for filename, payload in payloads.items():
        path = directory / filename
        if path.exists():
            require(path.read_bytes() == payload, "existing_output_differs")
            continue
        with tempfile.TemporaryDirectory(dir=directory) as temporary:
            staging = Path(temporary) / filename
            staging.write_bytes(payload)
            try:
                os.link(staging, path)
            except FileExistsError:
                require(path.read_bytes() == payload, "existing_output_differs")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, help="Default: input directory / chunking-v1")
    args = parser.parse_args()
    try:
        outputs = build_outputs(args.input.read_bytes())
        publish_outputs(outputs, args.output_dir or args.input.parent / "chunking-v1")
    except ChunkingError as error:
        print(f"NovaShop chunking: FAILED; error_type={error.code}")
        return 1
    except Exception:
        print("NovaShop chunking: FAILED; error_type=chunking_tool_error")
        return 1
    print(f"NovaShop chunking: PASS; sections=30; chunks={outputs['chunks.json']['chunk_count']}; core_coverage=exact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
