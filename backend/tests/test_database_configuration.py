import os
import unittest
from unittest.mock import patch

from database import (
    DEFAULT_DATABASE_URL,
    get_database_url,
    get_engine_options,
)


class DatabaseConfigurationTests(unittest.TestCase):
    def test_database_url_defaults_to_local_sqlite(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(get_database_url(), DEFAULT_DATABASE_URL)

    def test_database_url_uses_environment_configuration(self):
        configured_url = "postgresql+psycopg://user:secret@localhost/example"

        with patch.dict(
            os.environ,
            {"DATABASE_URL": configured_url},
            clear=True,
        ):
            self.assertEqual(get_database_url(), configured_url)

    def test_sqlite_receives_thread_connection_option(self):
        self.assertEqual(
            get_engine_options("sqlite:///test.db"),
            {"connect_args": {"check_same_thread": False}},
        )

    def test_postgresql_does_not_receive_sqlite_options(self):
        self.assertEqual(
            get_engine_options(
                "postgresql+psycopg://user:secret@localhost/example"
            ),
            {"pool_pre_ping": True, "pool_timeout": 5, "connect_args": {"connect_timeout": 5}},
        )


if __name__ == "__main__":
    unittest.main()
