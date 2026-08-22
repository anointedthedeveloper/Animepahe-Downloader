"""
session.py — HTTP with smart Cloudflare bypass.

Key design:
- solve_cf_once() uses FlareSolverr ONCE at app start to get cf_clearance
- ALL subsequent requests use tls-client (Chrome TLS fingerprint) with cached cookies (~0.5s)
- On 403: re-solve via FlareSolverr, retry with tls-client
- curl is kept for non-CF URLs and downloads
"""

import os, re, json, shutil, sqlite3, tempfile, subprocess, time, sys, threading

# On Windows PowerShell, 'curl' is an alias for Invoke-WebRequest.
# We must use 'curl.exe' to get the real curl binary.
_CURL = "curl.exe" if sys.platform == "win32" else "curl"
from pathlib import Path

# ── optional libs ─────────────────────────────────────────────────────────────

try:
    import cloudscraper as _cslib
    HAS_CLOUDSCRAPER = True
except ImportError:
    HAS_CLOUDSCRAPER = False

try:
    import browser as _browser
    HAS_BROWSER = _browser.HAS_SELENIUM
except ImportError:
    HAS_BROWSER = False

try:
    import flaresolverr as _fs_mod
    HAS_FLARESOLVERR = True
except ImportError:
    HAS_FLARESOLVERR = False

try:
    import undetected_chromedriver as _uc
    HAS_UC = True
except ImportError:
    HAS_UC = False

try:
    import tls_client as _tls
    HAS_TLS_CLIENT = True
except ImportError:
    HAS_TLS_CLIENT = False

# ── cookie cache ──────────────────────────────────────────────────────────────

_CACHE_FILE = Path(
    os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
) / "cookies_cache.json"
_cookie_cache: dict    = {}   # "animepahe" / "kwik" → {name: value}
_cookie_ts:    dict    = {}   # key → solved timestamp
_COOKIE_TTL            = 7200  # 2 hours
_solved_ua:    str     = ""

def _load_cache():
    global _cookie_cache, _cookie_ts, _solved_ua
    if _CACHE_FILE.exists():
        try:
            data = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
            _cookie_cache = data.get("cookies", {})
            _cookie_ts = data.get("timestamps", {})
            _solved_ua = data.get("ua", "")
            # Evict expired entries
            now = time.time()
            for k in list(_cookie_ts.keys()):
                if now - _cookie_ts[k] > _COOKIE_TTL:
                    _cookie_cache.pop(k, None)
                    _cookie_ts.pop(k, None)
        except Exception:
            pass

def _save_cache():
    try:
        data = {
            "cookies": _cookie_cache,
            "timestamps": _cookie_ts,
            "ua": _solved_ua
        }
        _CACHE_FILE.write_text(json.dumps(data), encoding="utf-8")
    except Exception as _e:
        print(f"[WARN] Cookie cache save failed: {_e}")

_load_cache()

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/138.0.0.0 Safari/537.36 Edg/138.0.0.0"
)

CHROME_COOKIE_DB = (
    Path(os.environ.get("LOCALAPPDATA", ""))
    / "Google/Chrome/User Data/Default/Network/Cookies"
)
CHROME_LOCAL_STATE = (
    Path(os.environ.get("LOCALAPPDATA", ""))
    / "Google/Chrome/User Data/Local State"
)


# ── Chrome cookie reader ──────────────────────────────────────────────────────

def _get_key() -> bytes:
    import base64
    try:
        import win32crypt
        raw = json.loads(CHROME_LOCAL_STATE.read_text(encoding="utf-8"))
        enc = base64.b64decode(raw["os_crypt"]["encrypted_key"])[5:]
        return win32crypt.CryptUnprotectData(enc, None, None, None, 0)[1]
    except Exception:
        return b""

def _decrypt(enc: bytes, key: bytes) -> str:
    if not enc:
        return ""
    try:
        if enc[:3] in (b"v10", b"v20"):
            if not key:
                return ""
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            return AESGCM(key).decrypt(enc[3:15], enc[15:], None).decode("utf-8", errors="replace")
        import win32crypt
        return win32crypt.CryptUnprotectData(enc, None, None, None, 0)[1].decode("utf-8", errors="replace")
    except Exception:
        return ""

def _chrome_cookies(domain_fragment: str) -> dict:
    if not CHROME_COOKIE_DB.exists():
        return {}
    tmp = tempfile.mktemp(suffix=".db")
    try:
        shutil.copy2(str(CHROME_COOKIE_DB), tmp)
    except Exception:
        try:
            with open(CHROME_COOKIE_DB, "rb") as f:
                with open(tmp, "wb") as g:
                    g.write(f.read())
        except Exception:
            return {}
    key = _get_key()
    result = {}
    try:
        conn = sqlite3.connect(tmp)
        rows = conn.execute(
            "SELECT name, encrypted_value FROM cookies WHERE host_key LIKE ?",
            (f"%{domain_fragment}%",)
        ).fetchall()
        conn.close()
        for name, enc_val in rows:
            val = _decrypt(bytes(enc_val), key)
            if val:
                result[name] = val
    except Exception:
        pass
    finally:
        try: os.unlink(tmp)
        except: pass
    return result

def _cookie_str_for(url: str) -> str:
    """Read Chrome cookies for this domain."""
    from urllib.parse import urlparse
    host = urlparse(url).hostname or ""
    frag = None
    for f in ("animepahe", "kwik", "pahe.win"):
        if f in host:
            frag = "kwik" if f == "pahe.win" else f
            break
    cookies = {"__ddg2_": ""}
    if frag:
        chrome = _chrome_cookies(frag)
        for name in ("cf_clearance", "__ddg1_", "__ddg2_"):
            if name in chrome:
                cookies[name] = chrome[name]
    return "; ".join(f"{k}={v}" for k, v in cookies.items())

# public alias used by kwik.py / downloader.py
_cookie_str_for = _cookie_str_for


# ── cache helpers ─────────────────────────────────────────────────────────────

def _cache_key(url: str) -> str:
    from urllib.parse import urlparse
    host = urlparse(url).hostname or url
    if "kwik" in host or "pahe.win" in host:
        return "kwik"
    if "animepahe" in host:
        return "animepahe"
    return host

def _get_cached(url: str) -> dict:
    key = _cache_key(url)
    if key in _cookie_cache:
        if (time.time() - _cookie_ts.get(key, 0)) < _COOKIE_TTL:
            cached = _cookie_cache[key]
            # Reject obviously fake/test cache entries
            cf = cached.get("cf_clearance", "")
            if cf and len(cf) < 20:
                return {}
            return cached
    return {}

def _set_cached(url: str, cookies: dict):
    key = _cache_key(url)
    _cookie_cache[key] = cookies
    _cookie_ts[key]    = time.time()
    _save_cache()

def clear_cache():
    _cookie_cache.clear()
    _cookie_ts.clear()
    _save_cache()

def _build_cookie_str(url: str) -> str:
    """Merge Chrome cookies + cached solved cookies."""
    merged = {}
    for part in _cookie_str_for(url).split("; "):
        if "=" in part:
            k, _, v = part.partition("=")
            merged[k.strip()] = v.strip()
    cached = _get_cached(url)
    for k, v in cached.items():
        if v:
            merged[k] = v
    return "; ".join(f"{k}={v}" for k, v in merged.items() if v)


# ── FlareSolverr: solve ONCE, cache cookies ───────────────────────────────────

log_callback = None

def set_log_callback(cb):
    global log_callback
    log_callback = cb
    if HAS_FLARESOLVERR and hasattr(_fs_mod, "set_log_callback"):
        _fs_mod.set_log_callback(cb)

def log(msg: str):
    if log_callback:
        log_callback(msg)
    else:
        print(msg)


def flaresolverr_running() -> bool:
    """Quick check if FlareSolverr is up (non-blocking, 2s timeout)."""
    if not HAS_FLARESOLVERR:
        return False
    return _fs_mod.is_running()

_fs_lock = threading.Lock()

# ── tls-client (fast Chrome-fingerprint requests) ────────────────────────────

_tls_sessions: dict = {}  # cache per hostname

def _is_cf_protected(url: str) -> bool:
    from urllib.parse import urlparse
    host = urlparse(url).hostname or ""
    # i.animepahe.pw is a CDN image server — not CF-protected, skip tls-client
    if host.startswith("i."):
        return False
    return "animepahe" in host or "pahe.win" in host or "kwik" in host

def _tls_request(url: str, method: str = "GET", headers: dict = None,
                 data: bytes = None, allow_redirects: bool = True) -> "CurlResponse":
    """Make request using tls-client (Chrome TLS fingerprint) with cached CF cookies."""
    from urllib.parse import urlparse
    host = urlparse(url).hostname or url
    if host not in _tls_sessions:
        s = _tls.Session(client_identifier="chrome_131", random_tls_extension_order=True)
        _tls_sessions[host] = s
    s = _tls_sessions[host]

    agent = _solved_ua or UA
    cached = _get_cached(url)
    _is_api = "/api?" in url or "/api/" in url

    # Determine if this is a cross-site navigation (e.g. animepahe → kwik)
    _caller_referer = (headers or {}).get("Referer", "") or (headers or {}).get("referer", "")
    from urllib.parse import urlparse as _up2
    _ref_host = _up2(_caller_referer).hostname or ""
    _cross_site = bool(_caller_referer) and _ref_host != host

    req_headers = {
        "User-Agent": agent,
        "Accept": "application/json, text/javascript, */*; q=0.01" if _is_api else "text/html,application/xhtml+xml,*/*;q=0.9",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Referer": _caller_referer if _cross_site else f"https://{host}/",
        "Sec-Fetch-Dest": "empty" if _is_api else "document",
        "Sec-Fetch-Mode": "cors" if _is_api else "navigate",
        "Sec-Fetch-Site": "cross-site" if _cross_site else "same-origin",
    }
    if not _cross_site:
        req_headers["Origin"] = f"https://{host}"
    if _is_api:
        req_headers["X-Requested-With"] = "XMLHttpRequest"
    if headers:
        req_headers.update({k: v for k, v in headers.items() if k.lower() != "cookie"})

    s.cookies.update(cached)

    try:
        if method.upper() == "POST":
            r = s.post(url, headers=req_headers, data=data,
                       allow_redirects=allow_redirects, timeout_seconds=60)
        else:
            r = s.get(url, headers=req_headers,
                      allow_redirects=allow_redirects, timeout_seconds=60)
        return CurlResponse(r.status_code, dict(r.headers), r.content, url)
    except Exception as e:
        raise RuntimeError(f"tls-client error: {e}")

def solve_cf_once(url="https://animepahe.pw", log_fn=None, force=False, log=None) -> bool:
    """
    Call FlareSolverr ONCE to get cf_clearance for the given url.
    Stores cookies in cache. Returns True on success.
    
    This should be called once at app start or on first 403.
    After this, all requests use fast curl with cached cookies.
    """
    global _solved_ua
    _log = log_fn or log or globals().get('log')
    if not HAS_FLARESOLVERR:
        _log("FlareSolverr library not available.")
        return False
    if not flaresolverr_running():
        _log("FlareSolverr is not running on http://localhost:8191")
        return False
    
    key = _cache_key(url)

    def _looks_real(cf: str) -> bool:
        """cf_clearance tokens are long URL-encoded strings, never short test values."""
        return bool(cf) and len(cf) > 20

    # Check if we already have valid cookies (even with force, check first)
    existing = _get_cached(url)
    if _looks_real(existing.get("cf_clearance", "")):
        if not force or (time.time() - _cookie_ts.get(key, 0)) < 30:
            return True

    with _fs_lock:
        # Double-check after acquiring lock
        existing = _get_cached(url)
        if _looks_real(existing.get("cf_clearance", "")):
            if not force or (time.time() - _cookie_ts.get(key, 0)) < 30:
                return True

        _log(f"Asking FlareSolverr to solve Cloudflare for {url} (this takes ~60-90s)…")

        try:
            session_id = _fs_mod.get_or_create_session(url) if HAS_FLARESOLVERR else None
            status, html, cookies, user_agent = _fs_mod.fetch(url, session_id=session_id or None)
            if user_agent:
                _solved_ua = user_agent
                _log(f"Captured FlareSolverr UA: {user_agent[:80]}")
            if cookies:
                _set_cached(url, cookies)
                _log(f"CF solved! Got {len(cookies)} cookies: {list(cookies.keys())}")
                _log(f"Cookie cache saved to: {_CACHE_FILE}")
                return True
            else:
                _log("FlareSolverr did not return cookies.")
                return False
        except Exception as e:
            _log(f"FlareSolverr error: {e}")
            return False

# ── curl (core request) ───────────────────────────────────────────────────────

def _curl(url: str, method: str = "GET", headers: dict = None,
          data: bytes = None, allow_redirects: bool = True) -> "CurlResponse":
    cookie_str = _build_cookie_str(url)
    agent = _solved_ua or UA

    # Use temp files to separate headers from body cleanly (avoids chunked-body corruption)
    import tempfile, os as _os
    hdr_fd, hdr_path = tempfile.mkstemp(suffix=".hdr")
    bod_fd, bod_path = tempfile.mkstemp(suffix=".body")
    _os.close(hdr_fd)
    _os.close(bod_fd)

    try:
        from urllib.parse import urlparse as _urlparse
        _host = _urlparse(url).hostname or ""
        _is_api = "/api?" in url or "/api/" in url
        cmd = [
            _CURL, "-s", "-S",
            "--compressed",
            "--max-time", "30", "--connect-timeout", "15",
            "-X", method.upper(),
            "-A", agent,
            "-H", f"Cookie: {cookie_str}",
            "-H", "Accept: application/json, text/javascript, */*; q=0.01" if _is_api else "Accept: text/html,application/xhtml+xml,application/json,*/*;q=0.9",
            "-H", "Accept-Language: en-US,en;q=0.9",
            "-H", "Accept-Encoding: gzip, deflate",
            "-H", "Connection: keep-alive",
            "-H", f"Origin: https://{_host}",
            "-H", f"Referer: https://{_host}/",
            "-H", "Sec-Fetch-Dest: empty" if _is_api else "Sec-Fetch-Dest: document",
            "-H", "Sec-Fetch-Mode: cors" if _is_api else "Sec-Fetch-Mode: navigate",
            "-H", "Sec-Fetch-Site: same-origin",
            "-H", "X-Requested-With: XMLHttpRequest" if _is_api else "Cache-Control: max-age=0",
            "-D", hdr_path,
            "-o", bod_path,
        ]
        if not allow_redirects:
            cmd.append("--no-location")
        else:
            cmd += ["-L", "--max-redirs", "5"]

        if headers:
            for k, v in headers.items():
                if k.lower() != "cookie":
                    cmd += ["-H", f"{k}: {v}"]

        if data:
            cmd += ["--data-binary", "@-"]

        cmd.append(url)

        _no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.run(cmd, input=data, capture_output=True,
                           timeout=35, creationflags=_no_window)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"curl timed out for {url}")
        except FileNotFoundError:
            raise RuntimeError("curl.exe not found — install curl and add to PATH")

        # Read headers and body from separate files
        try:
            raw_hdrs = open(hdr_path, "rb").read()
        except Exception:
            raw_hdrs = b""
        try:
            body = open(bod_path, "rb").read()
        except Exception:
            body = b""

        return _parse_curl_headers(raw_hdrs, body, url)
    finally:
        for p in (hdr_path, bod_path):
            try: _os.unlink(p)
            except: pass


# ── public request function ───────────────────────────────────────────────────

def request(
    method: str,
    url: str,
    headers: dict = None,
    data: bytes = None,
    allow_redirects: bool = True,
    use_cloudscraper: bool = False,
    use_browser: bool = False,
    browser_type: str = "chrome",
    browser_headless: bool = True,
    browser_incognito: bool = False,
    use_flaresolverr: bool = False,
    stop_flag = None,
) -> "CurlResponse":
    """
    Fast path: curl with cached cookies.
    On 403: re-solve once via FlareSolverr, retry.
    """
    if stop_flag and stop_flag():
        raise InterruptedError("Request cancelled")

    # Fast path: tls-client with Chrome fingerprint + cached CF cookies (~0.5s)
    if HAS_TLS_CLIENT and _is_cf_protected(url) and _get_cached(url).get("cf_clearance"):
        try:
            resp = _tls_request(url, method, headers, data, allow_redirects)
            if resp.status_code != 403:
                return resp
            log(f"tls-client got 403 on {url}, re-solving CF...")
        except Exception as e:
            pass  # silent fallback to curl

        # 403 with tls-client means cookies expired — re-solve then retry
        if HAS_FLARESOLVERR and flaresolverr_running():
            import urllib.parse as _up
            _p = _up.urlparse(url)
            _host = _p.hostname or ""
            if "kwik" in _host or "pahe.win" in _host:
                solve_url = "https://kwik.cx/f/invalid"
            else:
                solve_url = "https://animepahe.pw"
            if solve_cf_once(url=solve_url, log_fn=log, force=True):
                try:
                    resp = _tls_request(url, method, headers, data, allow_redirects)
                    if resp.status_code != 403:
                        return resp
                except Exception:
                    pass

    # curl fallback (non-CF URLs, or tls-client not available)
    resp = _curl(url, method, headers, data, allow_redirects)
    if resp.status_code != 403:
        return resp

    if stop_flag and stop_flag():
        raise InterruptedError("Request cancelled")

    # FlareSolverr fallback for persistent 403
    if HAS_FLARESOLVERR and flaresolverr_running() and _is_cf_protected(url):
        log(f"CF 403 on {url}, solving via FlareSolverr...")
        import urllib.parse as _up
        _p = _up.urlparse(url)
        _host = _p.hostname or ""
        if "kwik" in _host or "pahe.win" in _host:
            solve_url = "https://kwik.cx/f/invalid"
        elif "animepahe" in _host:
            solve_url = "https://animepahe.pw"
        else:
            solve_url = f"{_p.scheme}://{_p.netloc}"
        if solve_cf_once(url=solve_url, log_fn=log, force=True):
            if HAS_TLS_CLIENT:
                try:
                    resp = _tls_request(url, method, headers, data, allow_redirects)
                    if resp.status_code != 403:
                        return resp
                except Exception:
                    pass
            resp = _curl(url, method, headers, data, allow_redirects)
            if resp.status_code != 403:
                return resp

    # Cloudscraper fallback
    if use_cloudscraper and HAS_CLOUDSCRAPER:
        if stop_flag and stop_flag():
            raise InterruptedError("Request cancelled")
        log("Trying Cloudscraper fallback...")
        try:
            return _request_with_cloudscraper(method, url, headers, data, allow_redirects)
        except Exception as e:
            log(f"Cloudscraper fallback failed: {e}")

    # Browser fallback
    if use_browser and HAS_BROWSER:
        if stop_flag and stop_flag():
            raise InterruptedError("Request cancelled")
        log("Trying Browser Automation fallback...")
        try:
            return _request_with_browser(method, url, headers, data, allow_redirects,
                                         browser_type, browser_headless, browser_incognito)
        except Exception as e:
            log(f"Browser Automation fallback failed: {e}")

    return resp


# ── fallbacks ─────────────────────────────────────────────────────────────────

def _request_with_cloudscraper(method, url, headers, data, allow_redirects):
    scraper = _cslib.create_scraper(
        browser={"browser": "chrome", "platform": "windows"}, delay=3)
    req_h = {"User-Agent": UA, "Accept": "application/json, text/javascript, */*; q=0.0"}
    if headers:
        req_h.update(headers)
    if method.upper() == "POST":
        r = scraper.post(url, headers=req_h, data=data,
                         allow_redirects=allow_redirects, timeout=30)
    else:
        r = scraper.get(url, headers=req_h,
                        allow_redirects=allow_redirects, timeout=30)
    return CurlResponse(r.status_code, dict(r.headers), r.content, url)

def _request_with_browser(method, url, headers, data, allow_redirects,
                          browser_type, headless, incognito):
    html = _browser.fetch_with_browser(url, browser_type, headless, incognito,
                                       wait_for_cloudflare=True)
    return CurlResponse(200, {}, html.encode("utf-8"), url)


# ── parse curl output ─────────────────────────────────────────────────────────

def _parse_curl_headers(raw_hdrs: bytes, body: bytes, url: str = "") -> "CurlResponse":
    """Parse response headers from a curl -D dump file and a separately captured body."""
    status_code = 200
    hdrs = {}
    # The -D file may have multiple response blocks (redirects); use the last one
    blocks = re.split(rb"\r?\n\r?\n", raw_hdrs)
    last_block = b""
    for block in blocks:
        if re.search(rb"HTTP/[\d.]+", block):
            last_block = block
    if last_block:
        m = re.search(rb"HTTP/[\d.]+ (\d+)", last_block)
        if m:
            status_code = int(m.group(1))
        for line in last_block.splitlines():
            if b":" in line and not line.startswith(b"HTTP"):
                k, _, v = line.partition(b":")
                hdrs[k.strip().lower().decode(errors="replace")] = v.strip().decode(errors="replace")
    return CurlResponse(status_code, hdrs, body, url)


# kept for backward compat
def _parse_curl_output(raw: bytes, url: str = "") -> "CurlResponse":
    parts = re.split(rb"\r?\n\r?\n", raw)
    if len(parts) < 2:
        return CurlResponse(200, {}, raw, url)
    body         = parts[-1]
    last_headers = parts[-2]
    status_code  = 200
    m = re.search(rb"HTTP/[\d.]+ (\d+)", last_headers)
    if m:
        status_code = int(m.group(1))
    hdrs = {}
    for line in last_headers.splitlines():
        if b":" in line:
            k, _, v = line.partition(b":")
            hdrs[k.strip().lower().decode(errors="replace")] = v.strip().decode(errors="replace")
    return CurlResponse(status_code, hdrs, body, url)


# ── response ──────────────────────────────────────────────────────────────────

class CurlResponse:
    def __init__(self, status_code: int, headers: dict, body: bytes, url: str = ""):
        self.status_code = status_code
        self.headers     = headers
        self._body       = body
        self.url         = url

    @property
    def text(self) -> str:
        return self._body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self._body)

    def raise_for_status(self):
        if self.status_code >= 400:
            from urllib.parse import urlparse
            host = urlparse(self.url).hostname or "server"
            raise RuntimeError(f"HTTP {self.status_code} from {host}")

    @property
    def content(self) -> bytes:
        return self._body

    @property
    def _raw_headers(self) -> str:
        return "\r\n".join(f"{k}: {v}" for k, v in self.headers.items())
