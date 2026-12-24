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

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import server

APP_ID = server.APP_ID
DATA_DIR = Path(server.studio.DATA_DIR)
LOG_PATH = DATA_DIR / ("server-lan.log" if os.environ.get("SOVEREIGN_STUDIO_LAN") == "1" else "server.log")
WINDOW_SIZE = "1280,900"
_LOCK_HANDLE = None


def _lan_mode():
    return os.environ.get("SOVEREIGN_STUDIO_LAN", "").strip() == "1"


def _state_paths():
    suffix = "-lan" if _lan_mode() else ""
    return DATA_DIR / ("server%s.pid" % suffix), DATA_DIR / ("server%s.lock" % suffix)


def _log(line):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except OSError:
        pass


def _health(port, timeout=1.0, expected_mode=None):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/health" % port, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("app") == APP_ID and (
            expected_mode is None or data.get("network_mode") == expected_mode
        )
    except Exception:
        return False


def _acquire_lock():
    # One launcher instance per data dir; a second run exits instead of opening
    # another port, even when both are double-clicked at the same moment.
    global _LOCK_HANDLE
    _, lock_path = _state_paths()
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        f = open(lock_path, "a+")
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
    mode = "lan" if _lan_mode() else "local"
    return _port_open(port) and _health(port, expected_mode=mode)


def find_running():
    candidates = []
    pid_path, _ = _state_paths()
    try:
        info = json.loads(pid_path.read_text(encoding="utf-8"))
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
        profile_dir = DATA_DIR / ("app_profile_lan" if _lan_mode() else "app_profile")
        try:
            profile_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        # A dedicated profile keeps the window flags (autoplay, language) active
        # even when the user's normal Chrome/Edge is already running.
        args = [
            exe,
            "--app=%s" % url,
            "--window-size=%s" % WINDOW_SIZE,
            "--user-data-dir=%s" % str(profile_dir),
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


def main():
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
        if _lan_mode():
            print("Mode LAN gagal dimulai: %s" % e, file=sys.stderr)
            return 1
        return 0
    url = "http://127.0.0.1:%d/" % port
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        pid_path, _ = _state_paths()
        pid_path.write_text(json.dumps({"pid": os.getpid(), "port": port}), encoding="utf-8")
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
            pid_path, _ = _state_paths()
            pid_path.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main() or 0)
