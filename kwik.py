import re
import math
import subprocess
import sys
import session as _sess

# On Windows PowerShell, 'curl' is an alias for Invoke-WebRequest.
_CURL = "curl.exe" if sys.platform == "win32" else "curl"

BASE_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ+/"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/138.0.0.0 Safari/537.36"
)


def _base_convert(s: str, from_base: int) -> int:
    h = BASE_ALPHABET[:from_base]
    j = 0
    for idx, ch in enumerate(reversed(s)):
        pos = h.find(ch)
        if pos != -1:
            j += pos * int(math.pow(from_base, idx))
    return j


def _decode_js(encoded: str, alphabet: str, offset: int, base: int) -> str:
    """Matches CLI decodeJSStyle exactly."""
    result, i = [], 0
    while i < len(encoded):
        s = ""
        while i < len(encoded) and encoded[i] != alphabet[base]:
            s += encoded[i]
            i += 1
        for j, ch in enumerate(alphabet):
            s = s.replace(ch, str(j))
        result.append(chr(_base_convert(s, base) - offset))
        i += 1
    return "".join(result)


def _extract_params(text: str):
    m = re.search(
        r'\(\s*"([^",]*)"\s*,\s*\d+\s*,\s*"([^",]*)"\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*\d+[a-zA-Z]?\s*\)',
        text,
    )
    return (m.group(1), m.group(2), int(m.group(3)), int(m.group(4))) if m else None


class _KwikResp:
    def __init__(self, status_code: int, raw_headers: str, text: str):
        self.status_code = status_code
        self._raw_headers = raw_headers
        self.text = text


def _curl_get(url: str, referer: str) -> _KwikResp:
    """GET url via curl with kwik CF cookies. Bypasses tls-client fingerprint blocking."""
    import os, tempfile
    _nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    hdr_fd, hdr_path = tempfile.mkstemp(suffix=".hdr")
    bod_fd, bod_path = tempfile.mkstemp(suffix=".body")
    os.close(hdr_fd); os.close(bod_fd)
    try:
        cookie_str = _sess._build_cookie_str(url)
        # cf_clearance is tied to the exact UA FlareSolverr used — must match
        agent = _sess._solved_ua or UA
        cmd = [
            _CURL, "-s", "-S", "--compressed",
            "--max-time", "30", "--connect-timeout", "15",
            "-L", "--max-redirs", "5",
            "-A", agent,
            "-H", f"Referer: {referer}",
            "-H", f"Cookie: {cookie_str}",
            "-H", "Accept: text/html,application/xhtml+xml,*/*;q=0.9",
            "-H", "Accept-Language: en-US,en;q=0.9",
            "-H", "Sec-Fetch-Dest: document",
            "-H", "Sec-Fetch-Mode: navigate",
            "-H", "Sec-Fetch-Site: cross-site",
            "-D", hdr_path, "-o", bod_path, url,
        ]
        subprocess.run(cmd, capture_output=True, timeout=35, creationflags=_nw)
        try:
            raw_hdrs = open(hdr_path, "rb").read().decode("utf-8", errors="replace")
        except Exception:
            raw_hdrs = ""
        try:
            body = open(bod_path, "rb").read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        status = 200
        for line in raw_hdrs.splitlines():
            m = re.match(r"HTTP/[\d.]+ (\d+)", line)
            if m:
                status = int(m.group(1))
        return _KwikResp(status, raw_hdrs, body)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"curl GET timed out for {url}")
    except FileNotFoundError:
        raise RuntimeError("curl not found")
    finally:
        for p in (hdr_path, bod_path):
            try: os.unlink(p)
            except: pass


def _curl_post_no_redirect(url: str, token: str, referer: str, cookie: str) -> str:
    """
    POST _token=<token> to url, with redirects disabled.
    Returns the Location header value on 302.
    """
    import os, tempfile
    _nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    fd, body_tmp = tempfile.mkstemp(suffix=".tmp")
    os.close(fd)

    # cf_clearance is tied to the exact UA FlareSolverr used — must match
    agent = _sess._solved_ua or UA

    cmd = [
        _CURL, "-s", "-S",
        "--max-time", "30",
        "--connect-timeout", "20",
        "-X", "POST",
        "-A", agent,
        "-H", f"Referer: {referer}",
        "-H", f"Cookie: {cookie}",
        "-H", "Content-Type: application/x-www-form-urlencoded",
        "-H", "Accept: */*",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", "Accept-Encoding: gzip, deflate",
        "-H", "Connection: keep-alive",
        "--data-raw", f"_token={token}",
        "--no-location",
        "-D", "-",
        "-o", body_tmp,
        url,
    ]

    try:
        result = subprocess.run(
            cmd, capture_output=True, timeout=35,
            creationflags=_nw)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"curl POST timed out for {url}")
    except FileNotFoundError:
        raise RuntimeError("curl not found")
    finally:
        try:
            os.unlink(body_tmp)
        except Exception:
            pass

    raw = result.stdout.decode("utf-8", errors="replace")

    status_m = re.search(r"HTTP/[\d.]+ (\d+)", raw)
    status   = int(status_m.group(1)) if status_m else 0

    if status == 302:
        loc_m = re.search(r"[Ll]ocation:\s*(https?://\S+)", raw)
        if loc_m:
            return loc_m.group(1).strip()

    if status == 403:
        raise RuntimeError("Cloudflare blocked kwik.cx (403). Try solving CF via Settings → Solve CF button.")

    raise RuntimeError(f"Expected 302 redirect from {url}, got {status}")


def _fetch_kwik_dlink(kwik_link: str, referer: str, retries: int = 5) -> str:
    if retries <= 0:
        raise RuntimeError(f"Exceeded retry limit for kwik: {kwik_link}")

    # Use curl directly — tls-client fingerprint gets blocked by kwik anti-bot
    resp = _curl_get(kwik_link, referer)
    if resp.status_code == 403:
        raise RuntimeError("Cloudflare blocked kwik.cx (403). Try solving CF via Settings → Solve CF button.")
    if resp.status_code != 200:
        raise RuntimeError(f"GET {kwik_link} → {resp.status_code}")

    text = resp.text.replace("\r\n", "").replace("\n", "").replace("\r", "")

    # Extract kwik_session from response headers
    kwik_session = ""
    m = re.search(r"kwik_session=([^;\s]*)", resp._raw_headers)
    if m:
        kwik_session = m.group(1)

    params = _extract_params(text)
    if not params:
        return _fetch_kwik_dlink(kwik_link, referer, retries - 1)

    encoded, alphabet, offset, base = params
    if not encoded or not alphabet:
        return _fetch_kwik_dlink(kwik_link, referer, retries - 1)

    try:
        decoded = _decode_js(encoded, alphabet, offset, base)

        link_m = re.search(r'"(https?://kwik\.[^/\s"]+/[^/\s"]+/["\s]*)"', decoded)
        if not link_m:
            link_m = re.search(r'"(https?://kwik\.[^/\s"]+/[^/\s"]+/[^"\s]*)"', decoded)

        token_m = re.search(r'name="_token"[^"]*"(\S*)">', decoded)
        if not token_m:
            token_m = (
                re.search(r'name=["\'_token["\'][^>]*value=["\'"]([^"\']+)["\']', decoded)
                or re.search(r'value=["\'"]([^"\']+)["\'][^>]*name=["\'"]_token["\']', decoded)
            )

        if not link_m or not token_m:
            return _fetch_kwik_dlink(kwik_link, referer, retries - 1)

        post_url  = link_m.group(1)
        token_val = token_m.group(1)

        cf_cookies  = _sess._build_cookie_str(post_url)
        full_cookie = cf_cookies + (f"; kwik_session={kwik_session}" if kwik_session else "")

        return _curl_post_no_redirect(post_url, token_val, kwik_link, full_cookie)

    except RuntimeError:
        raise
    except Exception:
        return _fetch_kwik_dlink(kwik_link, referer, retries - 1)


def extract_kwik_link(pahe_win_url: str) -> dict:
    # _curl_get follows the pahe.win redirect to kwik.cx with kwik CF cookies.
    # We reuse that single response to extract the token and POST URL,
    # avoiding a second GET to kwik which triggers anti-bot 403.
    resp = _curl_get(pahe_win_url, referer="https://animepahe.pw/")
    if resp.status_code == 403:
        raise RuntimeError("Cloudflare blocked kwik.cx (403). Try solving CF via Settings → Solve CF button.")
    if resp.status_code != 200:
        raise RuntimeError(f"GET {pahe_win_url} → {resp.status_code}")

    # Extract kwik_session set by the redirect chain
    kwik_session = ""
    m = re.search(r"kwik_session=([^;\s]*)", resp._raw_headers)
    if m:
        kwik_session = m.group(1)

    text = resp.text.replace("\r\n", "").replace("\n", "").replace("\r", "")

    # Try to extract token + post_url directly from the page
    params = _extract_params(text)
    if params:
        encoded, alphabet, offset, base = params
        try:
            decoded = _decode_js(encoded, alphabet, offset, base)
            link_m = re.search(r'"(https?://kwik\.[^/\s"]+/[^/\s"]+/[^"\s]*)"'  , decoded)
            token_m = re.search(r'name="_token"[^"]*"(\S*)">'  , decoded)
            if not token_m:
                token_m = re.search(r'value="([^"]+)"[^>]*name="_token"', decoded)
                if not token_m:
                    token_m = re.search(r'name="_token"[^>]*value="([^"]+)"', decoded)
            if link_m and token_m:
                post_url = link_m.group(1)
                token_val = token_m.group(1)
                # Find the final kwik URL from the redirect chain for referer
                kwik_referer = re.search(r"https?://kwik\.[^\s]+", resp._raw_headers)
                referer = kwik_referer.group(0).split()[0] if kwik_referer else pahe_win_url
                cf_cookies = _sess._build_cookie_str(post_url)
                full_cookie = cf_cookies + (f"; kwik_session={kwik_session}" if kwik_session else "")
                direct = _curl_post_no_redirect(post_url, token_val, referer, full_cookie)
                return {"directLink": direct, "referer": post_url}
        except RuntimeError:
            raise
        except Exception:
            pass

    # Fallback: extract kwik link and use _fetch_kwik_dlink
    kwik_link = ""
    m2 = re.search(r'"(https?://kwik\.[^/\s"]+/[^/\s"]+/[^"\s]*)"'  , text)
    if m2:
        kwik_link = m2.group(1)
    if not kwik_link:
        raise RuntimeError(f"Cannot extract kwik link from {pahe_win_url}")
    direct = _fetch_kwik_dlink(kwik_link, pahe_win_url)
    return {"directLink": direct, "referer": kwik_link}

