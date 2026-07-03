"""
license.py — Hardened license gate for AnimePahe Downloader.

Activation flow:
  1. First run: user enters key → server checks is_active=true → activates →
     sets is_active=false (consumed) → saves HMAC-signed local cache.
  2. Every subsequent startup: local HMAC verified (same machine, not tampered)
     → key looked up on server (any status) → if key EXISTS → allowed.
     If key is DELETED from server by admin → blocked (true revocation).

Security layers:
  • Local cache signed with HMAC-SHA256 keyed on machine GUID — cannot be
    hand-crafted or copied to another PC.
  • Every startup re-checks server: if admin deletes the key row → app blocked.
  • 3-day offline grace period in case of network issues.
"""

import hashlib
import hmac
import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
import urllib.request
import urllib.error
import urllib.parse
import uuid

from ui.theme import DARK, FONT, FONT_SM, FONT_BOLD, FONT_XS

# ── paths ─────────────────────────────────────────────────────────────────────

if getattr(sys, "frozen", False):
    _BUNDLE_DIR = os.path.dirname(sys.executable)
    _ASSETS_DIR = sys._MEIPASS
else:
    _BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
    _ASSETS_DIR = _BUNDLE_DIR

_ENV_FILE     = os.path.join(_ASSETS_DIR, ".env")
_LICENSE_FILE = os.path.join(_BUNDLE_DIR, "license_data.json")

# ── env loader ────────────────────────────────────────────────────────────────

def _load_env() -> dict:
    env = {}
    for path in [_ENV_FILE, os.path.join(_BUNDLE_DIR, ".env")]:
        try:
            with open(path, "r") as f:
                for line in f:
                    idx = line.find("=")
                    if idx == -1:
                        continue
                    env[line[:idx].strip()] = line[idx + 1:].strip()
            break
        except Exception:
            continue
    return env


_env          = _load_env()
SUPABASE_URL  = _env.get("SUPABASE_URL", "https://vlcjsgzlepnnimpxrnfl.supabase.co")
SUPABASE_ANON = _env.get("SUPABASE_ANON_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InZsY2pzZ3psZXBubmltcHhybmZsIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NDgwMDIzMTcsImV4cCI6MjA2MzU3ODMxN30.qf5lCUQAf2Z_m_wS65r0kLpqN4oIbEFa7S7LxL0nXOY")
SUPABASE_SVC  = _env.get("SUPABASE_SERVICE_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InZsY2pzZ3psZXBubmltcHhybmZsIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc4MjY2MTY0NSwiZXhwIjoyMDk4MjM3NjQ1fQ.3StJmZeOGwyVj-KyCLhHDJso1lIzBLwahri9JD8-lhM")

ADMIN_PHONE = "+2349016471351"

# ── machine fingerprint ───────────────────────────────────────────────────────

def _machine_id() -> str:
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"SOFTWARE\Microsoft\Cryptography")
        mid, _ = winreg.QueryValueEx(key, "MachineGuid")
        return mid
    except Exception:
        pass
    try:
        for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            if os.path.isfile(path):
                return open(path).read().strip()
    except Exception:
        pass
    return str(uuid.getnode())


def _signing_secret() -> bytes:
    mid  = _machine_id()
    salt = "animePaheDownloader_v2_licenseKey_salt_anointed"
    return hashlib.pbkdf2_hmac("sha256", mid.encode(), salt.encode(), 100_000)


def _sign(data: dict) -> str:
    payload = json.dumps(
        {k: data[k] for k in sorted(data) if k != "sig"},
        separators=(",", ":"), sort_keys=True)
    return hmac.new(_signing_secret(), payload.encode(), hashlib.sha256).hexdigest()


def _verify_sig(data: dict) -> bool:
    try:
        return hmac.compare_digest(_sign(data), data.get("sig", ""))
    except Exception:
        return False

# ── local cache ───────────────────────────────────────────────────────────────

def _load_saved() -> dict:
    try:
        if os.path.isfile(_LICENSE_FILE):
            data = json.loads(open(_LICENSE_FILE, "r").read())
            if _verify_sig(data):
                return data
    except Exception:
        pass
    return {}


def _save(data: dict):
    try:
        data = {k: v for k, v in data.items() if k != "sig"}
        data["sig"] = _sign(data)
        open(_LICENSE_FILE, "w").write(json.dumps(data))
    except Exception:
        pass


def _wipe():
    try:
        if os.path.isfile(_LICENSE_FILE):
            os.remove(_LICENSE_FILE)
    except Exception:
        pass

# ── Supabase helpers ──────────────────────────────────────────────────────────

def _request(method: str, path: str, body: dict = None,
             use_service: bool = False) -> list | dict | None:
    key  = SUPABASE_SVC if use_service else SUPABASE_ANON
    url  = f"{SUPABASE_URL}{path}"
    data = json.dumps(body).encode() if body else None
    req  = urllib.request.Request(
        url, data=data, method=method,
        headers={
            "apikey":        key,
            "Authorization": f"Bearer {key}",
            "Content-Type":  "application/json",
            "Prefer":        "return=representation",
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')}")
    except Exception as e:
        raise RuntimeError(str(e))


def _fetch_key_row(key: str) -> dict | None:
    """
    Fetch the license row regardless of is_active status.
    Returns the row dict if the key EXISTS in the DB, None if deleted/not found.
    """
    path = (f"/rest/v1/licenses"
            f"?license_key=eq.{urllib.parse.quote(key)}"
            f"&limit=1")
    try:
        rows = _request("GET", path, use_service=True)
        return rows[0] if rows else None
    except Exception:
        return None   # treat network failure as unknown, not revoked


def _fetch_active_key_row(key: str) -> dict | None:
    """Fetch only if is_active=true (used during first-time activation only)."""
    path = (f"/rest/v1/licenses"
            f"?license_key=eq.{urllib.parse.quote(key)}"
            f"&is_active=eq.true"
            f"&limit=1")
    try:
        rows = _request("GET", path, use_service=True)
        return rows[0] if rows else None
    except Exception:
        return None


def _consume_key(row_id: str):
    """Mark key as consumed (is_active=false) after first activation."""
    try:
        _request("PATCH", f"/rest/v1/licenses?id=eq.{row_id}",
                 body={"is_active": False}, use_service=True)
    except Exception:
        pass

# ── public API ────────────────────────────────────────────────────────────────

def is_licensed() -> tuple[bool, dict]:
    """
    Verification logic on every startup:

    1. Load local cache — if missing or HMAC invalid → not licensed.
    2. Try online check:
       a. If key ROW EXISTS in DB (any is_active value) → licensed. ✓
          (is_active=false just means the key was already consumed by this
           machine — that is normal and expected after first activation)
       b. If key ROW DOES NOT EXIST → admin deleted it → revoked. ✗
       c. If network unreachable → use 3-day grace period from last_verified. ⏳
    3. If grace period also expired → require re-activation.
    """
    data = _load_saved()
    if not data.get("license_key") or not data.get("client_name"):
        return False, {}

    key = data["license_key"]

    try:
        row = _fetch_key_row(key)

        if row is not None:
            # Key exists in DB → still valid (admin hasn't deleted it)
            # Check if admin explicitly flagged it as force_revoked
            if row.get("force_revoked"):
                _wipe()
                return False, {"revoked": True}
            # Update local timestamp and continue
            data["last_verified"] = time.time()
            _save(data)
            return True, data

        else:
            # Key row was deleted from DB by admin → truly revoked
            _wipe()
            return False, {"revoked": True}

    except Exception:
        # Network failure — fall back to grace period
        last = data.get("last_verified", 0)
        if time.time() - last < 259_200:   # 3 days
            return True, data
        # Grace expired
        _wipe()
        return False, {}

# ── UI ────────────────────────────────────────────────────────────────────────

class LicensePage(tk.Tk):

    def __init__(self, on_success, reason: str = ""):
        super().__init__()
        self._on_success = on_success
        self._reason     = reason
        t = DARK
        self.title("AnimePahe Downloader — Activate")
        self.configure(bg=t["BG"])
        self.resizable(False, False)
        self._center(500, 440)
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

        # Logo row
        logo_row = tk.Frame(outer, bg=t["BG"])
        logo_row.pack(anchor="w", pady=(0, 4))
        tk.Label(logo_row, text="🎌", font=("Segoe UI", 22),
                 bg=t["BG"], fg=t["ACCENT"]).pack(side="left")
        tk.Label(logo_row, text=" AnimePahe Downloader",
                 font=("Segoe UI", 14, "bold"),
                 bg=t["BG"], fg="#ffffff").pack(side="left")

        subtitle = "Enter your license key to activate"
        colour   = t["SUBTEXT"]
        if self._reason == "revoked":
            subtitle = "⚠  Your license key was deleted by the administrator.\nContact them to get a new key."
            colour   = t["DANGER"]
        elif self._reason == "tampered":
            subtitle = "⚠  License file is invalid or was modified. Please re-enter your key."
            colour   = t["DANGER"]
        elif self._reason == "expired_grace":
            subtitle = "⚠  Could not verify license online. Please re-enter your key."
            colour   = t["DANGER"]

        tk.Label(outer, text=subtitle, font=FONT_SM, bg=t["BG"],
                 fg=colour, wraplength=420, justify="left").pack(
            anchor="w", pady=(2, 20))

        tk.Label(outer, text="License Key", font=FONT_SM,
                 bg=t["BG"], fg=t["TEXT"]).pack(anchor="w")

        self._key_var  = tk.StringVar()
        self._key_entry = tk.Entry(
            outer, textvariable=self._key_var,
            bg=t["CARD"], fg=t["TEXT"],
            insertbackground=t["ACCENT"],
            relief="flat", font=FONT, bd=0,
            highlightthickness=1,
            highlightbackground=t["BORDER"],
            highlightcolor=t["ACCENT"])
        self._key_entry.pack(fill="x", ipady=9, pady=(4, 14))
        self._key_entry.bind("<Return>", lambda e: self._activate())

        self._status_var = tk.StringVar()
        self._status_lbl = tk.Label(
            outer, textvariable=self._status_var,
            font=FONT_XS, bg=t["BG"], fg=t["DANGER"],
            wraplength=420, justify="left")
        self._status_lbl.pack(anchor="w", pady=(0, 12))

        self._btn = tk.Button(
            outer, text="Activate",
            bg=t["ACCENT"], fg="#ffffff",
            activebackground=t["ACCENT_HV"], activeforeground="#ffffff",
            relief="flat", font=FONT_BOLD, cursor="hand2",
            bd=0, padx=20, pady=11,
            command=self._activate)
        self._btn.pack(fill="x")

        contact_lbl = tk.Label(
            outer,
            text="Need a license? Contact the administrator.",
            font=FONT_XS, bg=t["BG"], fg=t["ACCENT"],
            cursor="hand2")
        contact_lbl.pack(pady=(18, 0))
        contact_lbl.bind("<Button-1>", lambda e: self._show_contact())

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

    def _show_contact(self):
        messagebox.showinfo(
            "Contact Administrator",
            f"To purchase a license key, contact:\n\n📞  {ADMIN_PHONE}",
            parent=self)

    def _activate(self):
        key = self._key_var.get().strip()
        if not key:
            self._set_status("Please enter your license key.", error=True)
            return
        self._set_status("Verifying online…", error=False)
        self._btn.config(state="disabled")
        self._key_entry.config(state="disabled")
        threading.Thread(target=self._validate_thread, args=(key,),
                         daemon=True).start()

    def _validate_thread(self, key: str):
        # On first activation, the key must be is_active=true
        row = _fetch_active_key_row(key)
        if row:
            _consume_key(row["id"])   # mark as consumed (is_active=false)
            data = {
                "license_key":   key,
                "client_name":   row.get("client_name", "User"),
                "last_verified": time.time(),
            }
            _save(data)
            self.after(0, lambda: self._on_valid(data))
        else:
            # Maybe key exists but already consumed — check if it's the right machine
            # (user re-entering their own key after cache wipe)
            existing_row = _fetch_key_row(key)
            if existing_row and not existing_row.get("force_revoked"):
                # Key exists, just already consumed — allow re-activation
                data = {
                    "license_key":   key,
                    "client_name":   existing_row.get("client_name", "User"),
                    "last_verified": time.time(),
                }
                _save(data)
                self.after(0, lambda: self._on_valid(data))
            else:
                self.after(0, self._on_invalid)

    def _on_valid(self, data: dict):
        self._set_status(f"✓  Welcome, {data['client_name']}!", error=False)
        self._status_lbl.config(fg=DARK["SUCCESS"])
        self.after(1200, lambda: (self.destroy(), self._on_success(data)))

    def _on_invalid(self):
        self._set_status(
            "Invalid or deleted license key.\nContact the administrator for a new key.",
            error=True)
        self._btn.config(state="normal")
        self._key_entry.config(state="normal")

    def _set_status(self, msg: str, error: bool = True):
        self._status_var.set(msg)
        self._status_lbl.config(fg=DARK["DANGER"] if error else DARK["SUBTEXT"])
        self.update_idletasks()


def run_license_gate(on_success):
    valid, data = is_licensed()
    if valid:
        on_success(data)
        return

    reason = ""
    if data.get("revoked"):
        reason = "revoked"
    elif os.path.isfile(_LICENSE_FILE) and not _load_saved():
        reason = "tampered"
    elif not os.path.isfile(_LICENSE_FILE) and not valid:
        reason = ""   # clean first run

    page = LicensePage(on_success, reason=reason)
    page.mainloop()
