"""
debug_kwik.py — Run this WHILE the app is open (after CF is solved) to diagnose the 403.
Usage: python debug_kwik.py <pahe_win_or_play_url>
"""
import sys, json, subprocess, tempfile, os, re
from pathlib import Path

# Load the cookie cache directly
cache_file = Path(__file__).parent / "cookies_cache.json"
print(f"\n=== Cookie cache: {cache_file} ===")
if cache_file.exists():
    data = json.loads(cache_file.read_text())
    print(json.dumps(data, indent=2))
else:
    print("MISSING — cache file does not exist!")
    sys.exit(1)

cookies = data.get("cookies", {})
ua = data.get("ua", "")
kwik_cookies = cookies.get("kwik", {})
print(f"\nkwik cookies: {list(kwik_cookies.keys())}")
print(f"cf_clearance length: {len(kwik_cookies.get('cf_clearance', ''))}")
print(f"UA: {ua[:80]}")

# Build Netscape jar
jar_lines = ["# Netscape HTTP Cookie File"]
for name, value in kwik_cookies.items():
    if value:
        jar_lines.append(f".kwik.cx\tTRUE\t/\tTRUE\t2147483647\t{name}\t{value}")

fd, jar_path = tempfile.mkstemp(suffix=".jar")
os.close(fd)
with open(jar_path, "w") as f:
    f.write("\n".join(jar_lines))
print(f"\nJar file written: {jar_path}")
print("\n".join(jar_lines))

# Test a direct GET to kwik.cx
test_url = "https://kwik.cx/f/invalid"
print(f"\n=== Testing GET {test_url} ===")
hdr_fd, hdr_path = tempfile.mkstemp(suffix=".hdr")
bod_fd, bod_path = tempfile.mkstemp(suffix=".body")
os.close(hdr_fd); os.close(bod_fd)

cmd = [
    "curl.exe", "-s", "-S", "--compressed",
    "--max-time", "20", "--connect-timeout", "10",
    "-L", "--max-redirs", "3",
    "-A", ua or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "--cookie", jar_path,
    "-H", "Referer: https://animepahe.pw/",
    "-H", "Accept: text/html,application/xhtml+xml,*/*;q=0.9",
    "-H", "Accept-Language: en-US,en;q=0.9",
    "-D", hdr_path, "-o", bod_path,
    test_url,
]
print("CMD:", " ".join(cmd))
result = subprocess.run(cmd, capture_output=True, timeout=30,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
raw_hdrs = open(hdr_path, "rb").read().decode("utf-8", errors="replace")
body = open(bod_path, "rb").read().decode("utf-8", errors="replace")

print(f"\n--- Response headers ---\n{raw_hdrs[:800]}")
print(f"\n--- Body (first 300 chars) ---\n{body[:300]}")

# Extract final status
statuses = re.findall(r"HTTP/[\d.]+ (\d+)", raw_hdrs)
print(f"\nAll HTTP statuses in redirect chain: {statuses}")
print(f"Final status: {statuses[-1] if statuses else 'unknown'}")

for p in (jar_path, hdr_path, bod_path):
    try: os.unlink(p)
    except: pass
