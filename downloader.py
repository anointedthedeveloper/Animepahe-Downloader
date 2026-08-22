import os
import re
import sys
import time
import ctypes
import threading
import session as _sess


# ── sleep prevention (Windows only) ──────────────────────────────────────────

_ES_CONTINUOUS       = 0x80000000
_ES_SYSTEM_REQUIRED  = 0x00000001

def prevent_sleep():
    if sys.platform == "win32":
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(
                _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
        except Exception:
            pass

def allow_sleep():
    if sys.platform == "win32":
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
        except Exception:
            pass

CHUNK       = 1024 * 256  # 256 KB chunks
MAX_RETRIES = 5
BACKOFF     = [2, 4, 8, 16, 16]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/138.0.0.0 Safari/537.36"
)


def _filename_from_url(url: str, fallback: str) -> str:
    from urllib.parse import urlparse, parse_qs
    qs = parse_qs(urlparse(url).query)
    if "file" in qs:
        return qs["file"][0]
    seg = urlparse(url).path.rstrip("/").split("/")[-1]
    if seg and "." in seg:
        return seg
    return fallback


def download(
    url: str,
    referer: str,
    dest_dir: str,
    filename: str = "",
    on_progress=None,
    stop_flag=None,
) -> str:
    def _stopped():
        if stop_flag is None:
            return False
        if callable(stop_flag) and not isinstance(stop_flag, threading.Event):
            return stop_flag()
        return stop_flag.is_set()

    os.makedirs(dest_dir, exist_ok=True)

    if not filename:
        filename = _filename_from_url(url, f"download_{int(time.time())}.mp4")

    filepath = os.path.join(dest_dir, filename)
    tmp_path = filepath + ".part"

    import tls_client as _tls

    agent = _sess._solved_ua or UA

    for attempt in range(MAX_RETRIES):
        if _stopped():
            raise InterruptedError("Download cancelled")

        existing = os.path.getsize(tmp_path) if os.path.exists(tmp_path) else 0

        try:
            s = _tls.Session(client_identifier="chrome_131", random_tls_extension_order=True)
            headers = {
                "User-Agent": agent,
                "Referer": referer,
                "Accept": "*/*",
                "Accept-Language": "en-US,en;q=0.9",
            }
            if existing > 0:
                headers["Range"] = f"bytes={existing}-"

            r = s.get(url, headers=headers, allow_redirects=True, timeout_seconds=60)

            if r.status_code not in (200, 206):
                snippet = r.text[:300] if r.text else ""
                raise RuntimeError(f"CDN returned {r.status_code}: {snippet}")

            content = r.content
            total   = existing + len(content)

            # Get Content-Length from headers for progress
            cl = r.headers.get("content-length") or r.headers.get("Content-Length", "0")
            try:
                total_size = int(cl) + existing
            except Exception:
                total_size = total

            mode = "ab" if existing > 0 and r.status_code == 206 else "wb"
            with open(tmp_path, mode) as f:
                # Write in chunks so we can report progress and check stop_flag
                written = existing
                chunk_size = CHUNK
                for i in range(0, len(content), chunk_size):
                    if _stopped():
                        raise InterruptedError("Download cancelled")
                    chunk = content[i:i + chunk_size]
                    f.write(chunk)
                    written += len(chunk)
                    if on_progress:
                        on_progress(written, total_size or written, 0, 0)

            final_size = os.path.getsize(tmp_path)

            if final_size < 50_000:
                snippet = open(tmp_path, "rb").read(300).decode("utf-8", errors="replace")
                raise RuntimeError(f"File only {final_size} bytes — error page: {snippet[:200]}")

            if on_progress:
                on_progress(final_size, final_size, 0, 0)

            os.replace(tmp_path, filepath)
            return filepath

        except InterruptedError:
            raise
        except RuntimeError:
            raise
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep(BACKOFF[attempt])
                continue
            raise RuntimeError(f"Download failed after {MAX_RETRIES} attempts: {e}")

    raise RuntimeError("Download failed after all retries")
