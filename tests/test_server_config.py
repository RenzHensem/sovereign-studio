import os
import unittest
from unittest.mock import patch

import server


class ServerConfigTests(unittest.TestCase):
    def test_platform_port_takes_precedence(self):
        with patch.dict(os.environ, {"PORT": "12345", "SOVEREIGN_STUDIO_PORT": "8770"}, clear=True):
            with patch.object(server, "StudioHTTPServer") as http_server:
                http_server.return_value = object()

                instance, port = server.create_server()

        self.assertEqual(port, 12345)
        http_server.assert_called_once_with(("127.0.0.1", 12345), server.Handler)

    def test_lan_mode_requires_auth_and_file_backed_sqlite(self):
        with patch.dict(
            os.environ,
            {
                "SOVEREIGN_STUDIO_LAN": "1",
                "SOVEREIGN_STUDIO_HOST": "0.0.0.0",
                "SOVEREIGN_STUDIO_AUTH_REQUIRED": "0",
                "DATABASE_URL": "",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "memerlukan autentikasi"):
                server.create_server()

        for database_url in ("postgresql://example", "sqlite:///:memory:"):
            with self.subTest(database_url=database_url), patch.dict(
                os.environ,
                {
                    "SOVEREIGN_STUDIO_LAN": "1",
                    "SOVEREIGN_STUDIO_HOST": "0.0.0.0",
                    "SOVEREIGN_STUDIO_AUTH_REQUIRED": "1",
                    "DATABASE_URL": database_url,
                },
                clear=True,
            ):
                with self.assertRaisesRegex(RuntimeError, "SQLite lokal"):
                    server.create_server()

    def test_lan_mode_rejects_loopback_binding(self):
        with patch.dict(
            os.environ,
            {
                "SOVEREIGN_STUDIO_LAN": "1",
                "SOVEREIGN_STUDIO_HOST": "127.0.0.1",
                "SOVEREIGN_STUDIO_AUTH_REQUIRED": "1",
                "DATABASE_URL": "sqlite:///local.db",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "HOST=0.0.0.0"):
                server.create_server()

    def test_lan_mode_does_not_silently_choose_another_port(self):
        env = {
            "SOVEREIGN_STUDIO_LAN": "1",
            "SOVEREIGN_STUDIO_HOST": "0.0.0.0",
            "SOVEREIGN_STUDIO_AUTH_REQUIRED": "1",
            "DATABASE_URL": "sqlite:///local.db",
        }
        with patch.dict(os.environ, env, clear=True), patch.object(
            server.auth, "initialize"
        ), patch.object(server.studio, "ensure_dirs"), patch.object(
            server, "StudioHTTPServer", side_effect=OSError("port busy")
        ) as http_server:
            with self.assertRaisesRegex(RuntimeError, "Tidak bisa membuka port 8770"):
                server.create_server()

        http_server.assert_called_once_with(("0.0.0.0", 8770), server.Handler)


if __name__ == "__main__":
    unittest.main()
