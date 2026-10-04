"""Canonical artifact persistence. No PDF parsing or legacy knowledge ingestion."""
import hashlib
import json
import re
from uuid import NAMESPACE_URL, uuid5

from sqlmodel import Session, select

from document_rag_models import KnowledgeChunk, KnowledgeDocument, utc_now
from services.document_ai_safety_service import prepare_document_for_external_ai
from services.embedding_validation import validate_embedding_vector


MODEL = "gemini-embedding-001"
DIMENSION = 3072
TASK = "RETRIEVAL_DOCUMENT"


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def identity(value):
    return uuid5(NAMESPACE_URL, "novashop-canonical:" + value)


def validate_artifact(payload):
    data = json.loads(payload)
    if data.get("schema_version") != "canonical_chunks_v2" or data.get("company") != "NovaShop":
        raise ValueError("Only canonical NovaShop chunk artifacts are accepted")
    documents = {d["document_key"]: d for d in data["documents"]}
    if len(documents) != len(data["documents"]) or not documents or not data["chunks"]:
        raise ValueError("Duplicate or empty corpus")
    keys = set()
    for chunk in data["chunks"]:
        doc = documents[chunk["document_key"]]
        if chunk["chunk_id"] in keys or chunk["version"] != doc["version"] or chunk["pdf_hash"] != doc["file_hash"]:
            raise ValueError("Chunk identity or document provenance mismatch")
        keys.add(chunk["chunk_id"])
        if sha256(chunk["content"].encode()) != chunk["content_sha256"]:
            raise ValueError("Chunk content hash mismatch")
        if not chunk["source_spans"] or chunk["page_start"] < 1 or chunk["page_end"] < chunk["page_start"]:
            raise ValueError("Missing source spans")
    if any(not any(c["document_key"] == key for c in data["chunks"]) for key in documents):
        raise ValueError("Document has no chunks")
    return data


def import_corpus(engine, payload):
    data = validate_artifact(payload)
    artifact_hash = sha256(payload)
    created_documents = created_chunks = 0
    with Session(engine) as session, session.begin():
        for metadata in data["documents"]:
            key, version = metadata["document_key"], metadata["version"]
            source_chunks = [c for c in data["chunks"] if c["document_key"] == key]
            doc_id = identity(f"{data['company']}|{key}|{version}")
            document = session.exec(select(KnowledgeDocument).where(KnowledgeDocument.id == doc_id).with_for_update()).first()
            if document:
                if (document.file_hash != metadata["file_hash"] or document.corpus_artifact_hash != artifact_hash
                        or document.expected_chunk_count != len(source_chunks)
                        or (document.title, document.filename, document.document_type) !=
                           (metadata["title"], metadata["filename"], metadata["document_type"])):
                    raise ValueError("Immutable document version conflict")
            else:
                document = KnowledgeDocument(id=doc_id, company=data["company"], document_key=key,
                    title=metadata["title"], document_type=metadata["document_type"],
                    filename=metadata["filename"], version=version, file_hash=metadata["file_hash"],
                    corpus_artifact_hash=artifact_hash, expected_chunk_count=len(source_chunks), is_active=False)
                session.add(document)
                session.flush()
                created_documents += 1
            for index, source in enumerate(source_chunks):
                chunk_id = identity(source["chunk_id"])
                chunk = session.get(KnowledgeChunk, chunk_id)
                if chunk:
                    if chunk.provenance != source or chunk.content != source["content"]:
                        raise ValueError("Immutable chunk conflict")
                else:
                    if document.is_active:
                        raise ValueError("Active document is missing immutable chunks")
                    session.add(KnowledgeChunk(id=chunk_id, document_id=doc_id, chunk_index=index,
                        page_start=source["page_start"], page_end=source["page_end"],
                        section_title=source["section_title"], content=source["content"],
                        content_hash=source["content_sha256"], applicability="core", scope_note="Canonical NovaShop",
                        source_chunk_key=source["chunk_id"], provenance=source))
                    created_chunks += 1
    return {"created_documents": created_documents, "created_chunks": created_chunks}


def outbound_input(chunk):
    # Complete prefix + content pass through the same fail-closed boundary.
    source = chunk.provenance
    if not source or source["content"] != chunk.content or sha256(chunk.content.encode()) != chunk.content_hash:
        raise ValueError("Persisted provenance mismatch")
    return prepare_document_for_external_ai(
        f"Document: {source['document_title']}\nSection: {chunk.section_title}\nContent: {chunk.content}")


def valid_embedding(chunk, input_hash):
    if (chunk.embedding_input_hash != input_hash or chunk.embedded_at is None
            or (chunk.embedding_model, chunk.embedding_dimension, chunk.embedding_task_type) != (MODEL, DIMENSION, TASK)):
        return False
    try:
        validate_embedding_vector(chunk.embedding, dimension=DIMENSION)
        return True
    except ValueError:
        return False


def embed_corpus(engine, provider):
    counts = {"attempted": 0, "skipped": 0, "succeeded": 0, "failed": 0}
    with Session(engine) as session:
        chunks = list(session.exec(select(KnowledgeChunk).where(KnowledgeChunk.source_chunk_key.is_not(None))
                                   .order_by(KnowledgeChunk.source_chunk_key)).all())
    # Session closed before safety/provider work: no transaction or lock spans an API call.
    for chunk in chunks:
        try:
            prepared = outbound_input(chunk)
        except Exception as exc:
            counts["failed"] += 1
            return {**counts, "error_type": type(exc).__name__, "model": MODEL, "dimension": DIMENSION, "task_type": TASK}
        if valid_embedding(chunk, prepared.metadata.outbound_sha256):
            counts["skipped"] += 1
            continue
        counts["attempted"] += 1
        try:
            vector = validate_embedding_vector(provider(prepared.outbound_text), dimension=DIMENSION)
            with Session(engine) as session, session.begin():
                current = session.exec(select(KnowledgeChunk).where(KnowledgeChunk.id == chunk.id).with_for_update()).one()
                if current.provenance != chunk.provenance or current.content != chunk.content:
                    raise ValueError("Chunk changed during embedding")
                current.embedding = vector
                current.embedding_input_hash = prepared.metadata.outbound_sha256
                current.embedded_at = utc_now()
                session.add(current)
            counts["succeeded"] += 1
        except Exception as exc:
            counts["failed"] += 1
            # Stop on first provider/persistence failure. No automatic retry.
            status = getattr(exc, "code", None)
            provider_code = getattr(exc, "status", None)
            return {**counts, "error_type": type(exc).__name__, "model": MODEL, "dimension": DIMENSION, "task_type": TASK,
                    "http_status": status if isinstance(status, int) and 100 <= status <= 599 else None,
                    "provider_code": provider_code if isinstance(provider_code, str) and re.fullmatch(r"[A-Z_]{1,60}", provider_code) else None}
    return {**counts, "model": MODEL, "dimension": DIMENSION, "task_type": TASK}


def activate_corpus(engine, version="2.0.0"):
    with Session(engine) as session, session.begin():
        documents = session.exec(select(KnowledgeDocument).where(KnowledgeDocument.corpus_artifact_hash.is_not(None),
                                                                KnowledgeDocument.version == version)
                                 .with_for_update()).all()
        if not documents:
            raise ValueError("No target document version")
        for document in documents:
            chunks = session.exec(select(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)).all()
            if not chunks or len(chunks) != document.expected_chunk_count:
                raise ValueError("Incomplete document")
            for chunk in chunks:
                if not valid_embedding(chunk, outbound_input(chunk).metadata.outbound_sha256):
                    raise ValueError("Document embeddings are not ready")
        # Validate every version first. Activation is one short atomic transaction.
        for document in documents:
            older = session.exec(select(KnowledgeDocument).where(
                KnowledgeDocument.company == document.company, KnowledgeDocument.document_key == document.document_key,
                KnowledgeDocument.id != document.id).with_for_update()).all()
            for previous in older:
                previous.is_active = False
                session.add(previous)
            document.is_active = True
            session.add(document)
    return len(documents)
