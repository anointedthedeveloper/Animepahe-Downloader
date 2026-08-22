import re
import html as _html
from urllib.parse import quote as _quote
import session as _sess

# API calls and page requests go to .pw (unified to prevent CF bypass mismatch)
# session.py handles Cloudflare bypass (FlareSolverr, cloudscraper, browser)
API_BASE  = "https://animepahe.pw"
PAGE_BASE = "https://animepahe.pw"

SERIES_URL_RE = re.compile(
    r"^https://animepahe\.(com|org|ru|si|pw)/anime/[a-f0-9\-]{36}$"
)
EPISODE_URL_RE = re.compile(
    r"^https://animepahe\.(com|org|ru|si|pw)/play/[a-f0-9\-]{36}/[a-f0-9]{64}$"
)


def _unescape(t: str) -> str:
    return _html.unescape(t)


def _norm_page(url: str) -> str:
    """Normalise any animepahe domain to PAGE_BASE for page requests."""
    return re.sub(r"https://animepahe\.(com|org|ru|si|pw)", PAGE_BASE, url)


def _get(url: str, referer: str = None,
         use_cloudscraper: bool = False,
         use_browser: bool = False, browser_type: str = "chrome",
         browser_headless: bool = True, browser_incognito: bool = False,
         use_flaresolverr: bool = False, stop_flag=None):
    return _sess.request(
        "GET", url,
        headers={"Referer": referer or url},
        use_cloudscraper=use_cloudscraper,
        use_browser=use_browser,
        browser_type=browser_type,
        browser_headless=browser_headless,
        browser_incognito=browser_incognito,
        use_flaresolverr=use_flaresolverr,
        stop_flag=stop_flag,
    )


# ── CF bypass kwargs helper ───────────────────────────────────────────────────

def _cf(**kw):
    """Extract CF bypass kwargs from a dict, with safe defaults."""
    return {
        "use_cloudscraper":  kw.get("use_cloudscraper",  False),
        "use_browser":       kw.get("use_browser",       False),
        "browser_type":      kw.get("browser_type",      "chrome"),
        "browser_headless":  kw.get("browser_headless",  True),
        "browser_incognito": kw.get("browser_incognito", False),
        "use_flaresolverr":  kw.get("use_flaresolverr",  False),
        "stop_flag":         kw.get("stop_flag",         None),
    }


# ── API-based functions ───────────────────────────────────────────────────────

def search_anime(query: str, log=print, page: int = 1, **cf_kw) -> list:
    encoded = _quote(query.strip(), safe="")
    log(f"Searching for: {query}" + (f" (page {page})" if page > 1 else ""))
    r = _get(f"{API_BASE}/api?m=search&q={encoded}&p={page}", referer=PAGE_BASE, **_cf(**cf_kw))
    r.raise_for_status()
    data = r.json().get("data", [])
    # Ensure each result has a score field from the API response
    for item in data:
        if "score" not in item and "rating" in item:
            item["score"] = item["rating"]
    return data


def fetch_anime_info(anime_id: str, log=print, **cf_kw) -> dict:
    r = _get(f"{API_BASE}/api?m=anime&id={anime_id}", referer=PAGE_BASE, **_cf(**cf_kw))
    r.raise_for_status()
    return r.json()


def fetch_anime_details_full(series_id: str, log=print, **cf_kw) -> dict:
    """
    Fetch full anime details. Tries the JSON API first, falls back to
    scraping the anime page if the API returns empty/invalid JSON.
    """
    result = {}

    # Step 1 – get numeric anime_id from the release API
    numeric_id = None
    try:
        r = _get(
            f"{API_BASE}/api?m=release&id={series_id}&sort=episode_asc&page=1",
            referer=PAGE_BASE, **_cf(**cf_kw),
        )
        r.raise_for_status()
        data       = r.json()
        first_ep   = (data.get("data") or [{}])[0]
        numeric_id = first_ep.get("anime_id")
        log(f"Resolved numeric anime_id: {numeric_id}")
    except Exception as e:
        log(f"Could not resolve numeric anime_id: {e}")

    # Step 2 – call /api?m=anime&id=<numeric_id>
    if numeric_id:
        try:
            r2 = _get(
                f"{API_BASE}/api?m=anime&id={numeric_id}",
                referer=PAGE_BASE, **_cf(**cf_kw),
            )
            r2.raise_for_status()
            body = r2._body.strip()
            if body and body[:1] in (b"{", b"["):
                meta = r2.json()
                _fill_result_from_meta(result, meta, numeric_id)
                log(f"Full details fetched for: {result.get('title', series_id)}")
                return result
        except Exception as e:
            log(f"Full details API failed: {e}")

    # Step 3 – scrape the anime page as fallback
    try:
        page_url = f"{PAGE_BASE}/anime/{series_id}"
        r3 = _get(page_url, referer=PAGE_BASE, **_cf(**cf_kw))
        r3.raise_for_status()
        text = r3.text
        _fill_result_from_scrape(result, text, log)
        log(f"Details scraped from page for: {result.get('title', series_id)}")
    except Exception as e:
        log(f"Page scrape for details failed: {e}")

    return result


def _fill_result_from_meta(result: dict, meta: dict, numeric_id):
    result["title"]      = _unescape(meta.get("title", ""))
    result["type"]       = meta.get("type", "")
    result["episodes"]   = meta.get("episodes", "")
    result["poster"]     = (meta.get("poster") or meta.get("cover")
                            or meta.get("image") or meta.get("banner", ""))
    result["synopsis"]   = _unescape(
        meta.get("summary") or meta.get("synopsis")
        or meta.get("description") or "")
    result["numeric_id"] = numeric_id

    genres = meta.get("genres", meta.get("genre", []))
    if isinstance(genres, str):
        genres = [g.strip() for g in genres.split(",") if g.strip()]
    result["genres"] = genres or []

    studios = meta.get("studios", meta.get("studio", []))
    if isinstance(studios, str):
        studios = [s.strip() for s in studios.split(",") if s.strip()]
    elif isinstance(studios, list):
        studios = [s.get("name", s) if isinstance(s, dict) else str(s) for s in studios]
    result["studios"] = studios or []

    result["status"] = meta.get("status", "")
    aired = meta.get("aired", meta.get("year", meta.get("release", "")))
    result["aired"]  = str(aired) if aired else ""
    result["score"]  = str(meta.get("score", meta.get("rating", ""))) or ""


def _fill_result_from_scrape(result: dict, text: str, log=print):
    """Parse anime details from the HTML page source."""
    import html as _hlib

    # Title
    m = re.search(r'<h1[^>]*>\s*<span[^>]*>([^<]+)</span>', text)
    if not m:
        m = re.search(r'property="og:title"[^>]*content="([^"]+)"', text)
    if m and not result.get("title"):
        result["title"] = _hlib.unescape(m.group(1).strip())

    # Poster — try multiple patterns including cover_default
    for pat in [
        r'(https://i\.animepahe\.(?:pw|com|ru)/posters/[^"\s>]+)',
        r'(https://i\.animepahe\.(?:pw|com|ru)/covers/[^"\s>]+)',
        r'(https://i\.animepahe\.(?:pw|com|ru)/uploads/[^"\s>]+\.(?:jpg|jpeg|png|webp))',
        r'content="(https://i\.animepahe\.(?:pw|com|ru)/[^"]+\.(?:jpg|jpeg|png|webp))"',
        r'src="(https://i\.animepahe\.(?:pw|com|ru)/[^"]+\.(?:jpg|jpeg|png|webp))"',
        r'poster="(https://i\.animepahe\.(?:pw|com|ru)/[^"]+)"',
        r'image="(https://i\.animepahe\.(?:pw|com|ru)/[^"]+)"',
    ]:
        m = re.search(pat, text)
        if m and not result.get("poster"):
            result["poster"] = m.group(1)
            log(f"DEBUG: Poster found via pattern: {pat[:50]}... -> {result['poster'][:60]}")
            break
    
    # If still no poster, try og:image meta tag
    if not result.get("poster"):
        m = re.search(r'property="og:image"[^>]*content="([^"]+)"', text)
        if m:
            result["poster"] = _hlib.unescape(m.group(1).strip())
            log(f"DEBUG: Poster found via og:image: {result['poster'][:60]}")
    
    # If still no poster, log this
    if not result.get("poster"):
        log("DEBUG: No poster URL found in scraped HTML")

    # Synopsis - try multiple patterns
    for pat in [
        r'<div[^>]*class="[^"]*synopsis[^"]*"[^>]*>\s*<p[^>]*>([\s\S]*?)</p>',
        r'<div[^>]*id="synopsis"[^>]*>([\s\S]*?)</div>',
        r'<p[^>]*class="[^"]*summary[^"]*"[^>]*>([\s\S]*?)</p>',
        r'<div[^>]*class="[^"]*summary[^"]*"[^>]*>([\s\S]*?)</div>',
    ]:
        m = re.search(pat, text)
        if m and not result.get("synopsis"):
            synopsis = re.sub(r'<[^>]+>', '', m.group(1)).strip()
            result["synopsis"] = _hlib.unescape(synopsis)
            break

    # Score
    for pat in [
        r'(?:Score|Rating)[^<]*<[^>]*>\s*([\d.]+)',
        r'Score:\s*([\d.]+)',
        r'<span[^>]*>\s*([\d.]+)\s*</span>\s*<span[^>]*>Score',
    ]:
        m = re.search(pat, text)
        if m and not result.get("score"):
            result["score"] = m.group(1)
            break

    # Status
    for pat in [
        r'<p[^>]*>\s*Status[^<]*</p>\s*<p[^>]*>([^<]+)</p>',
        r'Status:\s*([^<\n]+)',
        r'<span[^>]*>\s*([^<]+)\s*</span>\s*<span[^>]*>Status',
    ]:
        m = re.search(pat, text)
        if m and not result.get("status"):
            result["status"] = _hlib.unescape(m.group(1).strip())
            break

    # Year / aired / season
    for pat in [
        r'(?:Season|Aired|Year)[^<]*<[^>]*>\s*([\w\s,]+(?:20|19)\d{2}[\w\s,]*)',
        r'Aired:\s*([^<\n]+)',
        r'Season:\s*([^<\n]+)',
    ]:
        m = re.search(pat, text)
        if m and not result.get("aired"):
            result["aired"] = _hlib.unescape(m.group(1).strip())
            break

    # Studio / Producer
    for pat in [
        r'<a[^>]+(?:studio|producer)[^>]*>([^<]+)</a>',
        r'Studio:\s*([^<\n]+)',
        r'Producer:\s*([^<\n]+)',
    ]:
        studios = re.findall(pat, text, re.I)
        if studios and not result.get("studios"):
            result["studios"] = [_hlib.unescape(s.strip()) for s in studios[:3]]
            break

    # Genres
    for pat in [
        r'<a[^>]+(?:genre|tag)[^>]*>([^<]+)</a>',
        r'Genre:\s*([^<\n]+)',
    ]:
        genres = re.findall(pat, text, re.I)
        if genres and not result.get("genres"):
            result["genres"] = [_hlib.unescape(g.strip()) for g in genres[:10]]
            break

    # Type (TV, OVA, Movie, etc.)
    for pat in [
        r'Type:\s*([^<\n]+)',
        r'<span[^>]*>\s*([^<]+)\s*</span>\s*<span[^>]*>Type',
    ]:
        m = re.search(pat, text)
        if m and not result.get("type"):
            result["type"] = _hlib.unescape(m.group(1).strip())
            break

    # Duration
    for pat in [
        r'Duration:\s*([^<\n]+)',
        r'<span[^>]*>\s*([^<]+)\s*</span>\s*<span[^>]*>Duration',
    ]:
        m = re.search(pat, text)
        if m and not result.get("duration"):
            result["duration"] = _hlib.unescape(m.group(1).strip())
            break

    # Theme
    for pat in [
        r'Theme:\s*([^<\n]+)',
        r'<span[^>]*>\s*([^<]+)\s*</span>\s*<span[^>]*>Theme',
    ]:
        m = re.search(pat, text)
        if m and not result.get("theme"):
            result["theme"] = _hlib.unescape(m.group(1).strip())
            break

    # Demographic
    for pat in [
        r'Demographic:\s*([^<\n]+)',
        r'<span[^>]*>\s*([^<]+)\s*</span>\s*<span[^>]*>Demographic',
    ]:
        m = re.search(pat, text)
        if m and not result.get("demographic"):
            result["demographic"] = _hlib.unescape(m.group(1).strip())
            break

    # Japanese title
    for pat in [
        r'Japanese:\s*([^<\n]+)',
        r'<span[^>]*>Japanese:</span>\s*<span[^>]*>([^<]+)</span>',
    ]:
        m = re.search(pat, text)
        if m and not result.get("title_japanese"):
            result["title_japanese"] = _hlib.unescape(m.group(1).strip())
            break

    # English title (if different from main title)
    for pat in [
        r'English:\s*([^<\n]+)',
        r'<span[^>]*>English:</span>\s*<span[^>]*>([^<]+)</span>',
    ]:
        m = re.search(pat, text)
        if m and not result.get("title_english"):
            result["title_english"] = _hlib.unescape(m.group(1).strip())
            break

    # Season
    for pat in [
        r'Season:\s*([^<\n]+)',
        r'<span[^>]*>Season:</span>\s*<span[^>]*>([^<]+)</span>',
    ]:
        m = re.search(pat, text)
        if m and not result.get("season"):
            result["season"] = _hlib.unescape(m.group(1).strip())
            break

    # External links (AniList, AniDB, ANN, Kitsu, MAL)
    external_links = []
    for pat in [
        r'href="(https://anilist\.co/anime/\d+)"',
        r'href="(https://anidb\.net/a\d+)"',
        r'href="(https://animenewsnetwork\.com/encyclopedia/anime\.php\?id=\d+)"',
        r'href="(https://kitsu\.io/anime/\d+)"',
        r'href="(https://myanimelist\.net/anime/\d+)"',
    ]:
        for m in re.finditer(pat, text):
            link = m.group(1)
            if link not in external_links:
                external_links.append(link)
    if external_links and not result.get("external_links"):
        result["external_links"] = external_links


def fetch_poster(anime_id: str, **cf_kw) -> str:
    try:
        return fetch_anime_info(anime_id, **cf_kw).get("poster", "")
    except Exception:
        return ""


# ── URL helpers ───────────────────────────────────────────────────────────────

def is_series_url(url: str) -> bool:
    return bool(SERIES_URL_RE.match(url))

def is_episode_url(url: str) -> bool:
    return bool(EPISODE_URL_RE.match(url))

def get_series_id(url: str) -> str:
    m = re.search(r"anime/([a-f0-9\-]{36})", url)
    if not m:
        raise ValueError(f"Cannot extract series ID from: {url}")
    return m.group(1)


# ── metadata ──────────────────────────────────────────────────────────────────

def fetch_metadata(url: str, is_series: bool, log=print,
                   use_cloudscraper: bool = False,
                   use_browser: bool = False, browser_type: str = "chrome",
                   browser_headless: bool = True, browser_incognito: bool = False,
                   use_flaresolverr: bool = False, stop_flag=None) -> dict:

    cf_kw = dict(use_cloudscraper=use_cloudscraper, use_browser=use_browser,
                 browser_type=browser_type, browser_headless=browser_headless,
                 browser_incognito=browser_incognito, use_flaresolverr=use_flaresolverr,
                 stop_flag=stop_flag)

    series_id = get_series_id(url) if is_series_url(url) else None
    if series_id:
        try:
            info = fetch_anime_info(series_id, log, **cf_kw)
            return {
                "title":         info.get("title", ""),
                "type":          info.get("type", ""),
                "episode_count": info.get("episodes", ""),
                "poster":        info.get("poster", ""),
                "session":       info.get("session", ""),
                "id":            series_id,
            }
        except Exception as e:
            log(f"API metadata failed: {e}, falling back to scraping")

    # Scrape fallback
    url  = _norm_page(url)
    log("Fetching metadata via scraping…")
    r    = _get(url, referer=PAGE_BASE, **cf_kw)
    r.raise_for_status()
    text = r.text.replace("\r\n", "").replace("\n", "").replace("\r", "")

    if is_series:
        title = ep_count = anime_type = poster = ""
        m = re.search(r'style=[^=]+title="([^"]+)"', text)
        if m: title = _unescape(m.group(1))
        m = re.search(r'Type:[^>]*title="[^"]*"[^>]*>([^<]+)</a>', text)
        if m: anime_type = _unescape(m.group(1))
        m = re.search(r'Episode[^>]*>\s*(\S*)</p', text)
        if m: ep_count = _unescape(m.group(1))
        m = re.search(r'(https://i\.animepahe\.(?:pw|com|ru)/(?:posters|covers)/[^"\s>]+)', text)
        if not m:
            m = re.search(r'content="(https://i\.animepahe\.(?:pw|com|ru)/[^"]+\.(?:jpg|jpeg|png|webp))"', text)
        if m: poster = m.group(1)
        return {"title": title, "type": anime_type, "episode_count": ep_count, "poster": poster}
    else:
        title = episode = poster = ""
        m = re.search(r'title="[^>]*>([^<]*)</a>\D*(\d*)<span', text)
        if m:
            title   = _unescape(m.group(1))
            episode = _unescape(m.group(2))
        m = re.search(r'(https://i\.animepahe\.(?:pw|com|ru)/(?:posters|covers)/[^"\s>]+)', text)
        if not m:
            m = re.search(r'content="(https://i\.animepahe\.(?:pw|com|ru)/[^"]+\.(?:jpg|jpeg|png|webp))"', text)
        if m: poster = m.group(1)
        return {"title": title, "episode": episode, "poster": poster}


def get_episode_count(series_id: str, url: str,
                      use_cloudscraper: bool = False,
                      use_browser: bool = False, browser_type: str = "chrome",
                      browser_headless: bool = True, browser_incognito: bool = False,
                      use_flaresolverr: bool = False, stop_flag=None) -> int:
    cf_kw = dict(use_cloudscraper=use_cloudscraper, use_browser=use_browser,
                 browser_type=browser_type, browser_headless=browser_headless,
                 browser_incognito=browser_incognito, use_flaresolverr=use_flaresolverr,
                 stop_flag=stop_flag)
    r = _get(
        f"{API_BASE}/api?m=release&id={series_id}&sort=episode_asc&page=1",
        referer=_norm_page(url), **cf_kw,
    )
    r.raise_for_status()
    return r.json().get("total", 0)


def _get_page(n: int) -> int:
    return max(1, (n + 29) // 30)


def fetch_series_episode_links(url: str, ep_range: tuple, log=print,
                               use_cloudscraper: bool = False,
                               use_browser: bool = False, browser_type: str = "chrome",
                               browser_headless: bool = True, browser_incognito: bool = False,
                               use_flaresolverr: bool = False, stop_flag=None) -> list:
    cf_kw     = dict(use_cloudscraper=use_cloudscraper, use_browser=use_browser,
                     browser_type=browser_type, browser_headless=browser_headless,
                     browser_incognito=browser_incognito, use_flaresolverr=use_flaresolverr,
                     stop_flag=stop_flag)
    page_url  = _norm_page(url)
    series_id = get_series_id(page_url)
    total     = get_episode_count(series_id, page_url, **cf_kw)
    start, end = ep_range

    if start > total or end > total:
        raise ValueError(f"Episode range {start}-{end} out of bounds (total: {total})")

    links = []
    for page in range(_get_page(start), _get_page(end) + 1):
        log(f"Fetching page {page}…")
        r = _get(
            f"{API_BASE}/api?m=release&id={series_id}&sort=episode_asc&page={page}",
            referer=page_url, **cf_kw,
        )
        r.raise_for_status()
        for ep in r.json().get("data", []):
            links.append(f"{PAGE_BASE}/play/{series_id}/{ep.get('session', '')}")

    offset = (_get_page(start) - 1) * 30
    return [lnk for i, lnk in enumerate(links) if start <= offset + i + 1 <= end]


def fetch_pahe_win_links(play_url: str, target_res: int, audio_lang: str,
                         use_cloudscraper: bool = False,
                         use_browser: bool = False, browser_type: str = "chrome",
                         browser_headless: bool = True, browser_incognito: bool = False,
                         use_flaresolverr: bool = False, stop_flag=None) -> dict:
    cf_kw    = dict(use_cloudscraper=use_cloudscraper, use_browser=use_browser,
                    browser_type=browser_type, browser_headless=browser_headless,
                    browser_incognito=browser_incognito, use_flaresolverr=use_flaresolverr,
                    stop_flag=stop_flag)
    play_url = _norm_page(play_url)
    r        = _get(play_url, referer=PAGE_BASE, **cf_kw)
    r.raise_for_status()
    text = r.text.replace("\r\n", "").replace("\n", "").replace("\r", "")

    candidates = []

    # ── Attempt 1: JSON in <script> tag: let links = {...} ────────────────────
    # AnimePahe embeds download links as JSON in a script tag like:
    # let links = {"1":{"720":{"kwik":"https://kwik.cx/e/...","kwik_pahewin":"https://pahe.win/..."},...}}
    m_json = re.search(r'let\s+links\s*=\s*(\{.*?\})\s*;?\s*(?:let|var|const|</)', text)
    if m_json:
        try:
            import json as _json
            links_json = _json.loads(m_json.group(1))
            for ep_key, resolutions in links_json.items():
                for res_str, sources in resolutions.items():
                    if isinstance(sources, dict):
                        pahe_win = sources.get("kwik_pahewin") or sources.get("kwik")
                        lang     = sources.get("audio", "jpn")
                        # normalise language code
                        lang_raw = lang.lower()
                        if "eng" in lang_raw or lang_raw in ("en", "dub"):
                            lang = "en"
                        elif "chi" in lang_raw or "zho" in lang_raw or lang_raw in ("zh",):
                            lang = "zh"
                        else:
                            lang = "jp"  # jpn, ja, jp → sub
                        try:
                            res = int(re.search(r'\d+', res_str).group())
                        except Exception:
                            res = 0
                        if pahe_win:
                            candidates.append({"dPaheLink": pahe_win, "epRes": res, "epLang": lang})
        except Exception:
            pass

    # ── Attempt 2: <a href="https://pahe.win/..."> anchor tags ──────────────
    if not candidates:
        for m in re.finditer(r'<a href="(https?://pahe\.win/\S*)"[^>]*>(.*?)</a>', text):
            d_link = _unescape(m.group(1))
            block  = m.group(2)
            res_m  = re.search(r'\b(\d{3,4})p\b', block)
            res    = int(res_m.group(1)) if res_m else 0
            lang   = "jp"
            for span in re.findall(r'<span[^>]*>([^<]*)</span>', block):
                s = span.strip().lower()
                if s in ("dub", "eng", "en"):  lang = "en"; break
                elif s in ("chi", "zh", "zho"): lang = "zh"; break
                elif s not in ("bd", ""):        lang = "jp"; break
            candidates.append({"dPaheLink": d_link, "epRes": res, "epLang": lang})

    # ── Attempt 3: kwik.cx links directly in page ─────────────────────────────
    if not candidates:
        for m in re.finditer(r'href="(https?://kwik\.cx/e/[^"]+)"', text):
            candidates.append({"dPaheLink": m.group(1), "epRes": 0, "epLang": "jp"})

    if not candidates:
        raise RuntimeError(f"No download links found on {play_url}")

    filtered = [c for c in candidates if c["epLang"] == audio_lang] or candidates

    if target_res == 0:    return max(filtered, key=lambda x: x["epRes"])
    elif target_res == -1: return min(filtered, key=lambda x: x["epRes"])
    else:
        exact = next((c for c in filtered if c["epRes"] == target_res), None)
        return exact or max(filtered, key=lambda x: x["epRes"])

