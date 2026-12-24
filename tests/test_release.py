import unittest
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]


class ReleaseChecks(unittest.TestCase):
    def test_required_static_files_exist(self):
        required = [
            "static/index.html",
            "static/app.js",
            "static/styles.css",
            "static/manifest.webmanifest",
            "static/sw.js",
            "static/logo_mark.png",
            "static/intro_music.mp3",
            "static/intro_voice.mp3",
        ]
        missing = [name for name in required if not (BASE / name).is_file()]
        self.assertEqual(missing, [])

    def test_mobile_manifest_is_valid_json(self):
        import json
        data = json.loads((BASE / "static" / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(data["display"], "standalone")
        self.assertIn("Sovereign Studio", data["name"])

    def test_launcher_files_exist(self):
        for name in ("app.py", "server.py", "studio.py", "run.bat", "run-lan.bat", "stop.bat"):
            self.assertTrue((BASE / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
