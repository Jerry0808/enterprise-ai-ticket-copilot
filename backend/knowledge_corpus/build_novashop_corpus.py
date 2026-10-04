"""Offline PDF corpus tooling. Never imports application, database or AI modules.

Reads canonical literal KnowledgeEntry definitions through AST, not execution.
Requires reportlab/pypdf in a document-tooling Python, not the backend runtime.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata
import json
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = Path(__file__).with_name("novashop") / "corpus_spec.json"
SEED_PATH = ROOT / "backend" / "seed_knowledge.py"
DEFAULT_OUTPUT = ROOT / "output" / "pdf" / "novashop"
GENERATOR_VERSION = "1"


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_canonical_articles(path: Path = SEED_PATH) -> list[dict[str, str]]:
    """Parse only the seed assignment. No eval/import/database side effects."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assignments = [node for node in tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "knowledge_items"
                           for target in node.targets)]
    if len(assignments) != 1 or not isinstance(assignments[0].value, ast.List):
        raise ValueError("Expected one literal knowledge_items list")
    articles = []
    for node in assignments[0].value.elts:
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "KnowledgeEntry" or node.args:
            raise ValueError("Unsupported canonical seed expression")
        values = {keyword.arg: ast.literal_eval(keyword.value) for keyword in node.keywords}
        if set(values) != {"id", "title", "category", "content"} or not all(isinstance(value, str) and value.strip() for value in values.values()):
            raise ValueError("Invalid canonical article")
        articles.append(values)
    if len(articles) != 30 or len({article["id"] for article in articles}) != 30:
        raise ValueError("Expected 30 unique canonical articles")
    return articles


def load_spec() -> dict:
    return json.loads(SPEC_PATH.read_text(encoding="utf-8"))


def map_documents(articles: list[dict[str, str]], spec: dict) -> list[dict]:
    overrides = spec["compatibility_overrides"]
    ids = {article["id"] for article in articles}
    if not set(overrides).issubset(ids):
        raise ValueError("Compatibility override references unknown knowledge")
    documents = []
    assigned = []
    for document in spec["documents"]:
        filename = document["filename"]
        if Path(filename).name != filename or not filename.endswith(".pdf"):
            raise ValueError("Corpus filename must be a plain PDF filename")
        sections = []
        for article in articles:
            if any(article["id"].startswith(prefix) for prefix in document["kb_prefixes"]):
                sections.append({**article, "section_key": article["id"].lower(),
                                 **overrides.get(article["id"], {"applicability": "core", "note": "保留既有政策；並非即時業務查詢結果。"})})
                assigned.append(article["id"])
        if not sections:
            raise ValueError("Document has no canonical sections")
        documents.append({**document, "sections": sections})
    if sorted(assigned) != sorted(ids) or len({doc["filename"] for doc in documents}) != 6 or len({doc["document_key"] for doc in documents}) != 6:
        raise ValueError("Each canonical article must map exactly once to six documents")
    return documents


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text)


def render_document(path: Path, document: dict, spec: dict, font_path: Path) -> None:
    from html import escape
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, KeepTogether

    font = "NovaShopTC"
    pdfmetrics.registerFont(TTFont(font, str(font_path), subfontIndex=0))
    # Fail before creating PDFs if the supplied font cannot encode source text.
    characters = "".join(section["content"] + section["title"] + section["note"] for section in document["sections"])
    if any(ord(character) not in pdfmetrics.getFont(font).face.charToGlyph for character in characters if not character.isspace()):
        raise ValueError("Font does not cover canonical corpus characters")
    body = ParagraphStyle("body", fontName=font, fontSize=10.5, leading=19,
                          wordWrap="CJK", textColor=colors.HexColor("#253447"), alignment=TA_LEFT)
    title = ParagraphStyle("title", parent=body, fontSize=20, leading=28, spaceAfter=12)
    heading = ParagraphStyle("heading", parent=body, fontSize=13, leading=21, spaceAfter=8)
    meta = ParagraphStyle("meta", parent=body, fontSize=8.5, leading=15, textColor=colors.HexColor("#5C6B7C"))
    story = [Paragraph(escape(document["title"]), title),
             Paragraph(f"版本 {spec['corpus_version']} · 合成展示參考文件 · 非真實企業核准政策", meta),
             Spacer(1, 10),
             Paragraph("供客服人工核對政策與條件。正文逐字沿用既有知識種子；不代表系統已執行查詢、退款、調查或轉交。歷史相容段落必須確認適用範圍，不可據此宣稱未證實的產品能力。", meta),
             Spacer(1, 18)]
    for section in document["sections"]:
        scope = "核心客服規則" if section["applicability"] == "core" else "適用範圍提醒 / 歷史相容"
        story.append(KeepTogether([
            Paragraph(escape(f"[{section['id']}] {section['title']}"), heading),
            Paragraph(escape(f"Section: {section['section_key']} | Category: {section['category']}"), meta),
            Paragraph(escape(f"{scope}：{section['note']}"), meta),
            Spacer(1, 8), Paragraph(escape(section["content"]), body), Spacer(1, 22),
        ]))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#DDE3E9"))
        canvas.line(48, 46, A4[0] - 48, 46)
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.HexColor("#5C6B7C"))
        canvas.drawString(48, 31, f"NovaShop | {document['document_key']} | {spec['corpus_version']}")
        canvas.drawRightString(A4[0] - 48, 31, f"p. {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=48, rightMargin=48,
                            topMargin=48, bottomMargin=65, title=document["title"],
                            author="NovaShop Synthetic Corpus", pageCompression=1)
    doc.build(story, onFirstPage=footer, onLaterPages=footer,
              canvasmaker=lambda *args, **kwargs: Canvas(*args, **{**kwargs, "invariant": 1}))


def verify_pdf(path: Path, document: dict) -> list[dict]:
    from pypdf import PdfReader
    reader = PdfReader(path)
    pages = [normalize_text(page.extract_text() or "") for page in reader.pages]
    mapped = []
    for section in document["sections"]:
        marker = f"[{section['id']}]"
        matches = [index for index, text in enumerate(pages, start=1) if marker in text]
        if len(matches) != 1:
            raise ValueError("Section marker must occur on exactly one page")
        page_number = matches[0]
        if normalize_text(section["content"]) not in pages[page_number - 1]:
            raise ValueError("Canonical policy is not preserved on its recorded page")
        mapped.append({"knowledge_id": section["id"], "section_key": section["section_key"],
                       "title": section["title"], "category": section["category"],
                       "page_start": page_number, "page_end": page_number,
                       "content": section["content"], "content_hash": digest(section["content"].encode("utf-8")),
                       "applicability": section["applicability"], "scope_note": section["note"]})
    return mapped


def build_corpus(output: Path, font_path: Path) -> dict:
    spec = load_spec()
    documents = map_documents(load_canonical_articles(), spec)
    output.mkdir(parents=True, exist_ok=True)
    # Stage and verify all documents before publishing any generated output.
    with tempfile.TemporaryDirectory() as temporary:
        staging = Path(temporary)
        records = []
        for document in documents:
            pdf_path = staging / document["filename"]
            render_document(pdf_path, document, spec, font_path)
            sections = verify_pdf(pdf_path, document)
            from pypdf import PdfReader
            records.append({key: document[key] for key in ("document_key", "filename", "title", "document_type")}
                           | {"page_count": len(PdfReader(pdf_path).pages), "file_hash": digest(pdf_path.read_bytes()), "sections": sections})
        manifest = {"company": spec["company"], "corpus_version": spec["corpus_version"],
                    "effective_date": spec["effective_date"], "status": spec["status"],
                    "generator_version": GENERATOR_VERSION,
                    "tool_versions": {name: importlib.metadata.version(name) for name in ("reportlab", "pypdf")},
                    "source": "backend/seed_knowledge.py", "source_file_hash": digest(SEED_PATH.read_bytes()),
                    "spec_hash": digest(SPEC_PATH.read_bytes()), "font_hash": digest(font_path.read_bytes()),
                    "documents": records}
        (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # Refuse to overwrite edited outputs. Rebuilds of unchanged files are safe.
        previous_path = output / "manifest.json"
        if previous_path.exists():
            previous = json.loads(previous_path.read_text(encoding="utf-8"))
            if previous["corpus_version"] != spec["corpus_version"]:
                raise ValueError("New corpus version requires a new output directory")
            for key in ("company", "effective_date", "status", "source_file_hash", "spec_hash", "font_hash", "generator_version", "tool_versions"):
                if previous.get(key) != manifest[key]:
                    raise ValueError("Changed build inputs require a new corpus version and output directory")
            previous_hashes = {doc["filename"]: doc["file_hash"] for doc in previous["documents"]}
        else:
            previous_hashes = {}
        for document in records:
            existing = output / document["filename"]
            if existing.exists() and digest(existing.read_bytes()) != previous_hashes.get(existing.name):
                raise ValueError("Existing PDF is unowned or edited; choose a new output directory")
            if existing.exists() and document["file_hash"] != previous_hashes[existing.name]:
                raise ValueError("Changed PDF requires a new corpus version and output directory")
        for filename in [doc["filename"] for doc in records] + ["manifest.json"]:
            source = staging / filename
            target = output / filename
            if not target.exists() or target.read_bytes() != source.read_bytes():
                target.write_bytes(source.read_bytes())
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, required=True, help="Local Chinese TrueType font or collection; never downloaded")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = build_corpus(args.output_dir, args.font)
    print(f"NovaShop corpus: {len(result['documents'])} PDFs; 30 canonical sections; extraction verified")
    for document in result["documents"]:
        print(f"{document['filename']}: {document['page_count']} pages; {len(document['sections'])} sections")


if __name__ == "__main__":
    main()
