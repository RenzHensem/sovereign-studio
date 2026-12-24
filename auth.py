import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager


SESSION_TTL_SECONDS = 7 * 24 * 60 * 60
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_RATE_LOCK = threading.Lock()
_RATE_ATTEMPTS = {}


def enabled():
    return os.environ.get("SOVEREIGN_STUDIO_AUTH_REQUIRED", "").strip().lower() in ("1", "true", "yes")


def is_database_error(exc):
    if isinstance(exc, sqlite3.Error):
        return True
    try:
        import psycopg
    except ImportError:
        return False
    return isinstance(exc, psycopg.Error)


def _database_url():
    url = os.environ.get("DATABASE_URL", "").strip()
    if enabled() and not url:
        raise RuntimeError("DATABASE_URL wajib diatur saat autentikasi cloud aktif.")
    return url


@contextmanager
def _connect():
    url = _database_url()
    if url.startswith("sqlite:///"):
        path = url[len("sqlite:///"):]
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(path, timeout=15)
        conn.execute("PRAGMA foreign_keys = ON")
    elif url.startswith(("postgres://", "postgresql://")):
        import psycopg
        from psycopg.rows import tuple_row

        conninfo = "postgresql://" + url[len("postgres://"):] if url.startswith("postgres://") else url
        conn = psycopg.connect(conninfo, row_factory=tuple_row)
    elif enabled():
        raise RuntimeError("DATABASE_URL harus memakai PostgreSQL atau SQLite.")
    else:
        conn = sqlite3.connect(":memory:")
    try:
        yield conn
    finally:
        conn.close()


def _execute(conn, statement, params=()):
    if not isinstance(conn, sqlite3.Connection):
        statement = statement.replace("?", "%s")
    return conn.execute(statement, params)


def initialize():
    if not enabled():
        return
    with _connect() as conn:
        _execute(
            conn,
            "CREATE TABLE IF NOT EXISTS ss_users ("
            "id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at REAL NOT NULL)"
        )
        _execute(
            conn,
            "CREATE TABLE IF NOT EXISTS ss_sessions ("
            "token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES ss_users(id) ON DELETE CASCADE, "
            "csrf_token TEXT NOT NULL, expires_at REAL NOT NULL)"
        )
        _execute(conn, "CREATE INDEX IF NOT EXISTS ss_sessions_expiry_idx ON ss_sessions(expires_at)")
        _execute(
            conn,
            "CREATE TABLE IF NOT EXISTS ss_jobs ("
            "id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES ss_users(id) ON DELETE CASCADE, "
            "params_json TEXT NOT NULL, status TEXT NOT NULL, progress INTEGER NOT NULL, stage TEXT NOT NULL, "
            "logs_json TEXT NOT NULL, title TEXT NOT NULL, project_json TEXT, error TEXT, "
            "created_at REAL NOT NULL, updated_at REAL NOT NULL)"
        )
        _execute(conn, "CREATE INDEX IF NOT EXISTS ss_jobs_user_idx ON ss_jobs(user_id, created_at)")
        _execute(conn, "DELETE FROM ss_sessions WHERE expires_at <= ?", (time.time(),))
        _execute(
            conn,
            "UPDATE ss_jobs SET status = ?, stage = ?, error = ?, updated_at = ? WHERE status = ?",
            ("error", "Render terhenti", "Server dimulai ulang saat render berlangsung; jalankan ulang pekerjaan ini.",
             time.time(), "running"),
        )
        conn.commit()


def check_database():
    if not enabled():
        return True
    with _connect() as conn:
        _execute(conn, "SELECT 1").fetchone()
    return True


def _hash_password(password):
    salt = secrets.token_bytes(16)
    value = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=64)
    return "scrypt$16384$8$1$%s$%s" % (
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(value).decode("ascii"),
    )


def _verify_password(password, encoded):
    try:
        algorithm, n, r, p, salt_text, expected_text = encoded.split("$")
        if algorithm != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(expected_text.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, UnicodeEncodeError):
        return False
    return hmac.compare_digest(actual, expected)


_DUMMY_PASSWORD_HASH = _hash_password("dummy-password-hash")


def rate_limit_remaining(key, maximum=10, window_seconds=900):
    now = time.time()
    with _RATE_LOCK:
        recent = [attempt for attempt in _RATE_ATTEMPTS.get(key, []) if now - attempt < window_seconds]
        if recent:
            _RATE_ATTEMPTS[key] = recent
        else:
            _RATE_ATTEMPTS.pop(key, None)
        if len(recent) < maximum:
            return 0
        return max(1, int(window_seconds - (now - recent[0])))


def record_auth_attempt(key):
    now = time.time()
    with _RATE_LOCK:
        if key not in _RATE_ATTEMPTS and len(_RATE_ATTEMPTS) >= 10000:
            oldest = min(_RATE_ATTEMPTS, key=lambda item: _RATE_ATTEMPTS[item][-1])
            del _RATE_ATTEMPTS[oldest]
        _RATE_ATTEMPTS.setdefault(key, []).append(now)


def clear_auth_attempts(key):
    with _RATE_LOCK:
        _RATE_ATTEMPTS.pop(key, None)


def _issue_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    _execute(
        conn,
        "INSERT INTO ss_sessions (token_hash, user_id, csrf_token, expires_at) VALUES (?, ?, ?, ?)",
        (hashlib.sha256(token.encode("ascii")).hexdigest(), user_id, csrf_token, time.time() + SESSION_TTL_SECONDS),
    )
    return token, csrf_token


def register(email, password):
    email = str(email or "").strip().lower()
    password = str(password or "")
    if len(email) > 254 or not EMAIL_RE.fullmatch(email):
        raise ValueError("Masukkan alamat email yang valid.")
    if len(password) < 12 or len(password) > 128:
        raise ValueError("Kata sandi harus terdiri dari 12–128 karakter.")

    user_id = uuid.uuid4().hex
    password_hash = _hash_password(password)
    with _connect() as conn:
        try:
            _execute(
                conn,
                "INSERT INTO ss_users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user_id, email, password_hash, time.time()),
            )
        except sqlite3.IntegrityError:
            raise ValueError("Akun tidak dapat dibuat. Email mungkin sudah terdaftar.")
        except Exception as exc:
            try:
                import psycopg
            except ImportError:
                raise
            if isinstance(exc, psycopg.errors.UniqueViolation):
                raise ValueError("Akun tidak dapat dibuat. Email mungkin sudah terdaftar.") from exc
            raise
        token, csrf_token = _issue_session(conn, user_id)
        conn.commit()
    return {"id": user_id, "email": email}, token, csrf_token


def login(email, password):
    email = str(email or "").strip().lower()
    password = str(password or "")
    if len(password) > 128:
        raise ValueError("Email atau kata sandi salah.")
    with _connect() as conn:
        row = _execute(
            conn,
            "SELECT id, email, password_hash FROM ss_users WHERE email = ?",
            (email,),
        ).fetchone()
        if not row:
            _verify_password(password, _DUMMY_PASSWORD_HASH)
            raise ValueError("Email atau kata sandi salah.")
        if not _verify_password(password, row[2]):
            raise ValueError("Email atau kata sandi salah.")
        token, csrf_token = _issue_session(conn, row[0])
        conn.commit()
    return {"id": row[0], "email": row[1]}, token, csrf_token


def get_session(token):
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _connect() as conn:
        row = _execute(
            conn,
            "SELECT u.id, u.email, s.csrf_token FROM ss_sessions s "
            "JOIN ss_users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ?",
            (token_hash, time.time()),
        ).fetchone()
    if not row:
        return None
    return {"id": row[0], "email": row[1], "csrf": row[2]}


def revoke_session(token):
    if not token:
        return
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _connect() as conn:
        _execute(conn, "DELETE FROM ss_sessions WHERE token_hash = ?", (token_hash,))
        conn.commit()


def persist_job(job):
    if not job.get("owner_id"):
        return
    project_json = json.dumps(job["project"], ensure_ascii=False) if job.get("project") is not None else None
    values = (
        job["id"],
        job["owner_id"],
        json.dumps(job["params"], ensure_ascii=False),
        job["status"],
        int(job["progress"]),
        job["stage"],
        json.dumps(job["logs"], ensure_ascii=False),
        job["title"],
        project_json,
        job["error"],
        float(job["created_at"]),
        float(job["updated_at"]),
    )
    with _connect() as conn:
        _execute(
            conn,
            "INSERT INTO ss_jobs (id, user_id, params_json, status, progress, stage, logs_json, title, "
            "project_json, error, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET status = excluded.status, progress = excluded.progress, "
            "stage = excluded.stage, logs_json = excluded.logs_json, title = excluded.title, "
            "project_json = excluded.project_json, error = excluded.error, updated_at = excluded.updated_at",
            values,
        )
        conn.commit()


def load_job(job_id, user_id):
    if not user_id:
        return None
    with _connect() as conn:
        row = _execute(
            conn,
            "SELECT id, user_id, params_json, status, progress, stage, logs_json, title, project_json, error, "
            "created_at, updated_at FROM ss_jobs WHERE id = ? AND user_id = ?",
            (job_id, user_id),
        ).fetchone()
    if not row:
        return None
    try:
        return {
            "id": row[0],
            "owner_id": row[1],
            "params": json.loads(row[2]),
            "status": row[3],
            "progress": row[4],
            "stage": row[5],
            "logs": json.loads(row[6]),
            "title": row[7],
            "project": json.loads(row[8]) if row[8] else None,
            "error": row[9],
            "created_at": row[10],
            "updated_at": row[11],
            "cancel": threading.Event(),
        }
    except (TypeError, ValueError) as exc:
        raise RuntimeError("Data pekerjaan render tersimpan rusak.") from exc


def queued_jobs():
    with _connect() as conn:
        rows = _execute(
            conn,
            "SELECT id, user_id, params_json, status, progress, stage, logs_json, title, project_json, error, "
            "created_at, updated_at FROM ss_jobs WHERE status = ? ORDER BY created_at",
            ("queued",),
        ).fetchall()
    jobs = []
    for row in rows:
        try:
            jobs.append({
                "id": row[0],
                "owner_id": row[1],
                "params": json.loads(row[2]),
                "status": row[3],
                "progress": row[4],
                "stage": row[5],
                "logs": json.loads(row[6]),
                "title": row[7],
                "project": json.loads(row[8]) if row[8] else None,
                "error": row[9],
                "created_at": row[10],
                "updated_at": row[11],
                "cancel": threading.Event(),
            })
        except (TypeError, ValueError) as exc:
            raise RuntimeError("Data antrean render tersimpan rusak.") from exc
    return jobs


def claim_job(job_id, user_id):
    with _connect() as conn:
        cursor = _execute(
            conn,
            "UPDATE ss_jobs SET status = ?, stage = ?, updated_at = ? WHERE id = ? AND user_id = ? AND status = ?",
            ("running", "Memulai render", time.time(), job_id, user_id, "queued"),
        )
        conn.commit()
        return cursor.rowcount == 1
