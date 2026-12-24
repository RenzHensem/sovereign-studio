import http.client
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import auth
import server
import studio


class ServerAuthTests(unittest.TestCase):
    def test_lan_health_and_account_registration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = os.path.join(temp_dir, "auth.sqlite")
            env = {
                "SOVEREIGN_STUDIO_LAN": "1",
                "SOVEREIGN_STUDIO_HOST": "0.0.0.0",
                "SOVEREIGN_STUDIO_AUTH_REQUIRED": "1",
                "DATABASE_URL": "sqlite:///" + db_path.replace("\\", "/"),
            }
            with patch.dict(os.environ, env, clear=False), patch.object(studio, "DATA_DIR", temp_dir):
                auth.initialize()
                httpd = server.StudioHTTPServer(("0.0.0.0", 0), server.Handler)
                thread = threading.Thread(target=httpd.serve_forever)
                thread.start()
                connection = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
                try:
                    connection.request("GET", "/api/health")
                    response = connection.getresponse()
                    health = json.loads(response.read())
                    self.assertEqual(health["network_mode"], "lan")

                    connection.request("GET", "/api/projects")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 401)
                    response.read()

                    body = json.dumps({"email": "lan@example.com", "password": "correct-horse-battery"})
                    connection.request("POST", "/api/auth/register", body, {"Content-Type": "application/json"})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIsNotNone(response.getheader("Set-Cookie"))
                    response.read()
                finally:
                    connection.close()
                    httpd.shutdown()
                    httpd.server_close()
                    thread.join(timeout=10)

    def test_api_requires_session_and_csrf_and_scopes_settings(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = os.path.join(temp_dir, "auth.sqlite")
            env = {
                "SOVEREIGN_STUDIO_AUTH_REQUIRED": "1",
                "DATABASE_URL": "sqlite:///" + db_path.replace("\\", "/"),
            }
            with patch.dict(os.environ, env, clear=False), patch.object(studio, "DATA_DIR", temp_dir):
                auth.initialize()
                httpd = server.StudioHTTPServer(("127.0.0.1", 0), server.Handler)
                thread = threading.Thread(target=httpd.serve_forever)
                thread.start()
                connection = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
                try:
                    connection.request("GET", "/api/projects")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 401)
                    response.read()

                    body = json.dumps({"email": "one@example.com", "password": "correct-horse-battery"})
                    connection.request("POST", "/api/auth/register", body, {"Content-Type": "application/json"})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    auth_data = json.loads(response.read())
                    cookie = response.getheader("Set-Cookie").split(";", 1)[0]
                    csrf = auth_data["csrf"]
                    user_token = studio.set_user_context(auth_data["user"]["id"])
                    try:
                        project_dir = os.path.join(studio.projects_dir(), "abcdef1234")
                        os.makedirs(project_dir, exist_ok=True)
                        with open(os.path.join(project_dir, "video.mp4"), "wb") as video:
                            video.write(b"private media")
                        job = studio.create_job({"topic": "user one"})
                        job_id = job["id"]
                        studio.job_log(job, "persisted")
                        with studio._JOBS_LOCK:
                            studio._JOBS.pop(job_id, None)
                        restored_job = studio.get_job(job_id)
                        self.assertTrue(restored_job["logs"][0].endswith(" persisted"))
                        self.assertTrue(auth.claim_job(job_id, auth_data["user"]["id"]))
                        self.assertFalse(auth.claim_job(job_id, auth_data["user"]["id"]))
                        auth.initialize()
                        self.assertEqual(studio.get_job(job_id)["status"], "error")
                    finally:
                        studio.reset_user_context(user_token)

                    connection.request("GET", "/api/projects", headers={"Cookie": cookie})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.loads(response.read())["projects"], [])

                    connection.request(
                        "PUT",
                        "/api/config",
                        json.dumps({"watermark_text": "private-user-one"}),
                        {"Cookie": cookie, "Content-Type": "application/json"},
                    )
                    response = connection.getresponse()
                    self.assertEqual(response.status, 403)
                    response.read()

                    connection.request(
                        "PUT",
                        "/api/config",
                        json.dumps({"watermark_text": "private-user-one"}),
                        {
                            "Cookie": cookie,
                            "Content-Type": "application/json",
                            "X-CSRF-Token": csrf,
                        },
                    )
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    response.read()

                    body = json.dumps({"email": "two@example.com", "password": "correct-horse-battery"})
                    connection.request("POST", "/api/auth/register", body, {"Content-Type": "application/json"})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    second_cookie = response.getheader("Set-Cookie").split(";", 1)[0]
                    response.read()

                    connection.request("GET", "/api/projects", headers={"Cookie": second_cookie})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.loads(response.read())["projects"], [])
                    self.assertIsNone(auth.load_job(job_id, auth_data["user"]["id"] + "wrong"))

                    connection.request("GET", "/api/jobs/" + job_id, headers={"Cookie": second_cookie})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 404)
                    response.read()

                    connection.request("GET", "/media/abcdef1234/video.mp4", headers={"Cookie": second_cookie})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 404)
                    response.read()

                    connection.request("GET", "/media/abcdef1234/video.mp4", headers={"Cookie": cookie})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.getheader("Cache-Control"), "private, no-store")
                    self.assertEqual(response.read(), b"private media")
                finally:
                    connection.close()
                    httpd.shutdown()
                    httpd.server_close()
                    thread.join(timeout=10)


if __name__ == "__main__":
    unittest.main()
