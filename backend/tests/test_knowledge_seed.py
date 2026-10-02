import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlmodel import Session, SQLModel, create_engine, select

import seed_knowledge
from models import KnowledgeEntry


class KnowledgeSeedTests(unittest.TestCase):
    def test_repeated_seed_is_idempotent_in_the_same_process(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "knowledge-seed.db"
            engine = create_engine(
                f"sqlite:///{database_path}",
                connect_args={"check_same_thread": False},
            )
            SQLModel.metadata.create_all(engine)

            with patch.object(seed_knowledge, "engine", engine):
                with contextlib.redirect_stdout(io.StringIO()):
                    seed_knowledge.seed_knowledge()
                    seed_knowledge.seed_knowledge()

            with Session(engine) as session:
                rows = session.exec(select(KnowledgeEntry)).all()

            self.assertEqual(len(rows), 30)
            self.assertEqual(len({row.id for row in rows}), 30)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
