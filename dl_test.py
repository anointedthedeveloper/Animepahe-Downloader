"""
dl_test.py — search Death Note, get ep1, download it
"""
import json, re, math, os, sys, subprocess, tempfile

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cookies_cache.json")
data  = json.loads(open(CACHE, encoding="utf-8").read())
COOKIES = data["cookies"]
UA      = data.get("ua", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36")

def cookie_str(domain_key):
    return "; ".join(f"{k}={v}" for k,v in COOKIES.get(domain_key, {}).items() if v)

def curl_get(url, referer, cookie_key):
    import tls_client as _tls
    s = _tls.Session(client_identifier="chrome_131", random_tls_extension_order=True)
    s.cookies.update(COOKIES.get(cookie_key, {}))
    r = s.get(url, headers={
        "User-Agent": UA,
        "Referer": referer,
        "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.9",
        "Accept-Language": "en-US,en;q=0.9",
    }, allow_redirects=True, timeout_seconds=30)
    return r.text

# 1. Search
print("[1] Searching Death Note...")
body = curl_get("https://animepahe.pw/api?m=search&q=Death+Note", "https://animepahe.pw/", "animepahe")
results = json.loads(body).get("data", [])
anime = next((x for x in results if "death note" in x.get("title","").lower()), results[0])
series_id = anime["session"]
print(f"    Found: {anime['title']} — session={series_id}")

# 2. Get ep1
print("[2] Fetching episode 1...")
body = curl_get(f"https://animepahe.pw/api?m=release&id={series_id}&sort=episode_asc&page=1", "https://animepahe.pw/", "animepahe")
ep1 = json.loads(body)["data"][0]
play_url = f"https://animepahe.pw/play/{series_id}/{ep1['session']}"
print(f"    play_url={play_url}")

# 3. Get pahe.win link
print("[3] Getting pahe.win link...")
body = curl_get(play_url, "https://animepahe.pw/", "animepahe")
m = re.search(r'"kwik_pahewin"\s*:\s*"(https://pahe\.win/[^"]+)"', body)
if not m:
    m = re.search(r'(https://pahe\.win/\S+)"', body)
pahe_win = m.group(1)
print(f"    pahe.win={pahe_win}")

# 4. GET pahe.win → get kwik.cx/f/ link
print("[4] Getting kwik.cx/f/ link...")
body = curl_get(pahe_win, "https://animepahe.pw/", "kwik")
m = re.search(r'https?://kwik\.[^/\s"\']+/f/[^"\'>\s]+', body)
kwik_f = m.group(0)
print(f"    kwik_f={kwik_f}")

# 5. GET kwik.cx/f/ with tls-client
print("[5] Getting kwik.cx/f/ page with tls-client...")
import tls_client
s = tls_client.Session(client_identifier="chrome_131", random_tls_extension_order=True)
s.cookies.update(COOKIES.get("kwik", {}))
r = s.get(kwik_f, headers={
    "User-Agent": UA,
    "Referer": pahe_win,
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.9",
}, allow_redirects=True, timeout_seconds=30)
print(f"    status={r.status_code}, body={len(r.text)}")

# Extract fresh kwik_session
kwik_session = ""
for k, v in r.headers.items():
    if k.lower() == "set-cookie" and "kwik_session" in v:
        m2 = re.search(r"kwik_session=([^;\s]+)", v)
        if m2: kwik_session = m2.group(1)
print(f"    fresh kwik_session={kwik_session[:30] if kwik_session else 'NONE'}")

# 6. Decode JS to get token + post_url
BASE_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ+/"
def base_convert(s, from_base):
    h = BASE_ALPHABET[:from_base]; j = 0
    for idx, ch in enumerate(reversed(s)):
        pos = h.find(ch)
        if pos != -1: j += pos * int(math.pow(from_base, idx))
    return j
def decode_js(encoded, alphabet, offset, base):
    result, i = [], 0
    while i < len(encoded):
        s = ""
        while i < len(encoded) and encoded[i] != alphabet[base]:
            s += encoded[i]; i += 1
        for j, ch in enumerate(alphabet): s = s.replace(ch, str(j))
        result.append(chr(base_convert(s, base) - offset)); i += 1
    return "".join(result)

text = r.text.replace("\r\n","").replace("\n","").replace("\r","")
pm = re.search(r'\(\s*"([^",]*)"\s*,\s*\d+\s*,\s*"([^",]*)"\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*\d+[a-zA-Z]?\s*\)', text)
encoded, alphabet, offset, base = pm.group(1), pm.group(2), int(pm.group(3)), int(pm.group(4))
decoded = decode_js(encoded, alphabet, offset, base)

link_m  = re.search(r'"(https?://kwik\.[^/\s"]+/[^/\s"]+/[^"\s]*)"', decoded)
token_m = re.search(r'name="_token"[^"]*"(\S*)">', decoded)
if not token_m:
    token_m = re.search(r'value="([^"]+)"[^>]*name="_token"', decoded) or \
              re.search(r'name="_token"[^>]*value="([^"]+)"', decoded)

post_url  = link_m.group(1)
token_val = token_m.group(1)
print(f"    post_url={post_url}")
print(f"    token={token_val[:20]}...")

# 7. POST with tls-client
print("[6] POSTing to get direct link...")
s2 = tls_client.Session(client_identifier="chrome_131", random_tls_extension_order=True)
kwik_cookies = dict(COOKIES.get("kwik", {}))
if kwik_session: kwik_cookies["kwik_session"] = kwik_session
s2.cookies.update(kwik_cookies)
r2 = s2.post(post_url, headers={
    "User-Agent": UA,
    "Referer": kwik_f,
    "Content-Type": "application/x-www-form-urlencoded",
    "Accept": "*/*",
    "Origin": "https://kwik.cx",
}, data=f"_token={token_val}", allow_redirects=False, timeout_seconds=30)
print(f"    POST status={r2.status_code}")
direct = r2.headers.get("location") or r2.headers.get("Location","")
print(f"    direct={direct[:80]}...")

# 8. Download with tls-client streaming
print("[7] Downloading...")
out = os.path.join(os.path.expanduser("~"), "Downloads", "test_ep1.mp4")
s3 = tls_client.Session(client_identifier="chrome_131", random_tls_extension_order=True)
r3 = s3.get(direct, headers={
    "User-Agent": UA,
    "Referer": post_url,
    "Accept": "*/*",
}, allow_redirects=True, timeout_seconds=120)
print(f"    download status={r3.status_code}, size={len(r3.content)} bytes")
if r3.status_code == 200 and len(r3.content) > 100_000:
    open(out, "wb").write(r3.content)
    print(f"[SUCCESS] Saved to {out}")
else:
    print(f"[FAIL] content snippet: {r3.text[:300]}")
