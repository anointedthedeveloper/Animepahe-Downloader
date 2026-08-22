"""
flaresolverr.py — FlareSolverr integration with auto-kill & retry logic.
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error

FLARESOLVERR_URL = "http://localhost:8191/v1"

# When frozen, fs/ is next to the .exe, not inside _MEIPASS
if getattr(sys, "frozen", False):
    _HERE = os.path.dirname(sys.executable)
else:
    _HERE = os.path.dirname(os.path.abspath(__file__))

_EXE_CANDIDATES = [
    os.path.join(_HERE, "fs", "flaresolverr.exe"),
    os.path.join(_HERE, "fs", "flaresolverr"),
    os.path.join(_HERE, "flaresolverr_bin", "flaresolverr.exe"),
    os.path.join(_HERE, "flaresolverr_bin", "flaresolverr"),
]
FLARESOLVERR_EXE = next(
    (p for p in _EXE_CANDIDATES if os.path.isfile(p)), _EXE_CANDIDATES[0])

_process: subprocess.Popen | None = None
_fs_sessions: dict = {}   # domain_key → session_id  (one browser tab per domain)
_fs_locks:    dict = {}   # domain_key → threading.Lock

import threading as _threading

def _domain_key(url: str) -> str:
    return "kwik" if "kwik" in url else "animepahe"

log_callback = None

def set_log_callback(cb):
    global log_callback
    log_callback = cb

def log(msg: str):
    if log_callback:
        log_callback(msg)
    else:
        print(msg)


def is_running() -> bool:
    """Check if FlareSolverr is running by hitting the /health or root endpoint."""
    for url in ("http://localhost:8191/health", "http://localhost:8191/"):
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=3) as r:
                if r.status < 500:
                    return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return True
        except Exception:
            pass
    return False


def _kill_stale():
    """Kill any process holding port 8191 (flaresolverr or chromium/chrome)."""
    log("Killing stale processes on port 8191...")
    _nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.run(
            ["powershell", "-Command",
             "Get-NetTCPConnection -LocalPort 8191 -ErrorAction SilentlyContinue "
             "| Select-Object -ExpandProperty OwningProcess "
             "| ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }"],
            capture_output=True, timeout=10, creationflags=_nw,
        )
    except Exception:
        pass

    for name in ["flaresolverr.exe", "chromedriver.exe"]:
        try:
            subprocess.run(
                ["taskkill", "/F", "/IM", name],
                capture_output=True, timeout=5, creationflags=_nw,
            )
        except Exception:
            pass

    time.sleep(2)


def launch() -> bool:
    """
    Start flaresolverr.exe. If port 8191 is busy, kill the occupant and retry.
    Returns True if FlareSolverr becomes available, False otherwise.
    """
    global _process

    if is_running():
        log("FlareSolverr already running on port 8191.")
        return True

    exe = next((p for p in _EXE_CANDIDATES if os.path.isfile(p)), "")
    if not exe:
        log(
            "FlareSolverr executable not found.\n"
            f"Place flaresolverr.exe inside the 'fs/' folder:\n"
            f"  {os.path.join(_HERE, 'fs', 'flaresolverr.exe')}\n"
            "Download from: https://github.com/FlareSolverr/FlareSolverr/releases"
        )
        return False

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    for attempt in range(1, 4):
        log(f"Starting FlareSolverr (attempt {attempt})...")
        try:
            _process = subprocess.Popen(
                [exe, "--max-timeout", "180000"],
                cwd=os.path.dirname(exe),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
        except Exception as e:
            log(f"Failed to start FlareSolverr: {e}")
            return False

        for _ in range(60):  # wait up to 30s
            time.sleep(0.5)
            if is_running():
                log("FlareSolverr started successfully on port 8191.")
                return True

        log(f"Attempt {attempt}: FlareSolverr did not respond. Killing stale processes...")
        _kill_stale()
        if _process:
            try:
                _process.kill()
            except Exception:
                pass
            _process = None

    log("FlareSolverr failed to start after retries.")
    return False


def shutdown():
    global _process
    destroy_all_sessions()
    if _process is not None:
        try:
            _process.terminate()
            _process.wait(timeout=5)
        except Exception:
            try:
                _process.kill()
            except Exception:
                pass
        _process = None
        log("FlareSolverr process terminated.")


def request_get(url: str, session_id: str = None) -> dict:
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": 180000,
    }
    if session_id:
        payload["session"] = session_id

    log(f"FlareSolverr request => POST /v1 url={url}")
    data = json.dumps(payload).encode("utf-8")
    req  = urllib.request.Request(
        FLARESOLVERR_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        start_time = time.monotonic()
        with urllib.request.urlopen(req, timeout=210) as resp:
            body = resp.read().decode("utf-8")
            elapsed = time.monotonic() - start_time
            res_data = json.loads(body)
            status = res_data.get("status")
            msg = res_data.get("message", "")
            log(f"FlareSolverr response => status={status} ({msg}) solved in {elapsed:.1f}s")
            return res_data
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            res_data = json.loads(body)
            msg = res_data.get("message", body)
        except Exception:
            msg = body
        err_msg = f"FlareSolverr HTTP {e.code}: {msg}"
        log(err_msg)
        raise RuntimeError(err_msg)
    except ConnectionRefusedError:
        err_msg = (
            "FlareSolverr is not running.\n"
            "Start it with:\n"
            "  flaresolverr.exe --max-timeout 180000"
        )
        log(err_msg)
        raise RuntimeError(err_msg)
    except Exception as e:
        log(f"FlareSolverr connection error: {e}")
        raise e


def _session_cmd(cmd: str, session_id: str = None) -> dict:
    payload = {"cmd": cmd, "maxTimeout": 60000}
    if session_id:
        payload["session"] = session_id
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        FLARESOLVERR_URL, data=data,
        headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=70) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_or_create_session(url: str = "") -> str:
    """Return a per-domain persistent FlareSolverr session ID."""
    key = _domain_key(url)
    lock = _fs_locks.setdefault(key, _threading.Lock())
    with lock:
        if key in _fs_sessions:
            return _fs_sessions[key]
        try:
            res = _session_cmd("sessions.create")
            sid = res.get("session", "")
            _fs_sessions[key] = sid
            log(f"Created FlareSolverr session [{key}]: {sid}")
            return sid
        except Exception as e:
            log(f"Could not create FlareSolverr session [{key}]: {e}")
            return ""


def destroy_session(url: str = ""):
    key = _domain_key(url)
    sid = _fs_sessions.pop(key, None)
    if sid:
        try:
            _session_cmd("sessions.destroy", sid)
        except Exception:
            pass


def destroy_all_sessions():
    for key in list(_fs_sessions.keys()):
        destroy_session(key)


def get_cookies(url: str) -> dict:
    resp = request_get(url)
    if resp.get("status") != "ok":
        raise RuntimeError(f"FlareSolverr failed: {resp.get('message', 'unknown error')}")
    cookies = {}
    for c in resp.get("solution", {}).get("cookies", []):
        cookies[c["name"]] = c["value"]
    return cookies


def fetch(url: str, session_id: str = None) -> tuple:
    resp = request_get(url, session_id=session_id)
    if resp.get("status") != "ok":
        raise RuntimeError(f"FlareSolverr failed: {resp.get('message', 'unknown error')}")
    sol         = resp.get("solution", {})
    status_code = sol.get("status", 200)
    html        = sol.get("response", "")
    cookies     = {c["name"]: c["value"] for c in sol.get("cookies", [])}
    user_agent  = sol.get("userAgent", "")
    return status_code, html, cookies, user_agent
