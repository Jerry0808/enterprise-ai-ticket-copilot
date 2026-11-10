"""PostgreSQL exact cosine retrieval; never reads KnowledgeEntry or vector caches."""
import json
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlmodel import Session, select

from document_rag_models import (
    DocumentRetrievalRun, KnowledgeChunk, KnowledgeDocument, TicketKnowledgeChunk,
)
from models import Ticket
from services.document_corpus_service import sha256, MODEL, DIMENSION
from services.embedding_validation import validate_embedding_vector
from services.operation_logging import observe_operation
from services.ticket_ai_workflow_service import (
    ResolvedTicketAiConflict, TicketNotFoundError, redact_ticket_for_external_ai,
)


CONFIG = {"method": "pgvector_exact_cosine", "top_k": 5, "max_per_document": 2,
          "model": MODEL, "dimension": DIMENSION, "task_type": "RETRIEVAL_QUERY"}


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    document_id: str
    document_title: str
    version: str
    section: str
    page_start: int
    page_end: int
    source_type: str
    similarity: float
    source_label: str
    content: str


@dataclass(frozen=True)
class DocumentRetrievalBatch:
    results: list[RetrievedChunk]
    corpus_fingerprint: str
    query_input_hash: str

    def __len__(self):
        return len(self.results)


def query_embedding(outbound):
    from dotenv import load_dotenv
    from google import genai
    from google.genai import types
    from pathlib import Path
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    client = genai.Client(http_options=types.HttpOptions(timeout=60000,
        retry_options=types.HttpRetryOptions(attempts=1)))
    response = client.models.embed_content(model=MODEL, contents=outbound,
        config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY", output_dimensionality=DIMENSION))
    if not response.embeddings or len(response.embeddings) != 1:
        raise ValueError("Incomplete query embedding")
    return validate_embedding_vector(response.embeddings[0].values)


@observe_operation("retrieval")
def retrieve_document_chunks(*, engine, ticket, embed_query=query_embedding):
    if engine.dialect.name != "postgresql":
        raise ValueError("Document retrieval requires real PostgreSQL/pgvector")
    protected = redact_ticket_for_external_ai(ticket=ticket)
    outbound = f"Subject: {protected.redacted_subject}\nDescription: {protected.redacted_description}"
    vector = validate_embedding_vector(embed_query(outbound))
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT c.id, c.document_id, c.content_hash, c.embedding_input_hash, d.file_hash, d.version, "
            "d.title, d.document_type, c.section_title, c.page_start, c.page_end, c.content, "
            "1 - (c.embedding <=> CAST(:vector AS vector(3072))) AS similarity "
            "FROM knowledge_chunk c JOIN knowledge_document d ON d.id=c.document_id "
            "WHERE d.is_active AND c.embedding IS NOT NULL AND c.provenance IS NOT NULL "
            "AND c.embedding_input_hash IS NOT NULL "
            "ORDER BY c.embedding <=> CAST(:vector AS vector(3072)), "
            "CASE d.document_type WHEN 'policy' THEN 0 WHEN 'sop' THEN 1 ELSE 2 END, c.id"),
            {"vector": json.dumps(vector, allow_nan=False)}).mappings().all()
    if not rows:
        raise ValueError("No active canonical document corpus")
    fingerprint = sha256(json.dumps([
        [str(r["id"]), r["content_hash"], r["embedding_input_hash"], r["file_hash"], r["version"]]
        for r in sorted(rows, key=lambda r: str(r["id"]))], separators=(",", ":")).encode())
    selected, counts = [], {}
    for row in rows:
        doc = row["document_id"]
        if counts.get(doc, 0) >= CONFIG["max_per_document"]:
            continue
        counts[doc] = counts.get(doc, 0) + 1
        selected.append(RetrievedChunk(str(row["id"]), str(doc), row["title"], row["version"],
            row["section_title"], row["page_start"], row["page_end"], row["document_type"],
            float(row["similarity"]), f"S{len(selected)+1}", row["content"]))
        if len(selected) == CONFIG["top_k"]:
            break
    return DocumentRetrievalBatch(selected, fingerprint, sha256(outbound.encode()))


def persist_retrieval(engine, ticket_id, results, fingerprint, query_hash):
    with Session(engine) as session, session.begin():
        ticket = session.exec(select(Ticket).where(Ticket.id == ticket_id).with_for_update()).first()
        if not ticket:
            raise TicketNotFoundError(ticket_id)
        if ticket.status.lower() == "resolved":
            raise ResolvedTicketAiConflict("Resolved ticket cannot receive AI evidence")
        run = DocumentRetrievalRun(ticket_id=ticket_id, retrieval_config=CONFIG.copy(),
            corpus_fingerprint=fingerprint, query_input_hash=query_hash)
        session.add(run)
        session.flush()
        for rank, result in enumerate(results, 1):
            chunk = session.get(KnowledgeChunk, UUID(result.chunk_id))
            document = session.get(KnowledgeDocument, chunk.document_id) if chunk else None
            if (not chunk or not document or chunk.content != result.content
                    or str(chunk.document_id) != result.document_id
                    or (document.title, document.version, document.document_type,
                        chunk.section_title, chunk.page_start, chunk.page_end) !=
                       (result.document_title, result.version, result.source_type,
                        result.section, result.page_start, result.page_end)):
                raise ValueError("Retrieved evidence changed before persistence")
            session.add(TicketKnowledgeChunk(retrieval_run_id=run.id, chunk_id=chunk.id,
                rank=rank, similarity=result.similarity, source_label=f"S{rank}"))
        run_id = run.id
    return run_id


def sources_for_run(session, run_id):
    # Display/prompt evidence never needs the expensive 3072-D embedding column.
    rows = session.exec(select(KnowledgeChunk.id, KnowledgeDocument.id,
        KnowledgeDocument.title, KnowledgeDocument.version, KnowledgeChunk.section_title,
        KnowledgeChunk.page_start, KnowledgeChunk.page_end, KnowledgeDocument.document_type,
        TicketKnowledgeChunk.similarity, TicketKnowledgeChunk.source_label, KnowledgeChunk.content)
        .select_from(TicketKnowledgeChunk)
        .join(KnowledgeChunk, KnowledgeChunk.id == TicketKnowledgeChunk.chunk_id)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(TicketKnowledgeChunk.retrieval_run_id == run_id).order_by(TicketKnowledgeChunk.rank)).all()
    return [RetrievedChunk(str(chunk_id), str(document_id), title, version, section,
        start, end, source_type, similarity, label, content)
        for chunk_id, document_id, title, version, section, start, end, source_type, similarity, label, content in rows]
