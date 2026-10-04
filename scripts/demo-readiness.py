"""Read-only local demo verification. Never imports application startup."""
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit, unquote

import psycopg
from psycopg import sql

# Models define tables only; never import main, database or AI clients here.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from models import SQLModel
from document_rag_models import DocumentRagModel
REQUIRED_TABLES = set(SQLModel.metadata.tables) | set(DocumentRagModel.metadata.tables)


def main(corpus_only=False):
    url = urlsplit(os.environ["DATABASE_URL"])
    if (url.hostname, url.port, url.path, url.username) != (
        "127.0.0.1", 5433, "/ticket_copilot_rag_phase5", "rag_phase5"
    ):
        raise ValueError("Unexpected demo database target")
    with psycopg.connect(host=url.hostname, port=url.port, dbname=url.path[1:],
                         user=url.username, password=unquote(url.password or ""),
                         connect_timeout=8, options="-c default_transaction_read_only=on") as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        extension = conn.execute("SELECT count(*) FROM pg_extension WHERE extname='vector'").fetchone()[0]
        documents, active = conn.execute("SELECT count(*), count(*) FILTER (WHERE is_active) FROM knowledge_document").fetchone()
        chunks, embeddings = conn.execute("SELECT count(*), count(*) FILTER (WHERE embedding IS NOT NULL) FROM knowledge_chunk").fetchone()
        if (extension, documents, active, chunks, embeddings) != (1, 7, 7, 12, 12):
            raise ValueError("Corpus readiness requires vector / 7 documents / 7 active / 12 chunks / 12 embeddings")
        # Compare all persisted public table contents without exposing any row text.
        digest = hashlib.sha256()
        tables = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").fetchall()
        if not REQUIRED_TABLES.issubset({table for (table,) in tables}):
            raise ValueError("Required application tables missing; refusing startup schema creation")
        for (table,) in tables:
            if corpus_only and table not in {"knowledge_document", "knowledge_chunk"}:
                continue
            digest.update(table.encode())
            query = sql.SQL("SELECT row_to_json(t)::text FROM {} AS t ORDER BY row_to_json(t)::text").format(sql.Identifier("public", table))
            for (row,) in conn.execute(query):
                digest.update(row.encode())
                digest.update(b"\x00")
        print(json.dumps(dict(documents=documents, active=active, chunks=chunks,
                              embeddings=embeddings, fingerprint=digest.hexdigest())))


if __name__ == "__main__":
    try:
        if sys.argv[1:] not in ([], ["--corpus-only"]):
            raise ValueError("Unsupported readiness argument")
        main(corpus_only=sys.argv[1:] == ["--corpus-only"])
    except psycopg.OperationalError:
        print("Database connection failed. Check password, container and port.", file=sys.stderr)
        sys.exit(1)
    except Exception:
        print("Read-only corpus readiness failed. No repair was attempted.", file=sys.stderr)
        sys.exit(1)
