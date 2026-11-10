"""Read-only PostgreSQL/vector readiness; no embedding, generation or migrations."""
from sqlalchemy import text


def inspect_readiness(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required; SQLite cannot prove document readiness")
    with engine.connect() as connection, connection.begin():
        connection.execute(text("SET TRANSACTION READ ONLY"))
        server = connection.execute(text("SHOW server_version")).scalar_one()
        vector = connection.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'")).scalar_one()
        documents = connection.execute(text("SELECT count(*) FROM knowledge_document")).scalar_one()
        active = connection.execute(text("SELECT count(*) FROM knowledge_document WHERE is_active")).scalar_one()
        chunks, embedded, dimensions = connection.execute(text(
            "SELECT count(*), count(embedding), count(*) FILTER (WHERE vector_dims(embedding)=3072) FROM knowledge_chunk")).one()
        # Use an existing vector as a query, NEVER call an embedding provider.
        distance = connection.execute(text("SELECT embedding <=> embedding FROM knowledge_chunk WHERE embedding IS NOT NULL LIMIT 1")).scalar_one()
        valid = (documents, active, chunks, embedded, dimensions) == (7, 7, 12, 12, 12) and abs(distance) < 0.00001
        return {"ready": valid, "postgresql": server, "pgvector": vector,
                "documents": documents, "active_documents": active, "chunks": chunks,
                "embeddings": embedded, "dimension_3072_count": dimensions, "exact_cosine_query": "executed"}


if __name__ == "__main__":
    import json
    from database import engine
    try:
        result = inspect_readiness(engine)
    except Exception:
        raise SystemExit("Readiness unavailable; verify engine/credentials/schema without sharing secrets") from None
    print(json.dumps(result))
    raise SystemExit(0 if result["ready"] else 1)
