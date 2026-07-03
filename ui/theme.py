import re

LIGHT = {
    "BG":        "#f0f4f8",
    "CARD":      "#ffffff",
    "PANEL":     "#f7f9fc",
    "BORDER":    "#dde3ed",
    "ACCENT":    "#5b5ef4",
    "ACCENT_HV": "#4338ca",
    "SUCCESS":   "#059669",
    "DANGER":    "#dc2626",
    "TEXT":      "#0f172a",
    "SUBTEXT":   "#64748b",
    "TERMINAL":  "#f7f9fc",
    "TERM_FG":   "#1e293b",
    "PROG_BG":   "#dde3ed",
    "HDR_BG":    "#ffffff",
    "HDR_BTN":   "#eef2f7",
    "CHK_BG":    "#ffffff",
    "LIST_BG":   "#f7f9fc",
    "LIST_SEL":  "#eef0ff",
    "ROW_ALT":   "#f7f9fc",
    "BADGE_BG":  "#5b5ef4",
    "SIDEBAR":   "#1a1b2e",
    "NAV_SEL":   "#252640",
    "NAV_TEXT":  "#9b9bc0",
    "WARN":      "#d97706",
}

DARK = {
    "BG":        "#0d0f16",
    "CARD":      "#161929",
    "PANEL":     "#161929",
    "BORDER":    "#252840",
    "ACCENT":    "#6366f1",
    "ACCENT_HV": "#4f46e5",
    "SUCCESS":   "#10b981",
    "DANGER":    "#ef4444",
    "TEXT":      "#e2e8f0",
    "SUBTEXT":   "#5f6680",
    "TERMINAL":  "#0d0f16",
    "TERM_FG":   "#c9d1e0",
    "PROG_BG":   "#252840",
    "HDR_BG":    "#161929",
    "HDR_BTN":   "#20233a",
    "CHK_BG":    "#161929",
    "LIST_BG":   "#0d0f16",
    "LIST_SEL":  "#1c1f38",
    "ROW_ALT":   "#111420",
    "BADGE_BG":  "#6366f1",
    "SIDEBAR":   "#080910",
    "NAV_SEL":   "#1c1f38",
    "NAV_TEXT":  "#7a7f9a",
    "WARN":      "#f59e0b",
}

MIDNIGHT = {
    "BG":        "#100e1e",
    "CARD":      "#19162e",
    "PANEL":     "#19162e",
    "BORDER":    "#2a2550",
    "ACCENT":    "#a78bfa",
    "ACCENT_HV": "#8b5cf6",
    "SUCCESS":   "#34d399",
    "DANGER":    "#f87171",
    "TEXT":      "#ede9fe",
    "SUBTEXT":   "#6e6a96",
    "TERMINAL":  "#100e1e",
    "TERM_FG":   "#d4cefd",
    "PROG_BG":   "#2a2550",
    "HDR_BG":    "#19162e",
    "HDR_BTN":   "#231f3e",
    "CHK_BG":    "#19162e",
    "LIST_BG":   "#100e1e",
    "LIST_SEL":  "#27225a",
    "ROW_ALT":   "#141228",
    "BADGE_BG":  "#7c3aed",
    "SIDEBAR":   "#090818",
    "NAV_SEL":   "#27225a",
    "NAV_TEXT":  "#8a85b8",
    "WARN":      "#fbbf24",
}

FONT      = ("Segoe UI", 10)
FONT_SM   = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 9)
FONT_LG   = ("Segoe UI", 14, "bold")
FONT_XL   = ("Segoe UI", 16, "bold")
FONT_XS   = ("Segoe UI", 8)
FONT_NAV  = ("Segoe UI", 10)


def fmt_size(b: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} TB"


def fmt_time(s: float) -> str:
    s = int(s)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def sanitize_dir(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = name.rstrip(" .")
    return name or "_unnamed"


def parse_range(ep_str: str, total: int) -> tuple:
    ep_str = ep_str.strip()
    if ep_str.lower() == "all":
        return 1, total
    if re.fullmatch(r"\d+", ep_str):
        n = int(ep_str)
        return n, n
    m = re.fullmatch(r"(\d+)-(\d+)", ep_str)
    if m:
        return int(m.group(1)), int(m.group(2))
    raise ValueError(f"Invalid episode format: '{ep_str}'  (use: all / 3 / 1-12)")


def blend_hex(fg: str, bg: str, alpha: float) -> str:
    """Blend fg onto bg at the given alpha (0–1). Returns a 6-char #rrggbb."""
    def _rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
    try:
        fr, fg_, fb = _rgb(fg)
        br, bg_, bb = _rgb(bg)
        r = int(fr * alpha + br * (1 - alpha))
        g = int(fg_ * alpha + bg_ * (1 - alpha))
        b = int(fb * alpha + bb * (1 - alpha))
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return fg


def dim_hex(color: str, factor: float) -> str:
    """Darken/lighten a hex color by multiplying its channels by factor."""
    color = color.lstrip("#")
    try:
        r, g, b = (int(color[i:i+2], 16) for i in (0, 2, 4))
        return f"#{int(r*factor):02x}{int(g*factor):02x}{int(b*factor):02x}"
    except Exception:
        return "#" + color


def shorten_path(p: str, max_len: int = 42) -> str:
    if len(p) <= max_len:
        return p
    parts = p.replace("\\", "/").split("/")
    if len(parts) >= 3:
        return f"{parts[0]}/…/{parts[-1]}"
    return "…" + p[-(max_len - 1):]
