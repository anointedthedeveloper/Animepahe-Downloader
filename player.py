"""
player.py — In-app video player for AnimePahe Downloader.

Uses python-vlc to embed VLC rendering directly into a Tkinter Toplevel window.
Provides: play/pause, seek bar, volume, fullscreen, episode title.

Requirements: pip install python-vlc  (VLC must also be installed on the system)
"""

import sys
import time
import threading
import tkinter as tk
from tkinter import ttk

# ── VLC availability check ────────────────────────────────────────────────────

try:
    import vlc as _vlc
    HAS_VLC = True
except Exception:
    HAS_VLC = False


def _fmt_time(secs: float) -> str:
    secs = max(0, int(secs))
    h, m, s = secs // 3600, (secs % 3600) // 60, secs % 60
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


class VideoPlayer(tk.Toplevel):
    """
    Full in-app video player.

    Usage:
        VideoPlayer(parent, stream_url, referer, cookies, ua, title)
    """

    def __init__(self, parent, stream_url: str, referer: str,
                 cookies: str, ua: str, title: str = ""):
        super().__init__(parent)
        self._url      = stream_url
        self._referer  = referer
        self._cookies  = cookies
        self._ua       = ua
        self._title    = title
        self._instance = None
        self._player   = None
        self._seeking  = False
        self._poll_job = None
        self._fullscreen_state = False

        # Theming — use dark player style regardless of app theme
        self._BG      = "#0d0d0d"
        self._CTRL_BG = "#1a1a1a"
        self._ACCENT  = "#a78bfa"
        self._TEXT    = "#e0e0e0"
        self._SUBTEXT = "#888888"

        self.title(f"▶  {title}" if title else "AnimePahe Player")
        self.configure(bg=self._BG)
        self.minsize(640, 420)
        self.geometry("900x560")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self._set_dark_titlebar()

        if HAS_VLC:
            self.after(200, self._init_vlc)
        else:
            self._show_no_vlc()

    # ── UI layout ─────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)
        self.grid_columnconfigure(0, weight=1)

        # Video canvas
        self._video_frame = tk.Frame(self, bg="black", cursor="none")
        self._video_frame.grid(row=0, column=0, sticky="nsew")
        # Double-click → fullscreen
        self._video_frame.bind("<Double-Button-1>", lambda e: self._toggle_fullscreen())
        # Click → play/pause
        self._video_frame.bind("<Button-1>", lambda e: self._toggle_play())

        # Controls bar
        ctrl = tk.Frame(self, bg=self._CTRL_BG, padx=12, pady=8)
        ctrl.grid(row=1, column=0, sticky="ew")
        ctrl.grid_columnconfigure(2, weight=1)
        self._ctrl = ctrl

        # Row 1: seek bar
        seek_row = tk.Frame(ctrl, bg=self._CTRL_BG)
        seek_row.grid(row=0, column=0, columnspan=6, sticky="ew", pady=(0, 6))
        seek_row.grid_columnconfigure(1, weight=1)

        self._time_var = tk.StringVar(value="0:00")
        tk.Label(seek_row, textvariable=self._time_var,
                 bg=self._CTRL_BG, fg=self._SUBTEXT,
                 font=("Segoe UI", 8), width=6, anchor="e").grid(
            row=0, column=0, padx=(0, 6))

        self._seek_var = tk.DoubleVar(value=0)
        self._seek_bar = ttk.Scale(
            seek_row, from_=0, to=1000, orient="horizontal",
            variable=self._seek_var, command=self._on_seek_drag)
        self._seek_bar.grid(row=0, column=1, sticky="ew")
        self._seek_bar.bind("<ButtonPress-1>",   lambda e: setattr(self, "_seeking", True))
        self._seek_bar.bind("<ButtonRelease-1>", self._on_seek_release)

        self._dur_var = tk.StringVar(value="0:00")
        tk.Label(seek_row, textvariable=self._dur_var,
                 bg=self._CTRL_BG, fg=self._SUBTEXT,
                 font=("Segoe UI", 8), width=6, anchor="w").grid(
            row=0, column=2, padx=(6, 0))

        # Row 2: buttons + volume
        btn_row = tk.Frame(ctrl, bg=self._CTRL_BG)
        btn_row.grid(row=1, column=0, columnspan=6, sticky="ew")
        btn_row.grid_columnconfigure(4, weight=1)

        def _ibtn(parent, text, cmd, width=3):
            return tk.Button(parent, text=text, command=cmd,
                             bg=self._CTRL_BG, fg=self._TEXT,
                             activebackground="#333", activeforeground="#fff",
                             relief="flat", font=("Segoe UI", 12),
                             bd=0, padx=6, pady=4, width=width,
                             cursor="hand2")

        self._play_btn = _ibtn(btn_row, "⏸", self._toggle_play)
        self._play_btn.grid(row=0, column=0, padx=(0, 2))

        _ibtn(btn_row, "⏮", self._restart).grid(row=0, column=1, padx=2)

        # Title label
        self._title_var = tk.StringVar(value=self._title)
        tk.Label(btn_row, textvariable=self._title_var,
                 bg=self._CTRL_BG, fg=self._SUBTEXT,
                 font=("Segoe UI", 9), anchor="w").grid(
            row=0, column=4, sticky="ew", padx=(14, 0))

        # Volume
        tk.Label(btn_row, text="🔊", bg=self._CTRL_BG, fg=self._SUBTEXT,
                 font=("Segoe UI", 10)).grid(row=0, column=5, padx=(0, 4))
        self._vol_var = tk.IntVar(value=100)
        vol_scale = ttk.Scale(btn_row, from_=0, to=100, orient="horizontal",
                              variable=self._vol_var, length=80,
                              command=self._on_volume)
        vol_scale.grid(row=0, column=6, padx=(0, 8))

        # Fullscreen
        _ibtn(btn_row, "⛶", self._toggle_fullscreen, width=2).grid(
            row=0, column=7, padx=(0, 0))

        # Speed
        self._speed_var = tk.StringVar(value="1×")
        speed_cb = ttk.Combobox(btn_row, textvariable=self._speed_var,
                                values=["0.5×","0.75×","1×","1.25×","1.5×","2×"],
                                state="readonly", width=5, font=("Segoe UI", 8))
        speed_cb.grid(row=0, column=8, padx=(8, 0))
        speed_cb.bind("<<ComboboxSelected>>", self._on_speed)

        # Style the seek bar and scale
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("Horizontal.TScale",
                    background=self._CTRL_BG,
                    troughcolor="#333333",
                    sliderlength=14,
                    sliderrelief="flat")

        # Keyboard shortcuts
        self.bind("<space>",       lambda e: self._toggle_play())
        self.bind("<Left>",        lambda e: self._skip(-10))
        self.bind("<Right>",       lambda e: self._skip(10))
        self.bind("<Up>",          lambda e: self._vol_delta(10))
        self.bind("<Down>",        lambda e: self._vol_delta(-10))
        self.bind("<f>",           lambda e: self._toggle_fullscreen())
        self.bind("<Escape>",      lambda e: self._exit_fullscreen())

    def _show_no_vlc(self):
        for w in self._video_frame.winfo_children():
            w.destroy()
        tk.Label(
            self._video_frame,
            text="⚠  python-vlc not installed\n\n"
                 "Run:  pip install python-vlc\n"
                 "VLC media player must also be installed on your system.\n\n"
                 "Download VLC: https://www.videolan.org/vlc/",
            bg="black", fg="#e0e0e0",
            font=("Segoe UI", 12), justify="center"
        ).place(relx=0.5, rely=0.5, anchor="center")

    # ── VLC init ──────────────────────────────────────────────────────────────

    def _init_vlc(self):
        try:
            # Build VLC instance with custom headers
            vlc_args = [
                "--no-xlib",
                "--quiet",
                f"--http-referrer={self._referer}",
                f"--http-user-agent={self._ua}",
            ]
            if self._cookies:
                vlc_args.append(f"--http-forward-cookies")

            self._instance = _vlc.Instance(*vlc_args)
            self._player   = self._instance.media_player_new()

            # Embed into our frame
            self.update_idletasks()
            wid = self._video_frame.winfo_id()
            if sys.platform == "win32":
                self._player.set_hwnd(wid)
            elif sys.platform == "darwin":
                self._player.set_nsobject(wid)
            else:
                self._player.set_xwindow(wid)

            # Build media with extra headers
            media = self._instance.media_new(self._url)
            media.add_option(f":http-referrer={self._referer}")
            media.add_option(f":http-user-agent={self._ua}")
            if self._cookies:
                media.add_option(f":http-cookie={self._cookies}")

            self._player.set_media(media)
            self._player.play()
            self._play_btn.config(text="⏸")

            # Start polling for position updates
            self._poll_job = self.after(500, self._poll_position)

        except Exception as e:
            tk.Label(
                self._video_frame,
                text=f"Player error:\n{e}",
                bg="black", fg="#ff6b6b",
                font=("Segoe UI", 10), justify="center"
            ).place(relx=0.5, rely=0.5, anchor="center")

    # ── playback controls ─────────────────────────────────────────────────────

    def _toggle_play(self):
        if not self._player:
            return
        if self._player.is_playing():
            self._player.pause()
            self._play_btn.config(text="▶")
        else:
            self._player.play()
            self._play_btn.config(text="⏸")

    def _restart(self):
        if not self._player:
            return
        self._player.set_time(0)
        self._player.play()
        self._play_btn.config(text="⏸")

    def _skip(self, secs: int):
        if not self._player:
            return
        t = self._player.get_time()
        self._player.set_time(max(0, t + secs * 1000))

    def _vol_delta(self, delta: int):
        new_vol = max(0, min(100, self._vol_var.get() + delta))
        self._vol_var.set(new_vol)
        if self._player:
            self._player.audio_set_volume(new_vol)

    def _on_volume(self, val):
        if self._player:
            self._player.audio_set_volume(int(float(val)))

    def _on_speed(self, event=None):
        if not self._player:
            return
        s = self._speed_var.get().replace("×", "")
        try:
            self._player.set_rate(float(s))
        except Exception:
            pass

    def _on_seek_drag(self, val):
        # Update time label while dragging but don't jump yet
        if self._player:
            dur = self._player.get_length()
            if dur > 0:
                pos = float(val) / 1000.0
                self._time_var.set(_fmt_time(dur * pos / 1000))

    def _on_seek_release(self, event):
        self._seeking = False
        if not self._player:
            return
        pos = self._seek_var.get() / 1000.0
        self._player.set_position(pos)

    # ── fullscreen ────────────────────────────────────────────────────────────

    def _toggle_fullscreen(self):
        self._fullscreen_state = not self._fullscreen_state
        self.attributes("-fullscreen", self._fullscreen_state)
        if self._fullscreen_state:
            self._ctrl.grid_remove()
        else:
            self._ctrl.grid()

    def _exit_fullscreen(self):
        if self._fullscreen_state:
            self._fullscreen_state = False
            self.attributes("-fullscreen", False)
            self._ctrl.grid()

    # ── position polling ──────────────────────────────────────────────────────

    def _poll_position(self):
        try:
            if self._player and not self._seeking:
                t   = self._player.get_time()    # ms
                dur = self._player.get_length()  # ms
                pos = self._player.get_position()  # 0.0–1.0

                if dur > 0:
                    self._time_var.set(_fmt_time(t / 1000))
                    self._dur_var.set(_fmt_time(dur / 1000))
                    self._seek_var.set(pos * 1000)

                # Update play/pause icon
                if self._player.is_playing():
                    self._play_btn.config(text="⏸")
                else:
                    state = self._player.get_state()
                    if state == _vlc.State.Ended:
                        self._play_btn.config(text="↺")
                    else:
                        self._play_btn.config(text="▶")
        except Exception:
            pass

        self._poll_job = self.after(500, self._poll_position)

    # ── cleanup ───────────────────────────────────────────────────────────────

    def _on_close(self):
        if self._poll_job:
            self.after_cancel(self._poll_job)
        try:
            if self._player:
                self._player.stop()
                self._player.release()
            if self._instance:
                self._instance.release()
        except Exception:
            pass
        self.destroy()

    def _set_dark_titlebar(self):
        try:
            import ctypes
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id()) or self.winfo_id()
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, ctypes.byref(ctypes.c_int(1)), ctypes.sizeof(ctypes.c_int))
            self.withdraw()
            self.deiconify()
        except Exception:
            pass


# ── launch helper ─────────────────────────────────────────────────────────────

def open_player(parent, stream_url: str, referer: str,
                cookies: str, ua: str, title: str = "") -> VideoPlayer:
    """Open the in-app video player. Returns the VideoPlayer window."""
    win = VideoPlayer(parent, stream_url, referer, cookies, ua, title)
    win.focus_set()
    return win
