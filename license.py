"""
license.py — Simple name prompt on first run. No license keys, no server checks.
"""

import json
import os
import tkinter as tk
from tkinter import messagebox

from ui.theme import DARK, FONT, FONT_SM, FONT_BOLD, FONT_XS

_PREFS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".prefs.json")


def _load_prefs() -> dict:
    try:
        with open(_PREFS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_prefs(data: dict):
    try:
        prefs = _load_prefs()
        prefs.update(data)
        with open(_PREFS_FILE, "w", encoding="utf-8") as f:
            json.dump(prefs, f)
    except Exception:
        pass


def is_licensed() -> tuple[bool, dict]:
    prefs = _load_prefs()
    name = prefs.get("user_name", "").strip()
    if name:
        return True, {"client_name": name}
    return False, {}


class LicensePage(tk.Tk):

    def __init__(self, on_success):
        super().__init__()
        self._on_success = on_success
        t = DARK
        self.title("AnimePahe Downloader — Welcome")
        self.configure(bg=t["BG"])
        self.resizable(False, False)
        self._center(460, 320)
        self._build(t)
        self._set_dark_titlebar()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _center(self, w, h):
        self.update_idletasks()
        x = (self.winfo_screenwidth()  - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build(self, t):
        outer = tk.Frame(self, bg=t["BG"], padx=44, pady=32)
        outer.pack(fill="both", expand=True)

        logo_row = tk.Frame(outer, bg=t["BG"])
        logo_row.pack(anchor="w", pady=(0, 4))
        tk.Label(logo_row, text="🎌", font=("Segoe UI", 22),
                 bg=t["BG"], fg=t["ACCENT"]).pack(side="left")
        tk.Label(logo_row, text=" AnimePahe Downloader",
                 font=("Segoe UI", 14, "bold"),
                 bg=t["BG"], fg="#ffffff").pack(side="left")

        tk.Label(outer, text="What's your name?",
                 font=FONT_SM, bg=t["BG"], fg=t["SUBTEXT"],
                 justify="left").pack(anchor="w", pady=(2, 20))

        tk.Label(outer, text="Your Name", font=FONT_SM,
                 bg=t["BG"], fg=t["TEXT"]).pack(anchor="w")

        self._name_var = tk.StringVar()
        self._name_entry = tk.Entry(
            outer, textvariable=self._name_var,
            bg=t["CARD"], fg=t["TEXT"],
            insertbackground=t["ACCENT"],
            relief="flat", font=FONT, bd=0,
            highlightthickness=1,
            highlightbackground=t["BORDER"],
            highlightcolor=t["ACCENT"])
        self._name_entry.pack(fill="x", ipady=9, pady=(4, 14))
        self._name_entry.bind("<Return>", lambda e: self._submit())
        self._name_entry.focus_set()

        self._status_var = tk.StringVar()
        tk.Label(outer, textvariable=self._status_var,
                 font=FONT_XS, bg=t["BG"], fg=t["DANGER"]).pack(anchor="w", pady=(0, 12))

        tk.Button(
            outer, text="Continue",
            bg=t["ACCENT"], fg="#ffffff",
            activebackground=t["ACCENT_HV"], activeforeground="#ffffff",
            relief="flat", font=FONT_BOLD, cursor="hand2",
            bd=0, padx=20, pady=11,
            command=self._submit).pack(fill="x")

        tk.Label(outer, text="by anointedthedeveloper",
                 font=("Segoe UI", 7, "italic"),
                 bg=t["BG"], fg=t["SUBTEXT"]).pack(pady=(14, 0))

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

    def _submit(self):
        name = self._name_var.get().strip()
        if not name:
            self._status_var.set("Please enter your name.")
            return
        _save_prefs({"user_name": name})
        data = {"client_name": name}
        self.destroy()
        self._on_success(data)


def run_license_gate(on_success):
    valid, data = is_licensed()
    if valid:
        on_success(data)
        return
    page = LicensePage(on_success)
    page.mainloop()
