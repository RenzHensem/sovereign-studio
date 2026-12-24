import unittest
from pathlib import Path

from core.compression import calculate_export_plan, verify_export


class ExportPlanTests(unittest.TestCase):
    def test_30_minute_plan_stays_within_300_mb(self):
        plan = calculate_export_plan(1800, 1920, 1080, 24, 300, 128)
        self.assertGreater(plan.video_kbps, 0)
        estimate = (
            plan.video_kbps * 1000 * plan.duration_seconds
            + plan.audio_kbps * 1000 * plan.duration_seconds
            + plan.container_kbps * 1000 * plan.duration_seconds
        ) / (8 * 1024 * 1024)
        self.assertLessEqual(estimate, 300.0)

    def test_missing_file_is_reported(self):
        result = verify_export("__missing_export__.mp4")
        self.assertFalse(result["exists"])
        self.assertFalse(result["within_limit"])


if __name__ == "__main__":
    unittest.main()
