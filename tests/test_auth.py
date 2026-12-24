import os
import tempfile
import unittest
from unittest.mock import patch

import auth


class AuthTests(unittest.TestCase):
    def test_auth_required_without_database_fails_closed(self):
        env = {"SOVEREIGN_STUDIO_AUTH_REQUIRED": "1"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(RuntimeError):
                auth.initialize()

    def test_registration_login_and_session_revocation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = os.path.join(temp_dir, "auth.sqlite")
            env = {
                "SOVEREIGN_STUDIO_AUTH_REQUIRED": "1",
                "DATABASE_URL": "sqlite:///" + db_path.replace("\\", "/"),
            }
            with patch.dict(os.environ, env, clear=False):
                auth.initialize()
                user, token, csrf = auth.register("Owner@example.com", "correct-horse-battery")

                self.assertEqual(user["email"], "owner@example.com")
                self.assertEqual(auth.get_session(token), {
                    "id": user["id"],
                    "email": user["email"],
                    "csrf": csrf,
                })

                logged_in_user, login_token, _ = auth.login("OWNER@example.com", "correct-horse-battery")
                self.assertEqual(logged_in_user, user)
                self.assertIsNotNone(auth.get_session(login_token))
                auth.revoke_session(login_token)
                self.assertIsNone(auth.get_session(login_token))

    def test_rejects_weak_password_and_wrong_password(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "SOVEREIGN_STUDIO_AUTH_REQUIRED": "1",
                "DATABASE_URL": "sqlite:///" + os.path.join(temp_dir, "auth.sqlite").replace("\\", "/"),
            }
            with patch.dict(os.environ, env, clear=False):
                auth.initialize()
                with self.assertRaises(ValueError):
                    auth.register("user@example.com", "short")
                auth.register("user@example.com", "correct-horse-battery")
                with self.assertRaises(ValueError):
                    auth.login("user@example.com", "wrong-password")


if __name__ == "__main__":
    unittest.main()
