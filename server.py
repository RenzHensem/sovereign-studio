import hmac
import ipaddress
import json
import mimetypes
import os
import re
import socket
import threading
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

import auth
import studio

STATIC_DIR = os.path.join(studio.APP_DIR, "static")
APP_ID = "sovereign-studio"
MEDIA_FILES = {"video.mp4", "thumbnail.jpg", "subtitle.srt", "script.txt", "cover.jpg", "narration.mp3", "bundle.zip", "final_preview.jpg", "meta.json"}


def _json_bytes(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def _slug(text, fallback="video"):
    s = re.sub(r"[^\w\- ]+", "", text or "", flags=re.UNICODE).strip()
    s = re.sub(r"\s+", "-", s)
    return (s[:60] or fallback)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SovereignStudio/1.0"

    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, status=200, headers=None):
        body = _json_bytes(obj)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def send_error_json(self, status, message, headers=None):
        self.send_json({"ok": False, "error": message}, status, headers=headers)

    def _session_token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        morsel = cookie.get("sovereign_session")
        return morsel.value if morsel else ""

    def _session_cookie(self, token="", clear=False):
        parts = ["sovereign_session=" + token, "Path=/", "HttpOnly", "SameSite=Lax"]
        if self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https":
            parts.append("Secure")
        if clear:
            parts.append("Max-Age=0")
        else:
            parts.append("Max-Age=%d" % auth.SESSION_TTL_SECONDS)
        return "; ".join(parts)

    def _run_authenticated(self, handler, mutating=False):
        if not auth.enabled():
            return handler()
        try:
            session = auth.get_session(self._session_token())
        except Exception as exc:
            if auth.is_database_error(exc):
                return self.send_error_json(503, "Penyimpanan akun sedang tidak tersedia.")
            raise
        if not session:
            self.close_connection = True
            return self.send_error_json(401, "Silakan masuk untuk melanjutkan.", {"Connection": "close"})
        if mutating and not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), session["csrf"]):
            self.close_connection = True
            return self.send_error_json(403, "Token keamanan permintaan tidak valid.", {"Connection": "close"})
        context_token = studio.set_user_context(session["id"])
        try:
            return handler()
        finally:
            studio.reset_user_context(context_token)

    def _auth_me(self):
        try:
            session = auth.get_session(self._session_token()) if auth.enabled() else None
        except Exception as exc:
            if auth.is_database_error(exc):
                return self.send_error_json(503, "Penyimpanan akun sedang tidak tersedia.")
            raise
        return self.send_json({
            "ok": True,
            "enabled": auth.enabled(),
            "user": {"id": session["id"], "email": session["email"]} if session else None,
            "csrf": session["csrf"] if session else "",
        })

    def _auth_submit(self, path):
        if not auth.enabled():
            return self.send_error_json(404, "Autentikasi tidak diaktifkan.")
        try:
            data = self.read_json()
        except ValueError as exc:
            return self.send_error_json(400, str(exc))
        forwarded_ip = self.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
        try:
            remote_ip = str(ipaddress.ip_address(forwarded_ip))
        except ValueError:
            remote_ip = self.client_address[0]
        email = str(data.get("email") or "").strip().lower()
        is_register = path.endswith("/register")
        rate_key = ("register:" + remote_ip) if is_register else ("login:" + remote_ip + ":" + email)
        limit = auth.rate_limit_remaining(rate_key, maximum=3 if is_register else 10,
                                          window_seconds=3600 if is_register else 900)
        if limit:
            return self.send_error_json(429, "Terlalu banyak percobaan. Coba lagi nanti.", {"Retry-After": str(limit)})
        if is_register:
            auth.record_auth_attempt(rate_key)
        try:
            if is_register:
                user, token, csrf = auth.register(data.get("email"), data.get("password"))
            else:
                user, token, csrf = auth.login(data.get("email"), data.get("password"))
        except ValueError as exc:
            if not is_register:
                auth.record_auth_attempt(rate_key)
            return self.send_error_json(400 if path.endswith("/register") else 401, str(exc))
        except Exception as exc:
            if auth.is_database_error(exc):
                return self.send_error_json(503, "Penyimpanan akun sedang tidak tersedia.")
            raise
        if not is_register:
            auth.clear_auth_attempts(rate_key)
        return self.send_json(
            {"ok": True, "user": user, "csrf": csrf},
            headers={"Set-Cookie": self._session_cookie(token)},
        )

    def _auth_logout(self):
        if auth.enabled():
            try:
                auth.revoke_session(self._session_token())
            except Exception as exc:
                if auth.is_database_error(exc):
                    return self.send_error_json(503, "Penyimpanan akun sedang tidak tersedia.")
                raise
        return self.send_json(
            {"ok": True},
            headers={"Set-Cookie": self._session_cookie(clear=True)},
        )

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 1_000_000:
            raise ValueError("Body terlalu besar")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValueError("JSON tidak valid")
        if not isinstance(data, dict):
            raise ValueError("JSON harus berupa objek")
        return data

    def serve_file(self, path, download_name=None):
        if not os.path.isfile(path):
            self.send_error_json(404, "File tidak ditemukan")
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.lower().endswith((".srt", ".txt", ".json")):
            ctype = "text/plain; charset=utf-8"
        elif path.lower().endswith(".mp3"):
            ctype = "audio/mpeg"
        size = os.path.getsize(path)
        start, end = 0, max(0, size - 1)
        status = 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
            if m and (m.group(1) or m.group(2)):
                try:
                    if m.group(1) == "":
                        n = int(m.group(2))
                        start = max(0, size - n)
                        end = size - 1
                    else:
                        start = int(m.group(1))
                        end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                except ValueError:
                    start, end = 0, size - 1
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        if auth.enabled():
            self.send_header("Cache-Control", "private, no-store")
        else:
            self.send_header("Cache-Control", "no-store" if path.lower().endswith(".mp4") else "public, max-age=30")
        if download_name:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''%s" % quote(download_name))
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def serve_static(self, rel):
        rel = unquote(rel).replace("\\", "/").lstrip("/")
        if not rel:
            rel = "index.html"
        full = os.path.normpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(os.path.normpath(STATIC_DIR) + os.sep) and full != os.path.normpath(STATIC_DIR):
            self.send_error_json(403, "Akses ditolak")
            return
        if not os.path.isfile(full):
            self.send_error_json(404, "Tidak ditemukan")
            return
        self.serve_file(full)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/auth/me":
            return self._auth_me()
        if path in ("/", "/index.html", "/favicon.ico", "/api/health") or path.startswith("/static/"):
            return self._handle_get()
        return self._run_authenticated(self._handle_get)

    def _handle_get(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/" or path == "/index.html":
                return self.serve_static("index.html")
            if path.startswith("/static/"):
                return self.serve_static(path[len("/static/"):])
            if path == "/favicon.ico":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/api/health":
                auth.check_database()
                address = self.server.server_address[0]
                try:
                    is_loopback = ipaddress.ip_address(address).is_loopback
                except ValueError:
                    is_loopback = address.lower() == "localhost"
                return self.send_json({
                    "ok": True,
                    "app": APP_ID,
                    "network_mode": "local" if is_loopback else "lan",
                })
            if path == "/api/bootstrap":
                return self.send_json({"ok": True, **studio.bootstrap()})
            if path == "/api/projects":
                return self.send_json({"ok": True, "projects": studio.load_projects()})
            if path == "/api/tokens":
                return self.send_json({"ok": True, "tokens": studio.token_state()})
            if path == "/api/system":
                capabilities = studio.detect_capabilities(studio.APP_DIR)
                return self.send_json({"ok": True, "system": capabilities.as_dict()})
            if path == "/api/export-plan":
                qs = parse_qs(parsed.query or "")
                try:
                    duration = float((qs.get("duration") or ["1800"])[0])
                except ValueError:
                    duration = 1800
                width = int((qs.get("width") or ["1920"])[0])
                height = int((qs.get("height") or ["1080"])[0])
                fps = int((qs.get("fps") or ["24"])[0])
                return self.send_json({"ok": True, "plan": studio.export_plan_for(duration, width, height, fps)})
            if path == "/api/theme_thumb":
                qs = parse_qs(parsed.query or "")
                tid = (qs.get("id") or [""])[0]
                try:
                    fp = studio.theme_thumb_path(tid)
                except Exception:
                    return self.send_error_json(500, "Gagal membuat pratinjau gaya")
                if not fp:
                    return self.send_error_json(404, "Gaya visual tidak ditemukan")
                return self.serve_file(fp)
            if path.startswith("/api/jobs/"):
                job_id = path[len("/api/jobs/"):].strip("/")
                job = studio.get_job(job_id)
                if not job:
                    return self.send_error_json(404, "Job tidak ditemukan")
                return self.send_json({"ok": True, "job": studio.job_snapshot(job)})
            if path.startswith("/media/"):
                parts = path[len("/media/"):].split("/")
                if len(parts) not in (2, 3):
                    return self.send_error_json(404, "File tidak ditemukan")
                pid = parts[0]
                if not re.match(r"^[a-f0-9]{6,16}$", pid):
                    return self.send_error_json(404, "File tidak ditemukan")
                if len(parts) == 3:
                    if parts[1] != "slides" or not re.match(r"^slide_\d{3,4}\.jpg$", parts[2]):
                        return self.send_error_json(404, "File tidak ditemukan")
                    full = os.path.join(studio.projects_dir(), pid, "slides", parts[2])
                    name = parts[2]
                else:
                    name = unquote(parts[1])
                    if name not in MEDIA_FILES:
                        return self.send_error_json(404, "File tidak ditemukan")
                    full = os.path.join(studio.projects_dir(), pid, name)
                download = None
                if "download=1" in (parsed.query or ""):
                    title = pid
                    try:
                        with open(os.path.join(studio.projects_dir(), pid, "meta.json"), "r", encoding="utf-8") as f:
                            title = json.load(f).get("title") or pid
                    except (OSError, ValueError):
                        pass
                    if name == "bundle.zip":
                        download = "%s-gambar.zip" % _slug(title)
                    else:
                        download = "%s%s" % (_slug(title), os.path.splitext(name)[1])
                return self.serve_file(full, download)
            return self.send_error_json(404, "Tidak ditemukan")
        except Exception as e:
            self.send_error_json(500, "%s: %s" % (type(e).__name__, e))

    def do_POST(self):
        path = urlparse(self.path).path
        if path in ("/api/auth/login", "/api/auth/register"):
            return self._auth_submit(path)
        if path == "/api/auth/logout":
            return self._run_authenticated(self._auth_logout, mutating=True)
        return self._run_authenticated(self._handle_post, mutating=True)

    def _handle_post(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/config":
                return self._post_config()
            if path == "/api/ideas":
                return self._post_ideas()
            if path == "/api/draft":
                return self._post_draft()
            if path == "/api/preview":
                return self._post_preview()
            if path == "/api/blender-preview":
                return self._post_blender_preview()
            if path == "/api/theme-assets":
                return self._post_theme_assets()
            if path == "/api/jobs":
                return self._post_job()
            if path.startswith("/api/jobs/") and path.endswith("/cancel"):
                job_id = path[len("/api/jobs/"):-len("/cancel")].strip("/")
                job = studio.get_job(job_id)
                if not job:
                    return self.send_error_json(404, "Job tidak ditemukan")
                job["cancel"].set()
                studio.job_update(job, stage="Membatalkan…")
                studio.job_log(job, "Permintaan batal diterima.")
                return self.send_json({"ok": True})
            return self.send_error_json(404, "Tidak ditemukan")
        except ValueError as e:
            return self.send_error_json(400, str(e))
        except Exception as e:
            return self.send_error_json(500, "%s: %s" % (type(e).__name__, e))

    def do_PUT(self):
        return self._run_authenticated(self._handle_put, mutating=True)

    def _handle_put(self):
        if urlparse(self.path).path == "/api/config":
            try:
                return self._post_config()
            except ValueError as e:
                return self.send_error_json(400, str(e))
            except Exception as e:
                return self.send_error_json(500, "%s: %s" % (type(e).__name__, e))
        return self.send_error_json(404, "Tidak ditemukan")

    def do_DELETE(self):
        return self._run_authenticated(self._handle_delete, mutating=True)

    def _handle_delete(self):
        path = urlparse(self.path).path
        try:
            if path.startswith("/api/projects/"):
                pid = path[len("/api/projects/"):].strip("/")
                ok = studio.delete_project(pid)
                if not ok:
                    return self.send_error_json(404, "Proyek tidak ditemukan")
                return self.send_json({"ok": True, "projects": studio.load_projects()})
            return self.send_error_json(404, "Tidak ditemukan")
        except Exception as e:
            return self.send_error_json(500, "%s: %s" % (type(e).__name__, e))

    def _post_config(self):
        data = self.read_json()
        update = {}
        if "gemini_model" in data and isinstance(data["gemini_model"], str):
            update["gemini_model"] = data["gemini_model"]
        if "token_limit" in data:
            try:
                update["token_limit"] = max(1, min(200, int(data["token_limit"])))
            except (TypeError, ValueError):
                raise ValueError("Token per 5 jam harus berupa angka 1–200.")
        if "gemini_api_key" in data and isinstance(data["gemini_api_key"], str):
            key = data["gemini_api_key"].strip()
            # empty string from UI only clears when clear_key is true
            if key or data.get("clear_key"):
                update["gemini_api_key"] = key
        if "ollama_model" in data and isinstance(data["ollama_model"], str):
            update["ollama_model"] = data["ollama_model"].strip()[:100]
        if "ai_provider" in data:
            provider = str(data["ai_provider"])
            if provider in ("auto", "gemini", "ollama", "demo"):
                update["ai_provider"] = provider
        if "watermark_enabled" in data:
            update["watermark_enabled"] = bool(data["watermark_enabled"])
        if "watermark_text" in data:
            update["watermark_text"] = str(data["watermark_text"]).strip()[:80]
        if "watermark_opacity" in data:
            try:
                update["watermark_opacity"] = max(0.05, min(1.0, float(data["watermark_opacity"])))
            except (TypeError, ValueError):
                raise ValueError("Opacity watermark harus berupa angka 0.05–1.00.")
        if "watermark_position" in data:
            position = str(data["watermark_position"])
            if position in ("top-left", "top-right", "bottom-left", "bottom-right", "center"):
                update["watermark_position"] = position
        cfg = studio.save_config(update)
        has_key = bool((cfg.get("gemini_api_key") or "").strip())
        models = list(studio.FALLBACK_MODELS)
        if cfg["gemini_model"] not in models:
            models.insert(0, cfg["gemini_model"])
        return self.send_json({
            "ok": True,
            "settings": {
                "model": cfg["gemini_model"],
                "has_key": has_key,
                "masked_key": studio.mask_key(cfg.get("gemini_api_key") or ""),
                "models": models,
                "token_limit": studio.token_limit(cfg),
                "watermark_enabled": bool(cfg.get("watermark_enabled", True)),
                "watermark_text": str(cfg.get("watermark_text") or "Sovereign Studio"),
                "watermark_opacity": float(cfg.get("watermark_opacity", 0.42)),
                "watermark_position": str(cfg.get("watermark_position") or "bottom-right"),
                "ollama_model": str(cfg.get("ollama_model") or "llama3.2"),
                "ai_provider": str(cfg.get("ai_provider") or "auto"),
                "ollama": studio.detect_ollama(),
            },
            "tokens": studio.token_state(cfg),
        })

    def _post_ideas(self):
        data = self.read_json()
        try:
            topic = studio.validate_topic(data.get("topic"))
        except ValueError as e:
            return self.send_error_json(400, str(e))
        lang = data.get("language") if data.get("language") in ("id", "en") else "id"
        cfg = studio.load_config()
        api_key = (cfg.get("gemini_api_key") or "").strip()
        model = cfg.get("gemini_model") or studio.DEFAULT_CONFIG["gemini_model"]
        demo = not api_key
        if demo and studio.detect_ollama()["available"]:
            demo = True
            local_ai = True
        else:
            local_ai = False
        try:
            if not demo:
                studio.require_token(cfg)
            ideas = studio.generate_ideas(topic, lang, demo, api_key, model)
            tokens = studio.use_token(cfg) if not demo else studio.token_state(cfg)
        except studio.TokenExhausted as e:
            return self.send_json({"ok": False, "error": str(e), "tokens": e.state}, 429)
        except RuntimeError as e:
            return self.send_json({"ok": False, "error": str(e), "tokens": studio.token_state(cfg)}, 502)
        return self.send_json({
            "ok": True,
            "ideas": ideas,
            "demo": False if local_ai else demo,
            "ai_provider": "ollama" if local_ai else ("gemini" if api_key else "demo"),
            "tokens": tokens,
        })

    def _post_draft(self):
        data = self.read_json()
        cfg = studio.load_config()
        api_key = (cfg.get("gemini_api_key") or "").strip()
        model = cfg.get("gemini_model") or studio.DEFAULT_CONFIG["gemini_model"]
        demo = not api_key
        try:
            checked = studio.validate_draft_params(data)
            if not demo:
                studio.require_token(cfg)
            params = dict(data)
            params.update(checked)
            draft = studio.build_draft(params, cfg)
            tokens = studio.use_token(cfg) if not demo else studio.token_state(cfg)
        except studio.TokenExhausted as e:
            return self.send_json({"ok": False, "error": str(e), "tokens": e.state}, 429)
        except ValueError as e:
            return self.send_error_json(400, str(e))
        except RuntimeError as e:
            return self.send_json({"ok": False, "error": str(e), "tokens": studio.token_state(cfg)}, 502)
        return self.send_json({"ok": True, "draft": draft, "demo": draft.get("demo", demo), "tokens": tokens})

    def _post_preview(self):
        data = self.read_json()
        try:
            result = studio.render_preview_images(data)
        except Exception as e:
            return self.send_error_json(500, "Gagal membuat pratinjau: %s" % e)
        return self.send_json({"ok": True, **result})

    def _post_blender_preview(self):
        data = self.read_json()
        output_dir = os.path.join(studio.projects_dir(), "_blender_preview")
        try:
            result = studio.render_preview(output_dir, 1920, 1080, 24)
        except Exception as e:
            return self.send_error_json(500, "Gagal menjalankan Blender: %s" % e)
        return self.send_json({"ok": bool(result.get("ok")), **result})

    def _post_theme_assets(self):
        data = self.read_json()
        theme_id = data.get("theme_id") if isinstance(data.get("theme_id"), str) else None
        try:
            result = studio.generate_theme_assets(theme_id)
        except Exception as e:
            return self.send_error_json(500, "Gagal membuat gambar gaya visual: %s" % e)
        return self.send_json(result)

    def _post_job(self):
        data = self.read_json()
        params = data.get("params") if isinstance(data.get("params"), dict) else data
        try:
            params = studio.validate_params(params)
        except ValueError as e:
            return self.send_error_json(400, str(e))
        job = studio.create_job(params)
        studio.job_log(job, "Job dibuat, menunggu antrean.")
        studio.start_job(job, params)
        return self.send_json({"ok": True, "job": studio.job_snapshot(job)})


class StudioHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second process bind the same port, which
    # leads to duplicate servers on 8770; only allow it where it means TIME_WAIT reuse.
    allow_reuse_address = os.name != "nt"


def create_server(preferred_port=None):
    lan_mode = os.environ.get("SOVEREIGN_STUDIO_LAN", "").strip() == "1"
    host = os.environ.get("SOVEREIGN_STUDIO_HOST") or "127.0.0.1"
    if lan_mode:
        if host in ("127.0.0.1", "::1", "localhost"):
            raise RuntimeError("Mode LAN memerlukan SOVEREIGN_STUDIO_HOST=0.0.0.0.")
        if not auth.enabled():
            raise RuntimeError("Mode LAN memerlukan autentikasi.")
        database_url = os.environ.get("DATABASE_URL", "").strip()
        database_path = database_url[len("sqlite:///"):].strip() if database_url.startswith("sqlite:///") else ""
        if not database_path or database_path == ":memory:":
            raise RuntimeError("Mode LAN memerlukan DATABASE_URL SQLite lokal yang persisten.")
    auth.initialize()
    studio.ensure_dirs()
    port = preferred_port or int(
        os.environ.get("PORT")
        or os.environ.get("SOVEREIGN_STUDIO_PORT")
        or 8770
    )
    last_err = None
    for p in range(port, port + (1 if lan_mode else 30)):
        try:
            srv = StudioHTTPServer((host, p), Handler)
            try:
                studio.recover_queued_jobs()
            except Exception:
                srv.server_close()
                raise
            return srv, p
        except OSError as e:
            last_err = e
            if preferred_port:
                break
    raise RuntimeError("Tidak bisa membuka port %d: %s" % (port, last_err))


if __name__ == "__main__":
    srv, srv_port = create_server()
    print("Sovereign Studio berjalan di http://127.0.0.1:%d/" % srv_port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
