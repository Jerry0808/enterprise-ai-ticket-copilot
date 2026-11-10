"""Explicit additive migration. Never run automatically or alter existing tables.

Usage: python migrate_quality.py --apply (DATABASE_URL supplied securely).
Rollback: keep additive tables; destructive removal requires a separate approval.
"""
import argparse
from sqlalchemy import inspect
from quality_models import QUALITY_TABLES


def migrate(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("Migration requires PostgreSQL; tests may create isolated tables explicitly")
    inspector = inspect(engine)
    required = {"ticket", "document_rag_draft", "document_retrieval_run"}
    if not required.issubset(inspector.get_table_names()):
        raise ValueError("Existing document database required; no empty DB initialization")
    with engine.begin() as connection:
        for table in QUALITY_TABLES:
            table.create(connection, checkfirst=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", required=True)
    parser.parse_args()
    from database import engine
    try:
        migrate(engine)
    except Exception:
        raise SystemExit("Quality migration failed; inspect schema/permissions without sharing credentials") from None
    print("Quality additive migration complete. Existing data unchanged.")
