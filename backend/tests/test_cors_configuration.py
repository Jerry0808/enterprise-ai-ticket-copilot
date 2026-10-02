import os
import unittest
from unittest.mock import patch

from main import DEFAULT_CORS_ORIGINS, get_cors_origins


class CorsConfigurationTests(unittest.TestCase):
    def test_local_origins_are_the_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                get_cors_origins(),
                list(DEFAULT_CORS_ORIGINS),
            )

    def test_comma_separated_origins_are_trimmed(self):
        self.assertEqual(
            get_cors_origins(
                " https://app.example.com,https://admin.example.com  "
            ),
            [
                "https://app.example.com",
                "https://admin.example.com",
            ],
        )

    def test_wildcard_origin_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "explicit origins"):
            get_cors_origins("*")


if __name__ == "__main__":
    unittest.main()
