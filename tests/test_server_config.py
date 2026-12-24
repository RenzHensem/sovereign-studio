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


if __name__ == "__main__":
    unittest.main()
