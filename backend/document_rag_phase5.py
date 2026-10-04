"""Explicit isolated canonical corpus import / embedding / activation tooling."""
import argparse
import hashlib
import json
import os
from pathlib import Path

from sqlalchemy import text
from sqlmodel import create_engine

from document_rag_models import DocumentRagModel
from services.document_corpus_service import activate_corpus, embed_corpus, import_corpus
from verify_document_rag_postgres import checked_url, ENVIRONMENT_VARIABLE


CORPUS = Path(__file__).resolve().parents[1] / "output/pdf/novashop-canonical-v2.0.0-accepted/chunking-v2/chunks.json"
FROZEN_CORPUS_SHA256 = "c07b30506b72a2e30ba2e1bada9d9c0e44e1e0b4a66adc35ec26231329025ced"


def prepare_schema(engine):
    # Additive migration exclusively to the isolated Phase 5 target. Existing
    # nullable/default columns preserve Phase 2 fixtures, never production tables.
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE knowledge_document ADD COLUMN IF NOT EXISTS expected_chunk_count INTEGER NOT NULL DEFAULT 0"))
        connection.execute(text("ALTER TABLE knowledge_document ADD COLUMN IF NOT EXISTS corpus_artifact_hash VARCHAR"))
        connection.execute(text("ALTER TABLE knowledge_chunk ADD COLUMN IF NOT EXISTS source_chunk_key VARCHAR"))
        connection.execute(text("ALTER TABLE knowledge_chunk ADD COLUMN IF NOT EXISTS provenance JSON"))
        connection.execute(text("ALTER TABLE knowledge_chunk ADD COLUMN IF NOT EXISTS embedding_input_hash VARCHAR"))
        connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_source_chunk_key ON knowledge_chunk(source_chunk_key)"))
        connection.execute(text("ALTER TABLE document_retrieval_run ADD COLUMN IF NOT EXISTS retrieval_config JSON"))
        connection.execute(text("ALTER TABLE document_retrieval_run ADD COLUMN IF NOT EXISTS corpus_fingerprint VARCHAR"))
        connection.execute(text("ALTER TABLE document_retrieval_run ADD COLUMN IF NOT EXISTS query_input_hash VARCHAR"))
    DocumentRagModel.metadata.create_all(engine)


def gemini_provider():
    from dotenv import load_dotenv
    from google import genai
    from google.genai import types
    from services.document_corpus_service import MODEL, DIMENSION, TASK
    load_dotenv(Path(__file__).resolve().parent / ".env")
    client = genai.Client(http_options=types.HttpOptions(
        timeout=60000, retry_options=types.HttpRetryOptions(attempts=1)))

    def embed(outbound):
        response = client.models.embed_content(model=MODEL, contents=outbound,
            config=types.EmbedContentConfig(task_type=TASK, output_dimensionality=DIMENSION))
        if not response.embeddings or len(response.embeddings) != 1:
            raise ValueError("Incomplete embedding response")
        return response.embeddings[0].values
    return embed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("import", "embed", "activate"))
    parser.add_argument("--real-call", action="store_true")
    args = parser.parse_args()
    if args.action == "embed" and not args.real_call:
        parser.error("Embedding requires explicit --real-call")
    engine = None
    try:
        engine = create_engine(checked_url(os.environ.get(ENVIRONMENT_VARIABLE, "")), hide_parameters=True)
        if args.action == "import":
            prepare_schema(engine)
            payload = CORPUS.read_bytes()
            if hashlib.sha256(payload).hexdigest() != FROZEN_CORPUS_SHA256:
                raise ValueError("Frozen canonical corpus bytes changed")
            data = json.loads(payload)
            if len(data["documents"]) != 7 or len(data["chunks"]) != 12 or data["version"] != "2.0.0":
                raise ValueError("Frozen canonical corpus count/version mismatch")
            result = import_corpus(engine, payload)
            result["artifact_sha256"] = hashlib.sha256(payload).hexdigest()
        elif args.action == "embed":
            result = embed_corpus(engine, gemini_provider())
        else:
            result = {"active_documents": activate_corpus(engine)}
        print(json.dumps(result, sort_keys=True))
        return 1 if result.get("failed") else 0
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        return 1
    finally:
        if engine:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
