"""
notifications.py — Desktop notifications for AnimePahe Downloader.
No mandatory external dependency — falls back gracefully on every platform.
"""
import os
import sys
import threading

_lock = threading.Lock()

# Icon path — works both frozen (PyInstaller) and from source
if getattr(sys, "frozen", False):
    _HERE = os.path.dirname(sys.executable)
else:
    _HERE = os.path.dirname(os.path.abspath(__file__))
_ICON = os.path.join(_HERE, "appico.ico")


# Emoji prefixes per notification type
_PREFIX = {
    "Download Started":   "⬇ ",
    "Download Complete":  "✅ ",
    "Download Stopped":   "⏹ ",
    "Download Cancelled": "✕ ",
    "Download Error":     "⚠ ",
}


def notify(title: str, message: str, timeout: int = 5):
    """Show a desktop notification (non-blocking, best-effort)."""
    threading.Thread(target=_show, args=(title, message, timeout),
                     daemon=True).start()


def _show(title: str, message: str, timeout: int):
    with _lock:
        try:
            if sys.platform == "win32":
                _notify_win(title, message, timeout)
            elif sys.platform == "darwin":
                _notify_mac(title, message)
            else:
                _notify_linux(title, message)
        except Exception:
            pass


def _notify_win(title: str, message: str, timeout: int):
    prefix  = _PREFIX.get(title, "")
    display = f"{prefix}{message}"

    # 1. winotify — modern Windows toast, best option
    try:
        from winotify import Notification, audio
        toast = Notification(
            app_id="AnimePahe Downloader",
            title=title,
            msg=display,
            duration="short" if timeout <= 5 else "long",
            icon=_ICON if os.path.isfile(_ICON) else "",
        )
        # Pick a sound based on type
        if "Error" in title or "Cancelled" in title:
            toast.set_audio(audio.Default, loop=False)
        elif "Complete" in title:
            toast.set_audio(audio.Default, loop=False)
        toast.show()
        return
    except Exception:
        pass

    # 2. plyer fallback
    try:
        from plyer import notification
        notification.notify(
            title=title,
            message=display,
            app_name="AnimePahe Downloader",
            app_icon=_ICON if os.path.isfile(_ICON) else None,
            timeout=timeout,
        )
        return
    except Exception:
        pass

    # 3. PowerShell BurntToast / MSG fallback (no external lib needed)
    try:
        import subprocess
        ps_script = (
            f"[Windows.UI.Notifications.ToastNotificationManager, "
            f"Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null;" 
            f"$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
            f"[Windows.UI.Notifications.ToastTemplateType]::ToastText02);" 
            f"$xml.GetElementsByTagName('text')[0].AppendChild($xml.CreateTextNode('{title.replace(chr(39), '')}')) | Out-Null;" 
            f"$xml.GetElementsByTagName('text')[1].AppendChild($xml.CreateTextNode('{display[:200].replace(chr(39), '')}')) | Out-Null;" 
            f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('AnimePahe Downloader').Show("
            f"[Windows.UI.Notifications.ToastNotification]::new($xml));"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden",
             "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    except Exception:
        pass


def _notify_mac(title: str, message: str):
    import subprocess
    prefix  = _PREFIX.get(title, "")
    display = f"{prefix}{message}"
    script = (f'display notification "{display.replace(chr(34), "")}" '
              f'with title "{title.replace(chr(34), "")}" '
              f'sound name "Glass"')
    subprocess.run(["osascript", "-e", script],
                   capture_output=True, timeout=5)


def _notify_linux(title: str, message: str):
    import subprocess
    prefix  = _PREFIX.get(title, "")
    display = f"{prefix}{message}"
    # Pick urgency level
    urgency = "critical" if "Error" in title else "normal"
    try:
        subprocess.run(
            ["notify-send",
             f"--app-name=AnimePahe Downloader",
             f"--urgency={urgency}",
             title, display],
            capture_output=True, timeout=5)
    except Exception:
        pass
