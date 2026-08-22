import io
import threading
import tkinter as tk
from tkinter import ttk, messagebox

import animepahe
import session as _sess
from ui.theme import (FONT, FONT_SM, FONT_BOLD, FONT_LG, FONT_XS,
                      parse_range)
from ui.widgets import Spinner, AutoSuggest, FadeLabel

# Shared image cache: url -> PhotoImage (keeps refs alive)
_IMG_CACHE: dict = {}


def _fetch_image_bytes(url: str) -> bytes:
    """Fetch image bytes using curl with CF cookies (i.animepahe.pw is CF-protected)."""
    import subprocess, sys, tempfile, os
    import session as _sess
    agent = _sess._solved_ua or _sess.UA
    # i.animepahe.pw is CF-protected, needs animepahe cf_clearance cookie
    cookie_str = _sess._build_cookie_str("https://animepahe.pw")
    _curl = "curl.exe" if sys.platform == "win32" else "curl"
    _nw = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    fd, tmp = tempfile.mkstemp(suffix=".img")
    os.close(fd)
    try:
        cmd = [
            _curl, "-s", "--max-time", "15", "--connect-timeout", "10",
            "-L", "--max-redirs", "3",
            "-A", agent,
            "-H", "Referer: https://animepahe.pw/",
            "-H", f"Cookie: {cookie_str}",
            "-H", "Accept: image/webp,image/apng,image/*,*/*;q=0.8",
            "-H", "Accept-Language: en-US,en;q=0.9",
            "-o", tmp, url,
        ]
        subprocess.run(cmd, capture_output=True, timeout=20, creationflags=_nw)
        raw = open(tmp, "rb").read()
        return raw if len(raw) > 200 else b""
    except Exception:
        return b""
    finally:
        try: os.unlink(tmp)
        except: pass


# ── Hero slideshow data ────────────────────────────────────────────────────────
_SLIDES = [
    {
        "icon": "🎌",
        "title": "Welcome to AnimePahe Downloader",
        "body": "Paste a series or episode URL in the field above, then click Fetch.\nYour episode list will appear here with thumbnails.",
    },
    {
        "icon": "🔍",
        "title": "Search while you type",
        "body": "Type an anime name (not a URL) in the search field and\nauto-complete suggestions will appear instantly.",
    },
    {
        "icon": "⬇",
        "title": "Flexible quality & language",
        "body": "Choose Max / Min or a specific resolution (1080p, 720p…).\nSelect Japanese, English dub, or Chinese audio.",
    },
    {
        "icon": "🛡",
        "title": "Cloudflare bypass built-in",
        "body": "If the site is blocked, head to Settings and choose\nundetected-chromedriver (best) or FlareSolverr.",
    },
    {
        "icon": "📦",
        "title": "Batch downloads",
        "body": "Fetch a full series, cherry-pick episodes with checkboxes,\nthen start up to 5 concurrent downloads.",
    },
]

# How many rows above/below the viewport to keep loaded (lazy-load buffer)
_LAZY_BUFFER_PX = 300


class BrowsePage(tk.Frame):
    def __init__(self, parent, app):
        self.app = app
        t = app.t
        super().__init__(parent, bg=t["BG"])
        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._slide_idx  = 0
        self._slide_job  = None
        self._hero_shown = True
        self._suggest    = None

        # Lazy-load state
        self._thumb_pending: dict[int, tuple] = {}   # row_idx → (url, label)
        self._thumb_loaded:  set[int]         = set()
        self._lazy_job = None

        self._build(t)
        self._start_slideshow()

    def _build(self, t):
        self._build_anime_header(t)
        self._build_url_card(t)
        self._build_episode_section(t)

    # ── anime header ──────────────────────────────────────────────────────────

    def _build_anime_header(self, t):
        # Outer frame with canvas for background image
        hdr_outer = tk.Frame(self, bg=t["CARD"])
        hdr_outer.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 0))
        hdr_outer.grid_columnconfigure(0, weight=1)
        hdr_outer.grid_rowconfigure(0, weight=1)
        self._hdr_outer = hdr_outer

        # Background canvas for banner image
        self._banner_canvas = tk.Canvas(hdr_outer, bg=t["CARD"], highlightthickness=0)
        self._banner_canvas.grid(row=0, column=0, sticky="nsew")
        self._banner_img_id = None
        self._banner_photo  = None
        self._banner_canvas.bind("<Configure>", self._on_banner_resize)

        # Overlay frame on top of canvas — drives the canvas height
        hdr = tk.Frame(self._banner_canvas, bg=t["CARD"], padx=24, pady=16)
        self._banner_canvas.create_window(0, 0, window=hdr, anchor="nw", tags="overlay")
        def _on_canvas_cfg(e):
            self._banner_canvas.itemconfig("overlay", width=e.width)
            self._on_banner_resize()
        self._banner_canvas.bind("<Configure>", _on_canvas_cfg)
        # Make canvas match overlay height
        hdr.bind("<Configure>",
            lambda e: self._banner_canvas.configure(height=e.height))
        hdr.grid_columnconfigure(1, weight=1)
        hdr.configure(bg=t["CARD"])
        self._hdr = hdr

        # Poster — taller to show more detail
        self._poster_lbl = tk.Label(
            hdr, text="📺", bg=t["CARD"], fg=t["SUBTEXT"],
            font=("Segoe UI", 28), width=7, height=6, relief="flat")
        self._poster_lbl.grid(row=0, column=0, rowspan=4, padx=(0, 16), sticky="n")

        name_frame = tk.Frame(hdr, bg=t["CARD"])
        name_frame.grid(row=0, column=1, sticky="ew")
        name_frame.grid_columnconfigure(0, weight=1)

        self._title_lbl = FadeLabel(
            name_frame,
            target_fg=t["TEXT"],
            bg=t["CARD"],
            text="AnimePahe Downloader",
            font=FONT_LG, anchor="w")
        self._title_lbl.grid(row=0, column=0, sticky="w")

        self._meta_lbl = FadeLabel(
            name_frame,
            target_fg=t["SUBTEXT"],
            bg=t["CARD"],
            text="Paste a URL and click Fetch to load episodes.",
            font=FONT_SM, anchor="w")
        self._meta_lbl.grid(row=1, column=0, sticky="w")

        # Episode count label (updated once exact count is known)
        self._epcount_lbl = tk.Label(
            name_frame, text="", bg=t["CARD"], fg=t["ACCENT"],
            font=FONT_SM, anchor="w")
        self._epcount_lbl.grid(row=2, column=0, sticky="w")

        # ── Details strip: score · status · studio ──────────────────────────
        self._details_strip = tk.Frame(hdr, bg=t["CARD"])
        self._details_strip.grid(row=1, column=1, sticky="ew", pady=(4, 0))
        self._details_strip.grid_columnconfigure(0, weight=1)
        self._details_strip.grid_remove()

        self._score_lbl = tk.Label(self._details_strip, text="", bg=t["CARD"],
                                   fg=t["SUBTEXT"], font=FONT_XS, anchor="w")
        self._score_lbl.grid(row=0, column=0, sticky="w")

        # ── Genre tags row ────────────────────────────────────────────────────
        self._genres_frame = tk.Frame(hdr, bg=t["CARD"])
        self._genres_frame.grid(row=4, column=1, sticky="ew", pady=(4, 0))
        self._genres_frame.grid_remove()

        # ── Synopsis row ──────────────────────────────────────────────────────
        self._synopsis_outer = tk.Frame(hdr, bg=t["CARD"])
        self._synopsis_outer.grid(row=5, column=1, sticky="ew", pady=(6, 0))
        self._synopsis_outer.grid_columnconfigure(0, weight=1)
        self._synopsis_outer.grid_remove()

        self._synopsis_lbl = tk.Label(
            self._synopsis_outer, text="", bg=t["CARD"],
            fg=t["SUBTEXT"], font=FONT_XS, anchor="nw",
            justify="left", wraplength=560)
        self._synopsis_lbl.grid(row=0, column=0, sticky="ew")

        # Fetching spinner
        self._spinner = Spinner(hdr, size=28,
                                color=t["ACCENT"], bg=t["CARD"],
                                thickness=3, speed=30)
        self._spinner.grid(row=0, column=2, rowspan=2, padx=(8, 0))
        self._spinner.grid_remove()

    def _on_banner_resize(self, event=None):
        """Rescale the banner image to fill the canvas width."""
        if self._banner_raw is None:
            return
        try:
            from PIL import Image, ImageTk, ImageFilter
            w = self._banner_canvas.winfo_width()
            h = self._banner_canvas.winfo_height()
            if w < 10 or h < 10:
                return
            img = self._banner_raw.copy()
            # Scale to fill width, crop height
            ratio = w / img.width
            new_h = int(img.height * ratio)
            img = img.resize((w, max(new_h, h)), Image.LANCZOS)
            if new_h > h:
                img = img.crop((0, 0, w, h))
            # Darken + blur for readability
            img = img.filter(ImageFilter.GaussianBlur(radius=8))
            # Overlay dark tint
            tint = Image.new("RGBA", img.size, (0, 0, 0, 160))
            img = img.convert("RGBA")
            img = Image.alpha_composite(img, tint)
            photo = ImageTk.PhotoImage(img)
            self._banner_photo = photo
            if self._banner_img_id:
                self._banner_canvas.itemconfig(self._banner_img_id, image=photo)
            else:
                self._banner_img_id = self._banner_canvas.create_image(
                    0, 0, anchor="nw", image=photo, tags="bg")
                self._banner_canvas.tag_lower("bg", "overlay")
        except Exception:
            pass

    def _update_anime_header(self, title: str, meta_str: str, poster_url: str):
        self._title_lbl.config(text=title, fg=self.app.t["TEXT"])
        self._title_lbl.fade_in()
        self._meta_lbl.config(
            text=meta_str if meta_str else "Loaded successfully.",
            fg=self.app.t["SUBTEXT"])
        self._meta_lbl.fade_in(delay_ms=120)
        self._epcount_lbl.config(text="")   # reset until exact count arrives
        # Reset details panels when loading a new anime
        self._details_strip.grid_remove()
        self._genres_frame.grid_remove()
        self._synopsis_outer.grid_remove()
        # Reset poster + banner back to placeholder
        self._poster_lbl.config(image="", text="📺", width=7, height=6,
                                font=("Segoe UI", 26))
        self._banner_raw = None
        self._banner_photo = None
        self._banner_img_id = None
        self._banner_canvas.delete("bg")
        self._current_poster_url = poster_url  # track to avoid stale overwrites
        # Use poster URL for banner background, or default if none provided
        if poster_url:
            threading.Thread(
                target=self._load_poster, args=(poster_url,), daemon=True
            ).start()
        else:
            # Use default cover if no poster available
            default_cover = "https://i.animepahe.pw/uploads/defaults/cover_default1.webp"
            self._current_poster_url = default_cover
            threading.Thread(
                target=self._load_poster, args=(default_cover,), daemon=True
            ).start()

    def show_anime_details(self, details: dict):
        """Populate and reveal the details panel (genres, studio, synopsis, poster)."""
        if not details:
            return
        t = self.app.t

        # ── Score / status / studio / year strip ───────────────────────────
        parts = []
        score   = details.get("score", "")
        status  = details.get("status", "")
        studios = details.get("studios", [])
        aired   = details.get("aired", "")
        ep_type = details.get("type", "")
        year    = ""
        if aired:
            import re as _re
            m = _re.search(r"(\d{4})", str(aired))
            if m:
                year = m.group(1)
        if score:
            parts.append(f"⭐ {score}")
        if ep_type:
            parts.append(ep_type)
        if year:
            parts.append(year)
        if status:
            parts.append(status)
        if studios:
            parts.append("🎬 " + ", ".join(studios[:2]))
        if parts:
            self._score_lbl.config(text="  ·  ".join(parts))
            self._details_strip.grid()

        # ── Genre tags ────────────────────────────────────────────────────
        for w in self._genres_frame.winfo_children():
            w.destroy()
        genres = details.get("genres", [])
        if genres:
            for genre in genres[:8]:
                tag = tk.Label(
                    self._genres_frame, text=genre,
                    bg=t["BADGE_BG"], fg="white",
                    font=FONT_XS, padx=6, pady=2, relief="flat")
                tag.pack(side="left", padx=(0, 4), pady=2)
            self._genres_frame.grid()

        # ── Additional details: theme, demographic, duration, season ───────────
        # Create a new frame for additional metadata if it doesn't exist
        if not hasattr(self, "_meta_strip"):
            self._meta_strip = tk.Frame(self._hdr, bg=t["CARD"])
            self._meta_strip.grid(row=2, column=1, sticky="ew", pady=(2, 0))
            self._meta_lbl = tk.Label(self._meta_strip, text="", bg=t["CARD"],
                                       fg=t["SUBTEXT"], font=FONT_XS, anchor="w")
            self._meta_lbl.grid(row=0, column=0, sticky="w")
        
        meta_parts = []
        duration = details.get("duration", "")
        theme = details.get("theme", "")
        demographic = details.get("demographic", "")
        season = details.get("season", "")
        
        if duration:
            meta_parts.append(f"⏱ {duration}")
        if theme:
            meta_parts.append(f"🎭 {theme}")
        if demographic:
            meta_parts.append(f"👥 {demographic}")
        if season:
            meta_parts.append(f"📅 {season}")
        
        if meta_parts:
            self._meta_lbl.config(text="  ·  ".join(meta_parts))
            self._meta_strip.grid()
        else:
            self._meta_strip.grid_remove()

        # ── Alternative titles (Japanese, English) ───────────────────────────
        # Create a frame for alternative titles if it doesn't exist
        if not hasattr(self, "_alt_titles_strip"):
            self._alt_titles_strip = tk.Frame(self._hdr, bg=t["CARD"])
            self._alt_titles_strip.grid(row=3, column=1, sticky="ew", pady=(2, 0))
            self._alt_titles_lbl = tk.Label(self._alt_titles_strip, text="", bg=t["CARD"],
                                             fg=t["SUBTEXT"], font=FONT_XS, anchor="w")
            self._alt_titles_lbl.grid(row=0, column=0, sticky="w")
        
        alt_title_parts = []
        title_jp = details.get("title_japanese", "")
        title_en = details.get("title_english", "")
        
        if title_jp:
            alt_title_parts.append(f"🇯🇵 {title_jp}")
        if title_en and title_en != details.get("title", ""):
            alt_title_parts.append(f"🇬🇧 {title_en}")
        
        if alt_title_parts:
            self._alt_titles_lbl.config(text="  ·  ".join(alt_title_parts))
            self._alt_titles_strip.grid()
        else:
            self._alt_titles_strip.grid_remove()

        # ── Synopsis (full) ───────────────────────────────────────────────
        synopsis = details.get("synopsis", "").strip()
        if synopsis:
            self._synopsis_lbl.config(text=synopsis)
            self._synopsis_outer.grid()

        # ── External links ───────────────────────────────────────────────────
        external_links = details.get("external_links", [])
        if external_links:
            # Create external links frame if it doesn't exist
            if not hasattr(self, "_external_links_strip"):
                self._external_links_strip = tk.Frame(self._hdr, bg=t["CARD"])
                self._external_links_strip.grid(row=6, column=1, sticky="ew", pady=(4, 0))
                self._external_links_lbl = tk.Label(self._external_links_strip, text="", bg=t["CARD"],
                                                   fg=t["ACCENT"], font=FONT_XS, anchor="w", cursor="hand2")
                self._external_links_lbl.grid(row=0, column=0, sticky="w")
            
            # Format external links as clickable text
            link_names = []
            for link in external_links:
                if "anilist" in link:
                    link_names.append("AniList")
                elif "anidb" in link:
                    link_names.append("AniDB")
                elif "animenewsnetwork" in link:
                    link_names.append("ANN")
                elif "kitsu" in link:
                    link_names.append("Kitsu")
                elif "myanimelist" in link:
                    link_names.append("MAL")
            
            if link_names:
                links_text = "🔗 " + " · ".join(link_names)
                self._external_links_lbl.config(text=links_text)
                self._external_links_strip.grid()
            else:
                self._external_links_strip.grid_remove()
        elif hasattr(self, "_external_links_strip"):
            self._external_links_strip.grid_remove()

        # ── Better poster + banner if available ───────────────────────────
        poster = details.get("poster", "")
        if poster:
            self._current_poster_url = poster
            threading.Thread(
                target=self._load_poster, args=(poster,), daemon=True
            ).start()

    def update_episode_count(self, total: int, series_title: str = ""):
        """Called from app thread once the exact episode count is known."""
        lbl = f"{total} episodes" + (f" — {series_title}" if series_title else "")
        self._epcount_lbl.config(text=lbl, fg=self.app.t["ACCENT"])

    def show_size_estimate(self, msg: str):
        """Update the episode count label with a size estimate suffix."""
        if hasattr(self, "_epcount_lbl"):
            cur = self._epcount_lbl.cget("text")
            # Strip any previous estimate
            if "  ·  ~" in cur:
                cur = cur.split("  ·  ~")[0]
            if msg:
                self._epcount_lbl.config(text=f"{cur}  ·  ~{msg}")

    def _load_poster(self, url: str):
        if getattr(self, "_current_poster_url", url) != url:
            return
        try:
            from PIL import Image, ImageTk
            raw_data = _IMG_CACHE.get(url + "_raw")
            if not raw_data:
                raw_data = _fetch_image_bytes(url)
                if not raw_data or len(raw_data) < 200:
                    raise ValueError("empty response")
                _IMG_CACHE[url + "_raw"] = raw_data

            img = Image.open(io.BytesIO(raw_data))
            self._banner_raw = img.copy()
            poster_img = img.resize((90, 126), Image.LANCZOS)
            photo = ImageTk.PhotoImage(poster_img)
            _IMG_CACHE[url] = photo
            self._poster_photo = photo

            def _apply(ph=photo):
                if getattr(self, "_current_poster_url", url) == url:
                    self._poster_lbl.config(
                        image=ph, text="", width=90, height=126,
                        font=FONT_SM, relief="flat")
                    self.after(120, self._on_banner_resize)
            self.after(0, _apply)
        except Exception:
            pass

    # ── URL card ──────────────────────────────────────────────────────────────

    def _build_url_card(self, t):
        card = tk.Frame(self, bg=t["CARD"], padx=24, pady=14)
        card.grid(row=1, column=0, sticky="ew", padx=20, pady=(6, 0))
        card.grid_columnconfigure(1, weight=1)
        self._url_card = card

        tk.Label(card, text="URL", fg=t["SUBTEXT"], bg=t["CARD"],
                 font=FONT_BOLD, width=5, anchor="w").grid(row=0, column=0, sticky="w")

        self._url_entry = tk.Entry(
            card, textvariable=self.app.link_var,
            bg=t["PANEL"], fg=t["TEXT"],
            insertbackground=t["ACCENT"], relief="flat", font=FONT,
            highlightthickness=1,
            highlightbackground=t["BORDER"], highlightcolor=t["ACCENT"])
        self._url_entry.grid(row=0, column=1, sticky="ew", padx=(8, 10), ipady=4)
        self._url_entry.insert(0, "Paste AnimePahe series or episode URL…")
        self._url_entry.config(fg=t["SUBTEXT"])
        self._url_entry.bind("<FocusIn>",  self._ph_clear)
        self._url_entry.bind("<FocusOut>", self._ph_restore)
        self._url_entry.bind("<KeyRelease>", lambda e: self.app.validate_url())

        # Auto-suggest on URL entry
        self._suggest = AutoSuggest(
            entry=self._url_entry,
            app=self.app,
            fetch_fn=lambda q, page=1: animepahe.search_anime(
                q, log=lambda _: None, page=page,
                **{k: v for k, v in self.app._cf_kw().items() if k != "stop_flag"}),
            on_select=self._on_suggest_select,
        )

        tk.Label(card, text="Range", fg=t["SUBTEXT"], bg=t["CARD"],
                 font=FONT_SM, anchor="w").grid(row=0, column=2, padx=(0, 4), sticky="w")
        self._range_entry = tk.Entry(
            card, textvariable=self.app.fetch_range_var,
            bg=t["PANEL"], fg=t["TEXT"],
            insertbackground=t["ACCENT"], relief="flat", font=FONT, width=8,
            highlightthickness=1,
            highlightbackground=t["BORDER"], highlightcolor=t["ACCENT"])
        self._range_entry.grid(row=0, column=3, padx=(0, 8))

        self._paste_btn = self._btn(card, "📋 Paste", self.app.paste_url,
                                    t["HDR_BTN"], t["TEXT"])
        self._paste_btn.grid(row=0, column=4, padx=(0, 4))

        self._fetch_btn = self._btn(card, "🔄 Fetch", self.app.fetch_episodes,
                                    t["ACCENT"], "white")
        self._fetch_btn.grid(row=0, column=5, padx=(0, 4))

        self._stop_fetch_btn = self._btn(card, "✕ Stop", self.app.stop_fetch,
                                         t["DANGER"], "white")
        self._stop_fetch_btn.grid(row=0, column=6)
        self._stop_fetch_btn.config(state="disabled")

        # Status row
        self._url_status_var = tk.StringVar(value="")
        self._url_status_lbl = tk.Label(
            card, textvariable=self._url_status_var,
            fg=t["SUBTEXT"], bg=t["CARD"], font=FONT_SM, anchor="w")
        self._url_status_lbl.grid(row=1, column=1, columnspan=5, sticky="w", pady=(4, 0))

    def _btn(self, parent, text, cmd, bg, fg):
        b = tk.Button(parent, text=text, command=cmd,
                      bg=bg, fg=fg,
                      activebackground=self.app.t["ACCENT_HV"],
                      activeforeground="white",
                      relief="flat", font=FONT_SM, cursor="hand2",
                      bd=0, padx=12, pady=6)
        return b

    def _on_suggest_select(self, result: dict):
        """Called when user picks an auto-suggest result."""
        session = result.get("session", "")
        if session:
            url = f"https://animepahe.pw/anime/{session}"
        else:
            url = result.get("url", "")
        if url:
            self.app.link_var.set(url)
            self._url_entry.config(fg=self.app.t["TEXT"])
            self.app.validate_url()
            self.after(100, self.app.fetch_episodes)

    def set_url_status(self, msg: str, color: str):
        self._url_status_var.set(msg)
        self._url_status_lbl.config(fg=color)

    def set_fetching(self, active: bool):
        if active:
            self._fetch_btn.config(state="disabled", text="⏳ Fetching…")
            self._stop_fetch_btn.config(state="normal")
            self._spinner.grid()
            self._spinner.start()
        else:
            self._fetch_btn.config(state="normal", text="🔄 Fetch")
            self._stop_fetch_btn.config(state="disabled")
            self._spinner.stop()
            self._spinner.grid_remove()

    def _ph_clear(self, event):
        if self._url_entry.get() == "Paste AnimePahe series or episode URL…":
            self._url_entry.delete(0, "end")
            self._url_entry.config(fg=self.app.t["TEXT"])

    def _ph_restore(self, event):
        if not self._url_entry.get():
            self._url_entry.insert(0, "Paste AnimePahe series or episode URL…")
            self._url_entry.config(fg=self.app.t["SUBTEXT"])

    # ── hero slideshow ────────────────────────────────────────────────────────

    def _start_slideshow(self):
        self._schedule_slide()

    def _schedule_slide(self):
        if self._slide_job:
            self.after_cancel(self._slide_job)
        self._slide_job = self.after(4200, self._next_slide)

    def _next_slide(self):
        if not self._hero_shown:
            return
        self._slide_idx = (self._slide_idx + 1) % len(_SLIDES)
        self._animate_slide()
        self._schedule_slide()

    def _animate_slide(self):
        if not (self._hero_shown and hasattr(self, "_slide_icon_lbl")):
            return
        slide = _SLIDES[self._slide_idx]
        self._slide_icon_lbl.config(text=slide["icon"])
        self._slide_title_lbl.config(text=slide["title"], fg=self.app.t["BG"])
        self._slide_body_lbl.config(text=slide["body"], fg=self.app.t["BG"])
        self._slide_title_lbl._target_fg = self.app.t["TEXT"]
        self._slide_body_lbl._target_fg  = self.app.t["SUBTEXT"]
        self._slide_title_lbl.fade_in()
        self._slide_body_lbl.fade_in(delay_ms=100)
        self._update_slide_dots()

    def _update_slide_dots(self):
        if not hasattr(self, "_slide_dots"):
            return
        t = self.app.t
        for i, dot in enumerate(self._slide_dots):
            dot.config(fg=t["ACCENT"] if i == self._slide_idx else t["BORDER"])

    # ── episode section ───────────────────────────────────────────────────────

    def _build_episode_section(self, t):
        outer = tk.Frame(self, bg=t["BG"])
        outer.grid(row=2, column=0, sticky="nsew", padx=20, pady=(8, 16))
        outer.grid_rowconfigure(0, weight=1)
        outer.grid_columnconfigure(0, weight=1)
        self._ep_outer = outer

        # ── Hero (shown when no episodes loaded) ──
        self._hero = tk.Frame(outer, bg=t["BG"])
        self._hero.grid(row=0, column=0, sticky="nsew")

        hero_inner = tk.Frame(self._hero, bg=t["CARD"], padx=48, pady=36)
        hero_inner.place(relx=0.5, rely=0.5, anchor="center")
        self._hero_inner = hero_inner

        s = _SLIDES[0]
        self._banner_raw = None  # PIL Image for the banner

        self._slide_icon_lbl = tk.Label(
            hero_inner, text=s["icon"],
            font=("Segoe UI", 52), bg=t["CARD"], fg=t["ACCENT"])
        self._slide_icon_lbl.pack(pady=(0, 10))

        self._slide_title_lbl = FadeLabel(
            hero_inner, target_fg=t["TEXT"], bg=t["CARD"],
            text=s["title"], font=FONT_LG)
        self._slide_title_lbl.pack()
        self._slide_title_lbl.fade_in()

        self._slide_body_lbl = FadeLabel(
            hero_inner, target_fg=t["SUBTEXT"], bg=t["CARD"],
            text=s["body"], font=FONT_SM, justify="center")
        self._slide_body_lbl.pack(pady=(6, 14))
        self._slide_body_lbl.fade_in(delay_ms=150)

        # Dot indicators
        dots_frame = tk.Frame(hero_inner, bg=t["CARD"])
        dots_frame.pack()
        self._slide_dots = []
        for i in range(len(_SLIDES)):
            d = tk.Label(dots_frame, text="●", font=("Segoe UI", 8),
                         bg=t["CARD"],
                         fg=t["ACCENT"] if i == 0 else t["BORDER"],
                         cursor="hand2")
            d.pack(side="left", padx=3)
            d.bind("<Button-1>", lambda e, idx=i: self._jump_slide(idx))
            self._slide_dots.append(d)

        # ── Episode list area ──
        ep_container = tk.Frame(outer, bg=t["BG"])
        ep_container.grid(row=0, column=0, sticky="nsew")
        ep_container.grid_rowconfigure(1, weight=1)
        ep_container.grid_columnconfigure(0, weight=1)
        self._ep_container = ep_container

        # Controls bar
        ctrl = tk.Frame(ep_container, bg=t["CARD"], padx=16, pady=10)
        ctrl.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ctrl.grid_columnconfigure(3, weight=1)
        self._ep_ctrl = ctrl

        self._ep_count_var = tk.StringVar(value="Episodes")
        tk.Label(ctrl, textvariable=self._ep_count_var,
                 fg=t["SUBTEXT"], bg=t["CARD"],
                 font=FONT_BOLD, anchor="w").grid(row=0, column=0, padx=(0, 10), sticky="w")

        self._last5_var = tk.BooleanVar(value=False)
        self._last5_chk = tk.Checkbutton(
            ctrl, text="Last 5", variable=self._last5_var,
            bg=t["CARD"], fg=t["TEXT"], selectcolor=t["CHK_BG"],
            activebackground=t["CARD"], font=FONT_SM, cursor="hand2",
            command=self._filter_episodes)
        self._last5_chk.grid(row=0, column=1, padx=(0, 8))

        self._ep_filter_var = tk.StringVar()
        self._ep_filter_var.trace_add("write", lambda *_: self._filter_episodes())
        self._filter_entry = tk.Entry(
            ctrl, textvariable=self._ep_filter_var,
            bg=t["PANEL"], fg=t["SUBTEXT"],
            insertbackground=t["ACCENT"], relief="flat", font=FONT_SM, width=16,
            highlightthickness=1,
            highlightbackground=t["BORDER"], highlightcolor=t["ACCENT"])
        self._filter_entry.insert(0, "Filter episodes…")
        self._filter_entry.bind("<FocusIn>",  self._filter_ph_clear)
        self._filter_entry.bind("<FocusOut>", self._filter_ph_restore)
        self._filter_entry.grid(row=0, column=2, padx=(0, 12), sticky="ew")

        tk.Label(ctrl, text="Quality", fg=t["SUBTEXT"], bg=t["CARD"],
                 font=FONT_SM).grid(row=0, column=3, padx=(0, 4), sticky="e")
        self._q_cb = ttk.Combobox(
            ctrl, textvariable=self.app.quality_var, width=8,
            values=["Max", "Min", "1080", "720", "480", "360"],
            state="readonly", font=FONT_SM)
        self._q_cb.grid(row=0, column=4, padx=(0, 10))

        tk.Label(ctrl, text="Audio", fg=t["SUBTEXT"], bg=t["CARD"],
                 font=FONT_SM).grid(row=0, column=5, padx=(0, 4))
        self._a_cb = ttk.Combobox(
            ctrl, textvariable=self.app.audio_var, width=14,
            values=["jp (Sub — Japanese)", "en (Dub — English)", "zh (Chinese)"],
            state="readonly", font=FONT_SM)
        self._a_cb.grid(row=0, column=6)

        # Episode list canvas area
        list_border = tk.Frame(ep_container, bg=t["BORDER"], padx=1, pady=1)
        list_border.grid(row=1, column=0, sticky="nsew")
        list_border.grid_rowconfigure(0, weight=1)
        list_border.grid_columnconfigure(0, weight=1)
        self._list_border = list_border

        list_bg = tk.Frame(list_border, bg=t["LIST_BG"])
        list_bg.grid(row=0, column=0, sticky="nsew")
        list_bg.grid_rowconfigure(0, weight=1)
        list_bg.grid_columnconfigure(0, weight=1)
        self._list_bg = list_bg

        self._ep_canvas = tk.Canvas(list_bg, bg=t["LIST_BG"], highlightthickness=0)
        self._ep_sb = ttk.Scrollbar(list_bg, orient="vertical",
                                    command=self._ep_canvas.yview)
        self._ep_canvas.configure(yscrollcommand=self._ep_sb.set)
        self._ep_inner = tk.Frame(self._ep_canvas, bg=t["LIST_BG"])
        self._ep_win = self._ep_canvas.create_window(
            (0, 0), window=self._ep_inner, anchor="nw")

        self._ep_inner.bind("<Configure>", self._on_inner_cfg)
        self._ep_canvas.bind("<Configure>", self._on_canvas_cfg)
        self._ep_canvas.bind("<MouseWheel>", self._on_scroll)
        self._ep_canvas.bind("<Button-4>",
                             lambda e: self._ep_canvas.yview_scroll(-1, "units"))
        self._ep_canvas.bind("<Button-5>",
                             lambda e: self._ep_canvas.yview_scroll(1, "units"))

        self._ep_canvas.grid(row=0, column=0, sticky="nsew")
        self._ep_sb.grid(row=0, column=1, sticky="ns")

        # Start with hero on top
        self._hero.tkraise()

    def _jump_slide(self, idx: int):
        self._slide_idx = idx
        self._animate_slide()
        self._schedule_slide()

    def _on_inner_cfg(self, event):
        self._ep_canvas.configure(scrollregion=self._ep_canvas.bbox("all"))

    def _on_canvas_cfg(self, event):
        self._ep_canvas.itemconfig(self._ep_win, width=event.width)

    def _on_scroll(self, event):
        self._ep_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self._schedule_lazy_load()

    def _filter_ph_clear(self, event):
        if self._filter_entry.get() == "Filter episodes…":
            self._filter_entry.delete(0, "end")
            self._filter_entry.config(fg=self.app.t["TEXT"])

    def _filter_ph_restore(self, event):
        if not self._filter_entry.get():
            self._filter_entry.insert(0, "Filter episodes…")
            self._filter_entry.config(fg=self.app.t["SUBTEXT"])

    def _filter_episodes(self):
        flt      = self._ep_filter_var.get().strip().lower()
        is_last5 = self._last5_var.get()
        total    = len(self.app.episode_vars)
        skip_flt = (flt in ("", "filter episodes…"))

        for i, (var, label, url) in enumerate(self.app.episode_vars):
            rows  = self._ep_inner.grid_slaves(row=i + 2)
            frame = rows[0] if rows else None
            if frame is None:
                continue
            show = True
            if not skip_flt and flt not in label.lower():
                show = False
            if is_last5 and i < total - 5:
                show = False
            if show:
                frame.grid()
            else:
                frame.grid_remove()

    # ── lazy thumbnail loading ────────────────────────────────────────────────

    def _schedule_lazy_load(self, delay_ms: int = 80):
        """Debounced trigger for viewport-based thumbnail loading."""
        if self._lazy_job:
            self.after_cancel(self._lazy_job)
        self._lazy_job = self.after(delay_ms, self._do_lazy_load)

    def _do_lazy_load(self):
        """Load thumbnails for rows currently visible in the canvas viewport."""
        self._lazy_job = None
        if not self._thumb_pending:
            return

        try:
            canvas   = self._ep_canvas
            inner    = self._ep_inner
            c_h      = canvas.winfo_height()
            total_h  = inner.winfo_reqheight()
            if total_h == 0:
                return

            # Fraction range of the scrolled region that is visible
            y_frac   = canvas.yview()
            top_px   = y_frac[0] * total_h
            bot_px   = y_frac[1] * total_h

            # Add buffer zone
            top_px  -= _LAZY_BUFFER_PX
            bot_px  += _LAZY_BUFFER_PX

            # Walk pending items and fire loads for visible ones
            to_load = []
            for row_idx, (url, label) in list(self._thumb_pending.items()):
                try:
                    y = label.winfo_y()
                    h = label.winfo_reqheight()
                except Exception:
                    continue
                if top_px <= y + h and y <= bot_px:
                    to_load.append(row_idx)

            for row_idx in to_load:
                if row_idx in self._thumb_pending:
                    url, label = self._thumb_pending.pop(row_idx)
                    self._thumb_loaded.add(row_idx)
                    threading.Thread(
                        target=self._load_thumbnail,
                        args=(url, label, row_idx),
                        daemon=True
                    ).start()
        except Exception:
            pass

    # ── episode list population ───────────────────────────────────────────────

    def populate_episodes(self, raw_episodes: list, title: str, series_id: str,
                          total_count: int = 0):
        """
        Render episode rows.  `total_count` is the authoritative episode count
        returned by the API (may be > len(raw_episodes) if a range was fetched).
        """
        t = self.app.t
        self.app.series_title = title
        self.app.series_id    = series_id
        self.app.episode_data = raw_episodes
        self.app.thumb_images = {}

        # Reset lazy-load state
        self._thumb_pending.clear()
        self._thumb_loaded.clear()
        if self._lazy_job:
            self.after_cancel(self._lazy_job)
            self._lazy_job = None

        for w in self._ep_inner.winfo_children():
            w.destroy()
        self.app.episode_vars.clear()

        # Switch from hero to episode list
        self._hero_shown = False
        if self._slide_job:
            self.after_cancel(self._slide_job)
        self._ep_container.tkraise()

        # Update control bar episode count
        count_label = (
            f"Episodes ({len(raw_episodes)} of {total_count})"
            if total_count and total_count != len(raw_episodes)
            else f"Episodes ({len(raw_episodes)})"
        )
        self._ep_count_var.set(count_label)

        # Update header episode count label
        if total_count:
            self._epcount_lbl.config(
                text=f"{total_count} episodes total",
                fg=self.app.t["ACCENT"])
        else:
            self._epcount_lbl.config(text="")

        if not raw_episodes:
            tk.Label(self._ep_inner, text="No episodes found.",
                     fg=t["DANGER"], bg=t["LIST_BG"], font=FONT_SM).grid(
                row=0, column=0, padx=20, pady=10)
            return

        self._ep_inner.grid_columnconfigure(0, weight=1)

        # Column header
        hdr = tk.Frame(self._ep_inner, bg=t["BORDER"])
        hdr.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 2))
        hdr.grid_columnconfigure(2, weight=1)
        for col, (txt, w) in enumerate([(" ✓ ", 4), ("Thumbnail", 12),
                                         ("Episode", 0), ("▶", 3), ("Audio", 8), ("Tag", 6)]):
            kw = {"sticky": "w"} if col == 2 else {}
            tk.Label(hdr, text=txt, bg=t["BORDER"], fg=t["SUBTEXT"],
                     font=FONT_XS, width=w).grid(row=0, column=col, **kw)

        # Select all/none row
        sel_row = tk.Frame(self._ep_inner, bg=t["CARD"])
        sel_row.grid(row=1, column=0, sticky="ew", padx=4, pady=(2, 4))
        tk.Button(sel_row, text="✓ All", command=self._select_all,
                  bg=t["HDR_BTN"], fg=t["TEXT"], relief="flat", font=FONT_XS,
                  cursor="hand2", bd=0, padx=8, pady=3).pack(side="left", padx=(8, 4))
        tk.Button(sel_row, text="✗ None", command=self._deselect_all,
                  bg=t["HDR_BTN"], fg=t["TEXT"], relief="flat", font=FONT_XS,
                  cursor="hand2", bd=0, padx=8, pady=3).pack(side="left", padx=(0, 8))
        ep_summary = (f"{len(raw_episodes)} episodes shown"
                      + (f" / {total_count} total" if total_count and
                         total_count != len(raw_episodes) else ""))
        tk.Label(sel_row, text=ep_summary,
                 bg=t["CARD"], fg=t["SUBTEXT"], font=FONT_XS).pack(side="left")

        # Build rows — thumbnails registered in _thumb_pending (lazy)
        for i, ep in enumerate(raw_episodes):
            ep_num   = ep.get("episode", i + 1)
            ep_title = ep.get("title") or f"Episode {ep_num}"
            session  = ep.get("session", "")
            snap_url = ep.get("snapshot", "")
            audio    = ep.get("audio", "jpn")
            filler   = ep.get("filler", 0)
            play_url = f"https://animepahe.pw/play/{series_id}/{session}"
            label    = f"Ep {ep_num} — {ep_title}"

            var = tk.BooleanVar(value=True)
            self.app.episode_vars.append((var, label, play_url))

            row_bg = t["LIST_BG"] if i % 2 == 0 else t["ROW_ALT"]
            row = tk.Frame(self._ep_inner, bg=row_bg,
                           highlightthickness=1, highlightbackground=row_bg)
            row.grid(row=i + 2, column=0, sticky="ew", padx=4, pady=1)
            row.grid_columnconfigure(2, weight=1)

            row.bind("<Enter>",
                     lambda e, f=row: f.config(highlightbackground=t["ACCENT"]))
            row.bind("<Leave>",
                     lambda e, f=row, bg=row_bg: f.config(highlightbackground=bg))

            cb = tk.Checkbutton(row, variable=var, bg=row_bg,
                                activebackground=row_bg, selectcolor=t["CHK_BG"],
                                cursor="hand2", relief="flat", bd=0)
            cb.grid(row=0, column=0, padx=(10, 4), pady=6)

            thumb_lbl = tk.Label(row, text="🖼", bg=row_bg, fg=t["SUBTEXT"],
                                 width=12, height=4, font=FONT_XS, relief="flat")
            thumb_lbl.grid(row=0, column=1, padx=(0, 10), pady=5)

            info = tk.Frame(row, bg=row_bg)
            info.grid(row=0, column=2, sticky="ew", padx=(0, 8), pady=4)
            tk.Label(info, text=f"Ep {ep_num}", fg=t["ACCENT"],
                     bg=row_bg, font=FONT_BOLD, anchor="w").pack(anchor="w")
            tk.Label(info, text=ep_title, fg=t["TEXT"],
                     bg=row_bg, font=FONT_SM, anchor="w").pack(anchor="w")

            # Normalize audio field - API may return "jpn", "ja", "jp" for sub
            # The API returns audio as "jpn" for Japanese (sub), "eng" for English (dub)
            audio_norm = audio.lower().strip()
            # Debug: log the audio value to understand what we're getting
            # print(f"DEBUG: audio field = '{audio}' (normalized: '{audio_norm}')")
            
            if audio_norm in ("jpn", "ja", "jp", "japanese"):
                ac, at = t["ACCENT"], "Sub"
            elif audio_norm in ("eng", "en", "dub", "english"):
                ac, at = t["SUCCESS"], "Dub"
            elif audio_norm in ("chi", "zh", "zho", "chinese"):
                ac, at = t.get("WARN", t["SUBTEXT"]), "ZH"
            else:
                # Default to Sub if unknown (most anime is subbed)
                # This handles cases where audio might be empty or unexpected
                ac, at = t["ACCENT"], "Sub"
            # Stream button
            stream_btn = tk.Button(
                row, text="▶", bg=t["HDR_BTN"], fg=t["ACCENT"],
                relief="flat", font=FONT_XS, cursor="hand2", bd=0,
                padx=6, pady=2,
                command=lambda u=play_url, ep=ep_num: self._stream_episode(u, ep))
            stream_btn.grid(row=0, column=3, padx=(0, 4), pady=5)

            at_w = 7 if len(at) > 4 else 4
            tk.Label(row, text=at, fg="white", bg=ac,
                     font=FONT_XS, padx=6, pady=2, width=at_w).grid(
                row=0, column=4, padx=(0, 6), pady=5)

            tag_txt = "Filler" if filler else ""
            tag_col = "#f97316" if filler else row_bg
            tk.Label(row, text=tag_txt,
                     fg="white" if filler else row_bg,
                     bg=tag_col, font=FONT_XS, padx=4, pady=2, width=5).grid(
                row=0, column=5, padx=(0, 8), pady=5)

            # Register thumbnail for lazy loading
            if snap_url:
                self._thumb_pending[i] = (snap_url, thumb_lbl)

        self._ep_canvas.yview_moveto(0)

        # Trigger initial lazy load after layout settles
        self.after(150, self._schedule_lazy_load)

        # Keep loading as the user scrolls
        self._ep_canvas.bind("<<ScrollbarMoved>>", lambda e: self._schedule_lazy_load())

    def _stream_episode(self, play_url: str, ep_num: int):
        """Resolve stream URL and launch in mpv/vlc/browser."""
        import threading
        self.app._log_info(f"Resolving stream for episode {ep_num}…")
        threading.Thread(
            target=self._stream_thread, args=(play_url, ep_num), daemon=True).start()

    def _stream_thread(self, play_url: str, ep_num: int):
        import subprocess
        import webbrowser
        try:
            import animepahe as _ap
            import kwik as _kwik
            import session as _sess
            import player as _player
            cf_kw = {k: v for k, v in self.app._cf_kw().items() if k != "stop_flag"}
            qual_str = self.app.quality_var.get()
            target_res = 0
            if qual_str == "Min":   target_res = -1
            elif qual_str not in ("Max", ""): target_res = int(qual_str)
            audio = self.app.audio_var.get().split()[0]

            pahe       = _ap.fetch_pahe_win_links(play_url, target_res, audio, **cf_kw)
            dl_map     = _kwik.extract_kwik_link(pahe["dPaheLink"])
            stream_url = dl_map["directLink"]
            referer    = dl_map["referer"]
            cookies    = _sess._build_cookie_str(stream_url)
            ua         = _sess._solved_ua or _sess.UA
            title      = f"EP{ep_num:02d} — {self.app.series_title}"

            self.app._log_ok(f"Streaming EP{ep_num:02d}: {stream_url[:70]}…")

            # Try in-app VLC player first
            if _player.HAS_VLC:
                self.after(0, lambda u=stream_url, r=referer, c=cookies,
                                      a=ua, t=title:
                           _player.open_player(self.app, u, r, c, a, t))
                return

            # VLC not installed — try system mpv
            try:
                subprocess.Popen(
                    ["mpv",
                     f"--http-header-fields=Referer: {referer},Cookie: {cookies},User-Agent: {ua}",
                     f"--force-media-title={title}",
                     stream_url],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                self.app._log_ok("Opened in mpv")
                return
            except FileNotFoundError:
                pass

            # Try system vlc
            try:
                subprocess.Popen(
                    ["vlc", stream_url,
                     f"--http-referrer={referer}",
                     f"--http-user-agent={ua}",
                     "--play-and-exit"],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                self.app._log_ok("Opened in system VLC")
                return
            except FileNotFoundError:
                pass

            # Nothing available — open in browser as fallback
            self.app._log_info("Opening stream in browser (no media player found)...")
            webbrowser.open(stream_url)
            self.app._log_ok("Opened in default browser")

        except Exception as e:
            self.app._log_err(f"Stream failed: {e}")
            self.after(0, lambda err=str(e), ep=ep_num: messagebox.showerror(
                "Stream Error",
                f"Could not resolve stream for EP{ep:02d}:\n\n{err}\n\n"
                "Try downloading the episode instead.",
                parent=self.app
            ))

    def _show_stream_dialog(self, url: str, referer: str, ep_num: int):
        """Show an in-app dialog with the direct stream URL and install hints."""
        import tkinter as tk
        t = self.app.t
        win = tk.Toplevel(self.app)
        win.title(f"Stream EP{ep_num:02d}")
        win.configure(bg=t["BG"])
        win.resizable(False, False)
        win.grab_set()
        # Centre on parent
        win.update_idletasks()
        pw = self.app.winfo_width()
        ph = self.app.winfo_height()
        px = self.app.winfo_rootx()
        py = self.app.winfo_rooty()
        w, h = 560, 300
        win.geometry(f"{w}x{h}+{px+(pw-w)//2}+{py+(ph-h)//2}")

        outer = tk.Frame(win, bg=t["BG"], padx=24, pady=20)
        outer.pack(fill="both", expand=True)

        tk.Label(outer, text=f"\u25b6  Stream EP{ep_num:02d}",
                 bg=t["BG"], fg=t["TEXT"],
                 font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(outer,
                 text="mpv / vlc not found. Install mpv for one-click streaming.",
                 bg=t["BG"], fg=t["SUBTEXT"],
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 14))

        # URL box
        url_frame = tk.Frame(outer, bg=t["CARD"], padx=8, pady=6)
        url_frame.pack(fill="x")
        url_entry = tk.Entry(url_frame, bg=t["CARD"], fg=t["ACCENT"],
                             relief="flat", font=("Segoe UI", 8),
                             insertbackground=t["ACCENT"])
        url_entry.insert(0, url)
        url_entry.config(state="readonly")
        url_entry.pack(fill="x")

        btn_row = tk.Frame(outer, bg=t["BG"])
        btn_row.pack(fill="x", pady=(14, 0))

        def _copy():
            win.clipboard_clear()
            win.clipboard_append(url)
            copy_btn.config(text="\u2713 Copied!")
            win.after(1500, lambda: copy_btn.config(text="\U0001f4cb Copy URL"))

        def _open_mpv_site():
            import webbrowser
            webbrowser.open("https://mpv.io/installation/")

        copy_btn = tk.Button(btn_row, text="\U0001f4cb Copy URL", command=_copy,
                             bg=t["ACCENT"], fg="white", relief="flat",
                             font=("Segoe UI", 9), cursor="hand2",
                             bd=0, padx=14, pady=7)
        copy_btn.pack(side="left", padx=(0, 8))

        tk.Button(btn_row, text="\U0001f517 Get mpv", command=_open_mpv_site,
                  bg=t["HDR_BTN"], fg=t["TEXT"], relief="flat",
                  font=("Segoe UI", 9), cursor="hand2",
                  bd=0, padx=14, pady=7).pack(side="left", padx=(0, 8))

        tk.Button(btn_row, text="Close", command=win.destroy,
                  bg=t["HDR_BTN"], fg=t["TEXT"], relief="flat",
                  font=("Segoe UI", 9), cursor="hand2",
                  bd=0, padx=14, pady=7).pack(side="right")

        tk.Label(outer,
                 text="Tip: paste the URL into mpv, vlc, or any media player that supports HTTP headers.",
                 bg=t["BG"], fg=t["SUBTEXT"],
                 font=("Segoe UI", 8), wraplength=510, justify="left"
                 ).pack(anchor="w", pady=(12, 0))

    def _load_thumbnail(self, url: str, label: tk.Label, index: int):
        try:
            from PIL import Image, ImageTk
            if url in _IMG_CACHE:
                photo = _IMG_CACHE[url]
            else:
                data = _fetch_image_bytes(url)
                if not data:
                    raise ValueError("empty")
                img   = Image.open(io.BytesIO(data))
                img   = img.resize((96, 54), Image.LANCZOS)
                photo = ImageTk.PhotoImage(img)
                _IMG_CACHE[url] = photo
            self.app.thumb_images[index] = photo

            def _apply(lbl=label, ph=photo):
                try:
                    lbl.config(image=ph, text="", width=96, height=54)
                    lbl.image = ph
                except Exception:
                    pass
            self.after(0, _apply)
        except Exception:
            pass

    def _select_all(self):
        for var, _, _ in self.app.episode_vars:
            var.set(True)

    def _deselect_all(self):
        for var, _, _ in self.app.episode_vars:
            var.set(False)

    # ── theme ─────────────────────────────────────────────────────────────────

    def apply_theme(self):
        t = self.app.t
        self.configure(bg=t["BG"])
        self._hdr_outer.configure(bg=t["CARD"])
        self._banner_canvas.configure(bg=t["CARD"])
        self._hdr.configure(bg=t["CARD"])
        self._poster_lbl.configure(bg=t["CARD"], fg=t["SUBTEXT"])
        self._title_lbl.configure(bg=t["CARD"], fg=t["TEXT"])
        self._title_lbl._target_fg = t["TEXT"]
        self._title_lbl._bg_hex    = t["CARD"]
        self._meta_lbl.configure(bg=t["CARD"], fg=t["SUBTEXT"])
        self._meta_lbl._target_fg  = t["SUBTEXT"]
        self._meta_lbl._bg_hex     = t["CARD"]
        self._epcount_lbl.configure(bg=t["CARD"], fg=t["ACCENT"])
        self._spinner.set_color(t["ACCENT"])
        self._spinner.set_bg(t["CARD"])

        self._details_strip.configure(bg=t["CARD"])
        self._score_lbl.configure(bg=t["CARD"], fg=t["SUBTEXT"])
        self._genres_frame.configure(bg=t["CARD"])
        self._synopsis_outer.configure(bg=t["CARD"])
        self._synopsis_lbl.configure(bg=t["CARD"], fg=t["SUBTEXT"])

        self._url_card.configure(bg=t["CARD"])
        self._url_entry.configure(bg=t["PANEL"], fg=t["TEXT"],
                                  insertbackground=t["ACCENT"],
                                  highlightbackground=t["BORDER"],
                                  highlightcolor=t["ACCENT"])
        self._range_entry.configure(bg=t["PANEL"], fg=t["TEXT"],
                                    insertbackground=t["ACCENT"],
                                    highlightbackground=t["BORDER"],
                                    highlightcolor=t["ACCENT"])
        self._url_status_lbl.configure(bg=t["CARD"])
        self._paste_btn.configure(bg=t["HDR_BTN"], fg=t["TEXT"])
        self._fetch_btn.configure(bg=t["ACCENT"], fg="white")
        self._stop_fetch_btn.configure(bg=t["DANGER"], fg="white")

        self._ep_outer.configure(bg=t["BG"])
        self._ep_ctrl.configure(bg=t["CARD"])
        self._last5_chk.configure(bg=t["CARD"], fg=t["TEXT"],
                                  selectcolor=t["CHK_BG"])
        self._filter_entry.configure(bg=t["PANEL"], fg=t["TEXT"],
                                     insertbackground=t["ACCENT"],
                                     highlightbackground=t["BORDER"])
        self._list_border.configure(bg=t["BORDER"])
        self._list_bg.configure(bg=t["LIST_BG"])
        self._ep_canvas.configure(bg=t["LIST_BG"])
        self._ep_inner.configure(bg=t["LIST_BG"])

        # Hero
        self._hero.configure(bg=t["BG"])
        self._hero_inner.configure(bg=t["CARD"])
        self._slide_icon_lbl.configure(bg=t["CARD"], fg=t["ACCENT"])
        self._slide_title_lbl.configure(bg=t["CARD"], fg=t["TEXT"])
        self._slide_title_lbl._target_fg = t["TEXT"]
        self._slide_title_lbl._bg_hex    = t["CARD"]
        self._slide_body_lbl.configure(bg=t["CARD"], fg=t["SUBTEXT"])
        self._slide_body_lbl._target_fg  = t["SUBTEXT"]
        self._slide_body_lbl._bg_hex     = t["CARD"]
        for i, d in enumerate(self._slide_dots):
            d.configure(bg=t["CARD"],
                        fg=t["ACCENT"] if i == self._slide_idx else t["BORDER"])
        self._ep_container.configure(bg=t["BG"])
