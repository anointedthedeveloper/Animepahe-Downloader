# AnimePahe Downloader

> Download anime episodes from AnimePahe with a clean desktop GUI — supports batch downloads, Cloudflare bypass, resumable downloads, and concurrent episode fetching.

![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python) ![Platform](https://img.shields.io/badge/Platform-Windows-lightgrey?logo=windows) ![License](https://img.shields.io/badge/License-MIT-green)

---

## Features

- **Search & Browse** — Search anime by name with live autocomplete suggestions
- **Batch Download** — Select and download multiple episodes at once
- **Concurrent Downloads** — Up to 3 simultaneous downloads with per-episode progress tracking
- **Resumable Downloads** — Automatically resumes interrupted downloads using HTTP Range headers
- **Cloudflare Bypass** — Built-in support for FlareSolverr, undetected-chromedriver, cloudscraper, and browser-based bypass
- **Quality Selection** — Choose Max, Min, or a specific resolution (360p / 720p / 1080p)
- **Audio Track Selection** — Japanese (sub) or English (dub) where available
- **Download Queue** — Queue multiple anime series and process them sequentially
- **Size Estimation** — Estimate total download size before committing
- **Dark / Light / Midnight Themes** — Full theme support across the entire UI
- **Windows Notifications** — Desktop toast notifications on download start, complete, and error
- **Sleep Prevention** — Prevents Windows from sleeping during active downloads

---

## Screenshots

> Coming soon

---

## Requirements

- Windows 10 / 11
- Python 3.11+
- `curl` available in PATH
- FlareSolverr (optional but recommended for Cloudflare bypass)

Install Python dependencies:

```bash
pip install -r requirements.txt
```

---

## Installation

```bash
git clone https://github.com/anointedthedeveloper/Animepahe-Downloader.git
cd Animepahe-Downloader
pip install -r requirements.txt
python app.py
```

---

## Cloudflare Bypass Setup (Recommended)

AnimePahe uses Cloudflare protection. For the best experience:

1. Place `flaresolverr.exe` inside the `fs/` folder next to `app.py`
2. The app will auto-launch FlareSolverr on startup
3. Alternatively, go to **Settings** and choose a different bypass method:
   - `FlareSolverr` — recommended
   - `undetected-chromedriver` — headless Chrome bypass
   - `cloudscraper` — lightweight fallback
   - `Browser` — manual browser session

---

## Usage

1. Run `python app.py`
2. Use the **Browse** tab to search or paste an AnimePahe series/episode URL
3. Click **Fetch Episodes** to load the episode list
4. Select episodes and choose quality/audio settings
5. Click **Start Download** or **Add to Queue**
6. Monitor progress in the **Downloads** or **Queue** tab

---

## Project Structure

```
app.py              # Main GUI application (Tkinter)
animepahe.py        # AnimePahe scraper & API client
kwik.py             # Kwik.cx link extractor
downloader.py       # curl-based downloader with resume & stall detection
flaresolverr.py     # FlareSolverr launcher & CF cookie solver
browser.py          # Selenium/UC browser bypass
session.py          # Shared HTTP session with CF cookie management
queue_manager.py    # Download queue logic
notifications.py    # Windows toast notifications
pages/              # UI pages (Browse, Downloads, Queue, Settings, Log)
ui/                 # Theme, widgets, logo
```

---

## Keywords

anime downloader, animepahe downloader, download anime windows, animepahe python, anime batch downloader, cloudflare bypass anime, kwik downloader, anime episode downloader GUI, python anime scraper, animepahe GUI tool

---

## Disclaimer

This tool is for personal use only. Respect the terms of service of the websites you access. The developer is not responsible for any misuse.

---

## Author

Built by [@anointedthedeveloper](https://github.com/anointedthedeveloper)
