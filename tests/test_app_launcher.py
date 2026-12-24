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


if __name__ == "__main__":
    unittest.main()
