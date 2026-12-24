import json
import os
import re
import subprocess
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("SOVEREIGN_STUDIO_DATA") or os.path.join(APP_DIR, "data")
PID_PATHS = (
    os.path.join(DATA_DIR, "server.pid"),
    os.path.join(DATA_DIR, "server-lan.pid"),
)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_python(pid):
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "PID eq %s" % pid, "/FO", "CSV", "/NH"],
            capture_output=True, text=True, creationflags=NO_WINDOW, timeout=10,
        )
        return "python" in (out.stdout or "").lower()
    except Exception:
        return False


def kill(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)


def scan_pid_file():
    pids = set()
    for pid_path in PID_PATHS:
        try:
            with open(pid_path, "r", encoding="utf-8") as f:
                info = json.load(f)
            pid = int(info.get("pid"))
            if pid > 0 and is_python(pid):
                pids.add(pid)
        except (OSError, ValueError, TypeError):
            pass
    return pids


def scan_ports():
    pids = set()
    try:
        out = subprocess.check_output(["netstat", "-ano", "-p", "TCP"], text=True,
                                      errors="replace", creationflags=NO_WINDOW, timeout=15)
    except Exception:
        return pids
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3].upper() == "LISTENING":
            if re.search(r"(?:127\.0\.0\.1|0\.0\.0\.0):87[7-9]\d$", parts[1]):
                try:
                    pid = int(parts[4])
                except ValueError:
                    continue
                if is_python(pid):
                    pids.add(pid)
    return pids


def main():
    pids = scan_pid_file() | scan_ports()
    if not pids:
        print("Tidak ada Sovereign Studio yang sedang berjalan.")
    else:
        for pid in sorted(pids):
            kill(pid)
        print("Sovereign Studio dihentikan (PID: %s)." % ", ".join(str(p) for p in sorted(pids)))
    for pid_path in PID_PATHS:
        try:
            if os.path.exists(pid_path):
                os.remove(pid_path)
        except OSError:
            pass


if __name__ == "__main__":
    main()
