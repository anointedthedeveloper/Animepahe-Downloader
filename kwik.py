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


def _build_cookie_jar(domains: list, extra: dict = None) -> str:
    """
    Write a Netscape cookie jar file containing cookies for all given domains.
    extra = {"domain": {"name": "value"}} for cookies not in the cache (e.g. fresh session).
    """
    import tempfile, os
    lines = ["# Netscape HTTP Cookie File"]
    for domain_url in domains:
        cookies = dict(_sess._get_cached(domain_url))
        if not cookies:
            continue
        from urllib.parse import urlparse
        host = urlparse(domain_url).hostname or domain_url
        host = host.lstrip(".")
        # Merge any extra cookies for this host
        if extra:
            for ehost, ecookies in extra.items():
                if ehost in host or host in ehost:
                    cookies.update(ecookies)
        for name, value in cookies.items():
            if value:
                lines.append(f".{host}\tTRUE\t/\tTRUE\t2147483647\t{name}\t{value}")
    fd, jar_path = tempfile.mkstemp(suffix=".jar")
    os.close(fd)
    with open(jar_path, "w") as f:
        f.write("\n".join(lines))
    return jar_path


def _tls_get(url: str, referer: str) -> _KwikResp:
    """GET via tls-client (Chrome TLS fingerprint).
    For pahe.win URLs: does NOT follow redirect to kwik.cx (returns pahe.win body).
    For kwik.cx URLs: uses kwik cookies directly."""
    try:
        import tls_client as _tls
    except ImportError:
        return _curl_get_fallback(url, referer)

    agent = _sess._solved_ua or UA
    from urllib.parse import urlparse
    host = urlparse(url).hostname or ""
    is_kwik = "kwik" in host
    is_pahe = "pahe.win" in host or "animepahe" in host

    cached = dict(_sess._get_cached("https://kwik.cx" if is_kwik else url))

    s = _tls.Session(client_identifier="chrome_131", random_tls_extension_order=True)
    s.cookies.update(cached)

    headers = {
        "User-Agent": agent,
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.9",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer,
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "cross-site",
    }
    # Don't follow redirects across domains — handle kwik.cx separately
    follow = not is_pahe
    try:
        r = s.get(url, headers=headers, allow_redirects=follow, timeout_seconds=30)
        raw_hdrs = "\r\n".join(f"{k}: {v}" for k, v in r.headers.items())
        body = r.text
        _sess.log(f"[kwik] tls GET {url[:60]} => {r.status_code}, body={len(body)}")
        return _KwikResp(r.status_code, raw_hdrs, body)
    except Exception as e:
        raise RuntimeError(f"tls-client GET failed: {e}")


def _curl_get_fallback(url: str, referer: str) -> _KwikResp:
    """curl fallback when tls-client is unavailable."""
    import os, tempfile
    _nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    hdr_fd, hdr_path = tempfile.mkstemp(suffix=".hdr")
    bod_fd, bod_path = tempfile.mkstemp(suffix=".body")
    os.close(hdr_fd); os.close(bod_fd)
    jar_path = _build_cookie_jar([url, "https://kwik.cx"])
    try:
        agent = _sess._solved_ua or UA
        cmd = [
            _CURL, "-s", "-S", "--compressed",
            "--max-time", "30", "--connect-timeout", "15",
            "-L", "--max-redirs", "5",
            "-A", agent,
            "--cookie", jar_path,
            "-H", f"Referer: {referer}",
            "-H", "Accept: text/html,application/xhtml+xml,*/*;q=0.9",
            "-H", "Accept-Language: en-US,en;q=0.9",
            "-D", hdr_path, "-o", bod_path, url,
        ]
        subprocess.run(cmd, capture_output=True, timeout=35, creationflags=_nw)
        raw_hdrs = open(hdr_path, "rb").read().decode("utf-8", errors="replace")
        body = open(bod_path, "rb").read().decode("utf-8", errors="replace")
        status = 200
        for line in raw_hdrs.splitlines():
            m = re.match(r"HTTP/[\d.]+ (\d+)", line)
            if m: status = int(m.group(1))
        return _KwikResp(status, raw_hdrs, body)
    finally:
        for p in (hdr_path, bod_path, jar_path):
            try: os.unlink(p)
            except: pass


# alias used internally
_curl_get = _tls_get


def _curl_post_no_redirect(url: str, token: str, referer: str, cookie: str = "", extra_cookies: dict = None) -> str:
    try:
        import tls_client as _tls
    except ImportError:
        return _curl_post_fallback(url, token, referer, extra_cookies)

    agent = _sess._solved_ua or UA
    cached_kwik = dict(_sess._get_cached("https://kwik.cx"))
    if extra_cookies:
        for ehost, ecookies in extra_cookies.items():
            if "kwik" in ehost:
                cached_kwik.update(ecookies)

    s = _tls.Session(client_identifier="chrome_131", random_tls_extension_order=True)
    s.cookies.update(cached_kwik)

    headers = {
        "User-Agent": agent,
        "Referer": referer,
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Origin": "https://kwik.cx",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    }
    try:
        r = s.post(url, headers=headers, data=f"_token={token}",
                   allow_redirects=False, timeout_seconds=30)
        _sess.log(f"[kwik] tls POST {url[:60]} => {r.status_code}")
        if r.status_code == 302:
            loc = r.headers.get("location") or r.headers.get("Location", "")
            if loc:
                return loc.strip()
        if r.status_code == 403:
            raise RuntimeError("Cloudflare blocked kwik.cx (403). Try solving CF via Settings \u2192 Solve CF button.")
        raise RuntimeError(f"Expected 302 from {url}, got {r.status_code}")
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"tls POST failed: {e}")


def _curl_post_fallback(url: str, token: str, referer: str, extra_cookies: dict = None) -> str:
    import os, tempfile
    _nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    fd, body_tmp = tempfile.mkstemp(suffix=".tmp")
    os.close(fd)
    jar_path = _build_cookie_jar([url, "https://kwik.cx"], extra=extra_cookies)
    agent = _sess._solved_ua or UA
    cmd = [
        _CURL, "-s", "-S", "--max-time", "30", "--connect-timeout", "20",
        "-X", "POST", "-A", agent,
        "-H", f"Referer: {referer}",
        "--cookie", jar_path,
        "-H", "Content-Type: application/x-www-form-urlencoded",
        "--data-raw", f"_token={token}",
        "--no-location", "-D", "-", "-o", body_tmp, url,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=35, creationflags=_nw)
    finally:
        for p in (body_tmp, jar_path):
            try: os.unlink(p)
            except: pass
    raw = result.stdout.decode("utf-8", errors="replace")
    status_m = re.search(r"HTTP/[\d.]+ (\d+)", raw)
    status = int(status_m.group(1)) if status_m else 0
    if status == 302:
        loc_m = re.search(r"[Ll]ocation:\s*(https?://\S+)", raw)
        if loc_m:
            return loc_m.group(1).strip()
    if status == 403:
        raise RuntimeError("Cloudflare blocked kwik.cx (403). Try solving CF via Settings \u2192 Solve CF button.")
    raise RuntimeError(f"Expected 302 from {url}, got {status}")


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

    # Extract kwik_session from response headers (Set-Cookie from kwik.cx)
    kwik_session = ""
    for line in resp._raw_headers.splitlines():
        if re.search(r'set-cookie', line, re.I) and 'kwik_session' in line:
            m = re.search(r"kwik_session=([^;\s]+)", line)
            if m:
                kwik_session = m.group(1)
                break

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
        extra = {"kwik.cx": {"kwik_session": kwik_session}} if kwik_session else None
        return _curl_post_no_redirect(post_url, token_val, kwik_link, extra_cookies=extra)

    except RuntimeError:
        raise
    except Exception:
        return _fetch_kwik_dlink(kwik_link, referer, retries - 1)


def extract_kwik_link(pahe_win_url: str) -> dict:
    resp = _curl_get(pahe_win_url, referer="https://animepahe.pw/")
    if resp.status_code == 403:
        raise RuntimeError("Cloudflare blocked kwik.cx (403). Try solving CF via Settings → Solve CF button.")
    if resp.status_code != 200:
        raise RuntimeError(f"GET {pahe_win_url} → {resp.status_code}")

    # Extract kwik_session set by the redirect chain (Set-Cookie from kwik.cx)
    kwik_session = ""
    for line in resp._raw_headers.splitlines():
        if re.search(r'set-cookie', line, re.I) and 'kwik_session' in line:
            m = re.search(r"kwik_session=([^;\s]+)", line)
            if m:
                kwik_session = m.group(1)
                break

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
                kwik_referer = re.search(r"https?://kwik\.[^\s]+", resp._raw_headers)
                referer = kwik_referer.group(0).split()[0] if kwik_referer else pahe_win_url
                # Pass fresh kwik_session from GET response into the POST jar
                extra = {"kwik.cx": {"kwik_session": kwik_session}} if kwik_session else None
                direct = _curl_post_no_redirect(post_url, token_val, referer, extra_cookies=extra)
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

