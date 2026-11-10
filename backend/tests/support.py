from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from models import KnowledgeEntry, Ticket, TicketKnowledge  # noqa: E402


class BackendTestCase(unittest.TestCase):
    """Isolated FastAPI tests backed only by a temporary SQLite database."""

    def setUp(self):
        # Explicit research harness only. Formal main.app never mounts these APIs.
        self.formal_routes = None
        if getattr(self, 'archived_quality_api', False):
            from quality_api import router
            self.formal_routes = list(main.app.router.routes)
            main.app.include_router(router)
            # FastAPI also supports deferred included routers, not just flat routes.
            added = main.app.router.routes[len(self.formal_routes):]
            main.app.router.routes[:] = added + self.formal_routes
        self.temp_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_directory.name) / "backend-test.db"
        self.engine = create_engine(
            f"sqlite:///{database_path}",
            connect_args={"check_same_thread": False},
        )
        SQLModel.metadata.create_all(self.engine)

        def get_test_session():
            with Session(self.engine) as session:
                yield session

        main.app.dependency_overrides[main.get_session] = get_test_session
        self.create_tables_patch = patch.object(main, "create_db_and_tables")
        self.seed_knowledge_patch = patch.object(main, "seed_knowledge")
        self.create_tables_patch.start()
        self.seed_knowledge_patch.start()

        self.client_context = TestClient(
            main.app,
            raise_server_exceptions=False,
        )
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        if self.formal_routes is not None:
            main.app.router.routes[:] = self.formal_routes
        main.app.dependency_overrides.clear()
        self.seed_knowledge_patch.stop()
        self.create_tables_patch.stop()
        self.engine.dispose()
        self.temp_directory.cleanup()

    def count_tickets(self) -> int:
        with Session(self.engine) as session:
            return len(session.exec(select(Ticket)).all())

    def create_ticket(self, **overrides) -> Ticket:
        values = {
            "customer_name": "Test User",
            "customer_email": "test@example.com",
            "subject": "Backend contract test",
            "description": "Verify the stable backend workflow.",
            "channel": "email",
        }
        values.update(overrides)

        with Session(self.engine) as session:
            ticket = Ticket(**values)
            session.add(ticket)
            session.commit()
            session.refresh(ticket)
            session.expunge(ticket)
            return ticket

    def get_ticket(self, ticket_id: int) -> Ticket:
        with Session(self.engine) as session:
            ticket = session.get(Ticket, ticket_id)
            self.assertIsNotNone(ticket)
            session.expunge(ticket)
            return ticket

    def add_knowledge(
        self,
        *,
        knowledge_id: str,
        category: str,
        title: str = "Test knowledge",
        content: str = "Verified test guidance.",
    ) -> KnowledgeEntry:
        with Session(self.engine) as session:
            entry = KnowledgeEntry(
                id=knowledge_id,
                title=title,
                category=category,
                content=content,
            )
            session.add(entry)
            session.commit()
            session.refresh(entry)
            session.expunge(entry)
            return entry

    def link_knowledge(self, ticket_id: int, knowledge_id: str) -> None:
        with Session(self.engine) as session:
            session.add(
                TicketKnowledge(
                    ticket_id=ticket_id,
                    knowledge_id=knowledge_id,
                )
            )
            session.commit()
