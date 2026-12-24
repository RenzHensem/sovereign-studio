import os
import tempfile
import unittest
from unittest.mock import patch

import studio


USER_ONE = "1" * 32
USER_TWO = "2" * 32


class TenantStorageTests(unittest.TestCase):
    def test_projects_and_jobs_are_isolated_by_user_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(studio, "DATA_DIR", temp_dir):
                token = studio.set_user_context(USER_ONE)
                try:
                    studio.save_projects([{"id": "project-one"}])
                    studio.save_config({"watermark_text": "private-user-one"})
                    job = studio.create_job({"topic": "user one"})
                    user_one_dir = studio.projects_dir()
                finally:
                    studio.reset_user_context(token)

                token = studio.set_user_context(USER_TWO)
                try:
                    self.assertEqual(studio.load_projects(), [])
                    self.assertNotEqual(studio.load_config()["watermark_text"], "private-user-one")
                    self.assertIsNone(studio.get_job(job["id"]))
                    self.assertNotEqual(studio.projects_dir(), user_one_dir)
                    self.assertFalse(os.path.exists(os.path.join(studio.data_dir(), "config.json")))
                finally:
                    studio.reset_user_context(token)

                token = studio.set_user_context(USER_ONE)
                try:
                    self.assertEqual(studio.load_projects(), [{"id": "project-one"}])
                    self.assertIs(studio.get_job(job["id"]), job)
                finally:
                    studio.reset_user_context(token)


if __name__ == "__main__":
    unittest.main()
