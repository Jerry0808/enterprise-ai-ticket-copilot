import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy.engine import Engine, make_url
from sqlmodel import SQLModel, Session, create_engine


BASE_DIR = Path(__file__).resolve().parent
DATABASE_FILE = BASE_DIR / "relay.db"
DEFAULT_DATABASE_URL = f"sqlite:///{DATABASE_FILE}"

load_dotenv(BASE_DIR / ".env")


def get_database_url() -> str:
    """Return the configured database URL or the local SQLite fallback."""

    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def get_engine_options(database_url: str) -> dict[str, Any]:
    """Return only the engine options supported by the selected database."""

    if make_url(database_url).get_backend_name() == "sqlite":
        return {"connect_args": {"check_same_thread": False}}

    if make_url(database_url).get_backend_name() == "postgresql":
        return {"pool_pre_ping": True, "pool_timeout": 5, "connect_args": {"connect_timeout": 5}}

    return {}


def create_database_engine(database_url: str) -> Engine:
    return create_engine(database_url, **get_engine_options(database_url))


DATABASE_URL = get_database_url()
engine = create_database_engine(DATABASE_URL)


def create_db_and_tables():
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session
