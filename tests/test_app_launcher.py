import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app


class PublicLauncherTests(unittest.TestCase):
    def test_cloud_url_opens_without_starting_local_server(self):
        with mock.patch.object(
            app, "_configured_public_url", return_value="https://studio.example.com"
        ), mock.patch.object(app, "open_app_window") as open_window, mock.patch.object(
            app, "find_running"
        ) as find_running, mock.patch.object(app, "_log"):
            app.main()

        open_window.assert_called_once_with("https://studio.example.com")
        find_running.assert_not_called()

    def test_empty_public_url_keeps_local_launcher_mode(self):
        with mock.patch.object(app, "_configured_public_url", return_value=""), mock.patch.object(
            app, "find_running", return_value=8770
        ), mock.patch.object(app, "open_app_window") as open_window:
            app.main()

        open_window.assert_called_once_with("http://127.0.0.1:8770/")

    def test_reads_public_url_from_data_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(app, "DATA_DIR", Path(temp_dir)):
                (Path(temp_dir) / "public_url.txt").write_text(
                    "https://studio.example.com/\n", encoding="utf-8"
                )
                with mock.patch.dict(os.environ, {"SOVEREIGN_STUDIO_PUBLIC_URL": ""}):
                    self.assertEqual(
                        app._configured_public_url(), "https://studio.example.com"
                    )

    def test_environment_url_takes_precedence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(app, "DATA_DIR", Path(temp_dir)):
                (Path(temp_dir) / "public_url.txt").write_text(
                    "https://file.example.com", encoding="utf-8"
                )
                with mock.patch.dict(
                    os.environ,
                    {"SOVEREIGN_STUDIO_PUBLIC_URL": "https://env.example.com"},
                ):
                    self.assertEqual(
                        app._configured_public_url(), "https://env.example.com"
                    )

    def test_rejects_non_https_or_credential_urls(self):
        for value in ("http://studio.example.com", "https://user:pass@studio.example.com"):
            with self.subTest(value=value), mock.patch.dict(
                os.environ, {"SOVEREIGN_STUDIO_PUBLIC_URL": value}
            ), mock.patch.object(app, "DATA_DIR", Path("missing-test-data")):
                with self.assertRaises(ValueError):
                    app._configured_public_url()


if __name__ == "__main__":
    unittest.main()
