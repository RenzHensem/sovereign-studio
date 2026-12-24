import unittest
from unittest.mock import patch

import studio


class CloudRenderingTests(unittest.TestCase):
    def test_font_path_uses_installed_linux_dejavu_font(self):
        expected = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
        with patch("studio.os.path.exists", side_effect=lambda path: path == expected):
            self.assertEqual(studio.font_path(bold=True, family="mono"), expected)


if __name__ == "__main__":
    unittest.main()
