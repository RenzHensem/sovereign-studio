import json
import unittest
from unittest import mock

import app


class LocalLauncherTests(unittest.TestCase):
    def test_cloud_url_setting_does_not_redirect_desktop_launcher(self):
        with mock.patch.dict(
            "os.environ", {"SOVEREIGN_STUDIO_PUBLIC_URL": "https://studio.example.com"}
        ), mock.patch.object(app, "find_running", return_value=8770), mock.patch.object(
            app, "open_app_window"
        ) as open_window:
            app.main()

        open_window.assert_called_once_with("http://127.0.0.1:8770/")

    def test_health_probe_matches_requested_network_mode(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {"app": app.APP_ID, "network_mode": "local"}
        ).encode("utf-8")
        with mock.patch.object(app.urllib.request, "urlopen", return_value=response):
            self.assertTrue(app._health(8770, expected_mode="local"))
            self.assertFalse(app._health(8770, expected_mode="lan"))

    def test_local_and_lan_modes_use_separate_pid_and_lock_files(self):
        with mock.patch.object(app, "DATA_DIR"):
            app.DATA_DIR.__truediv__.side_effect = lambda name: name
            with mock.patch.dict("os.environ", {}, clear=True):
                self.assertEqual(app._state_paths(), ("server.pid", "server.lock"))
            with mock.patch.dict("os.environ", {"SOVEREIGN_STUDIO_LAN": "1"}, clear=True):
                self.assertEqual(app._state_paths(), ("server-lan.pid", "server-lan.lock"))


if __name__ == "__main__":
    unittest.main()
