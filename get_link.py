"""
get_link.py — standalone script to extract a kwik download link using cookies_cache.json
Usage: python get_link.py <pahe.win_url>
Example: python get_link.py https://pahe.win/JPPTD
"""
import sys, re, os, json, math, subprocess, tempfile

# ── load cookies cache ────────────────────────────────────────────────────────
CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cookies_cache.json")

def load_cookies():
    if not os.path.exists(CACHE_FILE):
        print(f"[ERROR] No cookies_cache.json found at {CACHE_FILE}")
        sys.exit(1)
    data = json.loads(open(CACHE_FILE, encoding="utf-8").read())
    cookies = data.get("cookies", {})
    ua = data.get("ua", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36")
    print(f"[INFO] Loaded cookies: { {k: list(v.keys()) for k, v in cookies.items()} }")
    print(f"[INFO] UA: {ua[:80]}")
    return cookies, ua

# ── build netscape cookie jar ─────────────────────────────────────────────────
def build_jar(cookies: dict, ua: str, extra: dict = None) -> str:
    lines = ["# Netscape HTTP Cookie File"]
    for key, jar in cookies.items():
        host = "kwik.cx" if key == "kwik" else "animepahe.pw"
        merged = dict(jar)
        if extra and host in extra:
            merged.update(extra[host])
        for name, value in merged.items():
            if value:
                lines.append(f".{host}\tTRUE\t/\tTRUE\t2147483647\t{name}\t{value}")
    fd, path = tempfile.mkstemp(suffix=".jar")
    os.close(fd)
    open(path, "w").write("\n".join(lines))
    print(f"[INFO] Cookie jar: {lines[1:]}")
    return path

# ── curl GET ──────────────────────────────────────────────────────────────────
def curl_get(url: str, referer: str, cookies: dict, ua: str):
    jar = build_jar(cookies, ua)
    hdr_fd, hdr_path = tempfile.mkstemp(suffix=".hdr")
    bod_fd, bod_path = tempfile.mkstemp(suffix=".body")
    os.close(hdr_fd); os.close(bod_fd)
    try:
        cmd = [
            "curl.exe", "-s", "-S", "--compressed",
            "--max-time", "30", "--connect-timeout", "15",
            "-L", "--max-redirs", "5",
            "-A", ua,
            "--cookie", jar,
            "-H", f"Referer: {referer}",
            "-H", "Accept: text/html,application/xhtml+xml,*/*;q=0.9",
            "-H", "Accept-Language: en-US,en;q=0.9",
            "-H", "Sec-Fetch-Dest: document",
            "-H", "Sec-Fetch-Mode: navigate",
            "-H", "Sec-Fetch-Site: cross-site",
            "-D", hdr_path, "-o", bod_path, url,
        ]
        subprocess.run(cmd, timeout=35, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        raw_hdrs = open(hdr_path, "rb").read().decode("utf-8", errors="replace")
        body = open(bod_path, "rb").read().decode("utf-8", errors="replace")
        status = 200
        for line in raw_hdrs.splitlines():
            m = re.match(r"HTTP/[\d.]+ (\d+)", line)
            if m: status = int(m.group(1))
        print(f"[INFO] GET {url} => {status}, body={len(body)} bytes")
        print(f"[INFO] Response headers:\n{raw_hdrs[:800]}")
        return status, raw_hdrs, body
    finally:
        for p in (hdr_path, bod_path, jar):
            try: os.unlink(p)
            except: pass

# ── curl POST (no redirect) ───────────────────────────────────────────────────
def curl_post(url: str, token: str, referer: str, cookies: dict, ua: str, extra: dict = None) -> str:
    jar = build_jar(cookies, ua, extra)
    bod_fd, bod_path = tempfile.mkstemp(suffix=".body")
    os.close(bod_fd)
    try:
        cmd = [
            "curl.exe", "-s", "-S",
            "--max-time", "30", "--connect-timeout", "20",
            "-X", "POST",
            "-A", ua,
            "-H", f"Referer: {referer}",
            "--cookie", jar,
            "-H", "Content-Type: application/x-www-form-urlencoded",
            "-H", "Accept: */*",
            "-H", "Accept-Language: en-US,en;q=0.9",
            "-H", "Connection: keep-alive",
            "--data-raw", f"_token={token}",
            "--no-location",
            "-D", "-",
            "-o", bod_path,
            url,
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=35,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        raw = result.stdout.decode("utf-8", errors="replace")
        print(f"[INFO] POST response headers:\n{raw[:600]}")
        status_m = re.search(r"HTTP/[\d.]+ (\d+)", raw)
        status = int(status_m.group(1)) if status_m else 0
        if status == 302:
            loc = re.search(r"[Ll]ocation:\s*(https?://\S+)", raw)
            if loc:
                return loc.group(1).strip()
        body = open(bod_path, "rb").read().decode("utf-8", errors="replace")
        print(f"[INFO] POST body (first 500): {body[:500]}")
        raise RuntimeError(f"POST returned {status}, expected 302")
    finally:
        for p in (bod_path, jar):
            try: os.unlink(p)
            except: pass

# ── JS decoder ────────────────────────────────────────────────────────────────
BASE_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ+/"

def _base_convert(s, from_base):
    h = BASE_ALPHABET[:from_base]
    j = 0
    for idx, ch in enumerate(reversed(s)):
        pos = h.find(ch)
        if pos != -1:
            j += pos * int(math.pow(from_base, idx))
    return j

def _decode_js(encoded, alphabet, offset, base):
    result, i = [], 0
    while i < len(encoded):
        s = ""
        while i < len(encoded) and encoded[i] != alphabet[base]:
            s += encoded[i]; i += 1
        for j, ch in enumerate(alphabet):
            s = s.replace(ch, str(j))
        result.append(chr(_base_convert(s, base) - offset))
        i += 1
    return "".join(result)

def extract_params(text):
    m = re.search(
        r'\(\s*"([^",]*)"\s*,\s*\d+\s*,\s*"([^",]*)"\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*\d+[a-zA-Z]?\s*\)',
        text)
    return (m.group(1), m.group(2), int(m.group(3)), int(m.group(4))) if m else None

# ── main ──────────────────────────────────────────────────────────────────────
def main():
    url = sys.argv[1] if len(sys.argv) > 1 else input("Enter pahe.win URL: ").strip()
    cookies, ua = load_cookies()

    status, raw_hdrs, body = curl_get(url, "https://animepahe.pw/", cookies, ua)
    if status == 403:
        print("[ERROR] GET returned 403 — cookies are expired or invalid")
        sys.exit(1)
    if status != 200:
        print(f"[ERROR] GET returned {status}")
        sys.exit(1)

    # Extract fresh kwik_session from Set-Cookie header
    kwik_session = ""
    for line in raw_hdrs.splitlines():
        if re.search(r"set-cookie", line, re.I) and "kwik_session" in line:
            m = re.search(r"kwik_session=([^;\s]+)", line)
            if m:
                kwik_session = m.group(1)
                print(f"[INFO] Fresh kwik_session: {kwik_session[:30]}...")
                break
    if not kwik_session:
        print("[WARN] No fresh kwik_session in GET response headers")

    # pahe.win returns a page with a kwik.cx link — find it and GET kwik.cx directly
    kwik_link = ""
    m_kwik = re.search(r'https?://kwik\.[^/\s"\'>]+/[^"\'>\s]+', body)
    if m_kwik:
        kwik_link = m_kwik.group(0)
        print(f"[INFO] Found kwik link: {kwik_link}")
    else:
        print(f"[DEBUG] No kwik link in body. Full body:\n{body}")
        sys.exit(1)

    # GET kwik.cx page directly
    status2, raw_hdrs2, body2 = curl_get(kwik_link, url, cookies, ua)
    print(f"[INFO] kwik.cx GET => {status2}, body={len(body2)} bytes")
    if status2 != 200:
        print(f"[ERROR] kwik.cx GET returned {status2}")
        sys.exit(1)

    # Extract fresh kwik_session from kwik.cx Set-Cookie
    for line in raw_hdrs2.splitlines():
        if re.search(r"set-cookie", line, re.I) and "kwik_session" in line:
            m = re.search(r"kwik_session=([^;\s]+)", line)
            if m:
                kwik_session = m.group(1)
                print(f"[INFO] Fresh kwik_session from kwik.cx: {kwik_session[:30]}...")
                break

    body = body2
    text = body.replace("\r\n", "").replace("\n", "").replace("\r", "")
    params = extract_params(text)
    if not params:
        print("[ERROR] Could not extract JS params from kwik.cx page")
        print(f"[DEBUG] Body snippet: {body[:800]}")
        sys.exit(1)

    encoded, alphabet, offset, base = params
    decoded = _decode_js(encoded, alphabet, offset, base)
    print(f"[INFO] Decoded JS snippet: {decoded[:300]}")

    link_m = re.search(r'"(https?://kwik\.[^/\s"]+/[^/\s"]+/[^"\s]*)"', decoded)
    token_m = re.search(r'name="_token"[^"]*"(\S*)">', decoded)
    if not token_m:
        token_m = re.search(r'value="([^"]+)"[^>]*name="_token"', decoded) or \
                  re.search(r'name="_token"[^>]*value="([^"]+)"', decoded)

    if not link_m or not token_m:
        print(f"[ERROR] Could not extract post_url or token from decoded JS")
        print(f"[DEBUG] Decoded: {decoded[:600]}")
        sys.exit(1)

    post_url = link_m.group(1)
    token = token_m.group(1)
    print(f"[INFO] post_url: {post_url}")
    print(f"[INFO] token: {token[:20]}...")

    extra = {"kwik.cx": {"kwik_session": kwik_session}} if kwik_session else None
    direct = curl_post(post_url, token, post_url, cookies, ua, extra)
    print(f"\n[SUCCESS] Direct download link:\n{direct}\n")

if __name__ == "__main__":
    main()
