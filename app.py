#!/usr/bin/env python3
"""Sovereign Studio - desktop launcher (starts the local server and opens the app window)."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import server

APP_ID = server.APP_ID
DATA_DIR = Path(server.studio.DATA_DIR)
PID_PATH = DATA_DIR / "server.pid"
LOG_PATH = DATA_DIR / "server.log"
LOCK_PATH = DATA_DIR / "server.lock"
WINDOW_SIZE = "1280,900"
PROFILE_DIR = DATA_DIR / "app_profile"
_LOCK_HANDLE = None


def _log(line):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except OSError:
        pass


def _health(port, timeout=1.0):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/health" % port, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("app") == APP_ID
    except Exception:
        return False


def _acquire_lock():
    # One launcher instance per data dir; a second run exits instead of opening
    # another port, even when both are double-clicked at the same moment.
    global _LOCK_HANDLE
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        f = open(LOCK_PATH, "a+")
    except OSError:
        return True
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _LOCK_HANDLE = f
    return True


def _port_open(port, timeout=0.1):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
    finally:
        s.close()


def _is_app(port):
    return _port_open(port) and _health(port)


def find_running():
    candidates = []
    try:
        info = json.loads(PID_PATH.read_text(encoding="utf-8"))
        candidates.append(int(info.get("port") or 8770))
    except Exception:
        pass
    for p in range(8770, 8800):
        if p not in candidates:
            candidates.append(p)
    if candidates and _is_app(candidates[0]):
        return candidates[0]
    rest = candidates[1:]
    if not rest:
        return None
    # probe the remaining ports in parallel; a closed local port takes ~1s on
    # Windows, so a sequential scan of 30 ports would stall startup for ~30s.
    with ThreadPoolExecutor(max_workers=len(rest)) as ex:
        for port, ok in zip(rest, ex.map(_is_app, rest)):
            if ok:
                return port
    return None


def find_browser():
    roots = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("LOCALAPPDATA", ""),
    ]
    rels = [
        os.path.join("Google", "Chrome", "Application", "chrome.exe"),
        os.path.join("Microsoft", "Edge", "Application", "msedge.exe"),
    ]
    for root in roots:
        if not root:
            continue
        for rel in rels:
            exe = os.path.join(root, rel)
            if os.path.exists(exe):
                return exe
    return None


def open_app_window(url):
    if os.environ.get("SOVEREIGN_STUDIO_NO_BROWSER") == "1":
        return
    exe = find_browser()
    if exe:
        try:
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        # A dedicated profile keeps the window flags (autoplay, language) active
        # even when the user's normal Chrome/Edge is already running.
        args = [
            exe,
            "--app=%s" % url,
            "--window-size=%s" % WINDOW_SIZE,
            "--user-data-dir=%s" % str(PROFILE_DIR),
            "--autoplay-policy=no-user-gesture-required",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            "--disable-features=Translate,TranslateUI",
            "--lang=id",
        ]
        try:
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except Exception as e:
            _log("app window failed: %r" % (e,))
    try:
        webbrowser.open(url)
    except Exception as e:
        _log("webbrowser.open failed: %r" % (e,))


def _configured_public_url():
    value = os.environ.get("SOVEREIGN_STUDIO_PUBLIC_URL", "").strip()
    if not value:
        try:
            value = (DATA_DIR / "public_url.txt").read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return ""
        except OSError as exc:
            raise ValueError("Tidak dapat membaca data/public_url.txt") from exc
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        parsed.port
    except ValueError as exc:
        raise ValueError("URL server publik tidak valid") from exc
    if (
        parsed.scheme.lower() != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or any(char.isspace() for char in value)
    ):
        raise ValueError("URL server publik harus berupa URL HTTPS tanpa kredensial")
    return value.rstrip("/")


def main():
    try:
        public_url = _configured_public_url()
    except ValueError as e:
        _log("launcher error: %s" % e)
        return
    if public_url:
        _log("opening public server at %s" % public_url)
        open_app_window(public_url)
        return
    try:
        port = find_running()
        if port:
            open_app_window("http://127.0.0.1:%d/" % port)
            return
        if not _acquire_lock():
            deadline = time.time() + 20
            while time.time() < deadline:
                port = find_running()
                if port:
                    open_app_window("http://127.0.0.1:%d/" % port)
                    return
                time.sleep(0.25)
            _log("launcher error: another instance is starting but never became ready")
            return
        # re-check after taking the lock: a previous server may have finished starting
        port = find_running()
        if port:
            open_app_window("http://127.0.0.1:%d/" % port)
            return
        httpd, port = server.create_server()
    except Exception as e:
        _log("launcher error: %r" % (e,))
        return
    url = "http://127.0.0.1:%d/" % port
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        PID_PATH.write_text(json.dumps({"pid": os.getpid(), "port": port}), encoding="utf-8")
    except OSError:
        pass
    _log("started on %s (pid %d)" % (url, os.getpid()))

    def _open_when_ready():
        t0 = time.time()
        while time.time() - t0 < 15:
            if _health(port):
                open_app_window(url)
                return
            time.sleep(0.15)

    if os.environ.get("SOVEREIGN_STUDIO_NO_BROWSER") != "1":
        threading.Thread(target=_open_when_ready, daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        try:
            PID_PATH.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
