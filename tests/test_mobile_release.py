import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
ANDROID = BASE / "android-apk" / "app" / "src" / "main"


class MobileReleaseTests(unittest.TestCase):
    def test_manifest_has_native_app_metadata(self):
        root = ET.parse(ANDROID / "AndroidManifest.xml").getroot()
        app = root.find("application")
        self.assertIsNotNone(app)
        self.assertEqual(app.attrib.get("{http://schemas.android.com/apk/res/android}label"), "Sovereign Studio")

    def test_native_activity_exists(self):
        source = ANDROID / "java" / "studio" / "sovereign" / "mobile" / "MainActivity.java"
        text = source.read_text(encoding="utf-8")
        self.assertIn("loadUrl", text)
        self.assertIn("file:///android_asset/offline.html", text)
        self.assertNotIn("usesCleartextTraffic=\"true\"", (ANDROID / "AndroidManifest.xml").read_text(encoding="utf-8"))

    def test_offline_assets_exist(self):
        self.assertTrue((ANDROID / "assets" / "offline.html").is_file())
        self.assertTrue((ANDROID / "assets" / "logo_mark.png").is_file())


if __name__ == "__main__":
    unittest.main()
