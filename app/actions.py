"""Runs whitelisted actions (core.validate_action). No shell, no arbitrary commands."""
import datetime
import os
import re
import subprocess
import time
import webbrowser
from urllib.parse import quote_plus

import core

UNIT = 120  # Windows wheel units per notch (pyautogui)


def paste(text):
    """Type text into the focused window via the clipboard, so Telugu/Hindi work. Never presses Enter."""
    import pyautogui
    import pyperclip
    try:
        old = pyperclip.paste()
    except Exception:
        old = None
    pyperclip.copy(text)
    time.sleep(0.05)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.15)
    if old is not None:
        pyperclip.copy(old)


def start_menu_apps():
    """{lower-case name: .lnk path} for every Start Menu shortcut of this PC and user (Windows)."""
    out = {}
    for base in (os.environ.get("ProgramData", ""), os.environ.get("APPDATA", "")):
        root = os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs")
        for d, _, files in os.walk(root) if base else ():
            for f in files:
                if f.lower().endswith(".lnk") and "uninstall" not in f.lower():
                    out.setdefault(f[:-4].lower(), os.path.join(d, f))
    return out


def find_app(name, apps):
    """Best Start Menu match for a spoken name: exact, then whole-word/substring, then close spelling. None if nothing fits."""
    import difflib
    n = name.lower().strip()
    if n in apps:
        return apps[n]
    hits = sorted((k for k in apps if n in k.split() or n in k), key=len)
    if hits:
        return apps[hits[0]]
    near = difflib.get_close_matches(n, list(apps), n=1, cutoff=0.75)
    return apps[near[0]] if near else None


PROTECTED = {"talos", "python", "pythonw", "ollama", "explorer", "system", "svchost", "csrss", "winlogon", "services", "lsass", "dwm", "taskmgr", "taskmanager",
             "cmd", "powershell", "pwsh", "wininit", "smss", "registry", "regedit", "mmc", "sihost", "ctfmon", "fontdrvhost", "audiodg", "searchhost", "conhost",
             "windowsterminal", "msedgewebview2"}
SAFE_NAME = re.compile(r"^[\w .+&'-]{3,40}$")  # a spoken app name only: no wildcards (taskkill's * would match any window), quotes or path characters


def close_app(name, run=subprocess.run):
    """Ask a running app to close, politely (taskkill without /F: unsaved work still gets its 'save?' prompt). True if one was found."""
    for args in (["/IM", name.replace(" ", "") + ".exe"], ["/FI", f"WINDOWTITLE eq *{name}*"]):
        try:
            if run(["taskkill", *args], capture_output=True, timeout=10, creationflags=0x08000000).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            return False
    return False


def set_brightness(arg, run=subprocess.run):
    """Laptop screen brightness through Windows (WMI). External monitors don't support this. -> None, or a sentence to speak."""
    ps = lambda s: run(["powershell", "-NoProfile", "-Command", s], capture_output=True, text=True, timeout=15, creationflags=0x08000000)
    try:
        cur = int((ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness").stdout or "").strip().split()[0])
        new = max(0, min(100, cur + 10 if arg == "up" else cur - 10 if arg == "down" else int(arg)))
        ps(f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods).WmiSetBrightness(1,{new})")  # new is an int: nothing to inject
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "I can't change the brightness on this screen. External monitors need their own buttons."
    return None


def note_file():
    return os.path.join(core.HOME, "notes.txt")


def add_note(text):
    os.makedirs(core.HOME, exist_ok=True)
    with open(note_file(), "a", encoding="utf-8") as f:
        f.write(datetime.datetime.now().strftime("%Y-%m-%d %H:%M") + "  " + text.replace("\n", " ") + "\n")


def read_notes(n=5):
    try:
        lines = open(note_file(), encoding="utf-8").read().splitlines()[-n:]
    except OSError:
        return "You have no notes yet."
    return "Your last notes: " + " ... ".join(l[17:].strip() for l in lines) if lines else "You have no notes yet."


def find_file(name, roots=None, seconds=4.0, clock=time.monotonic):
    """Newest file in Desktop / Documents / Downloads whose name contains every word of `name`. -> path or None. Stops after `seconds`."""
    home = os.path.expanduser("~")
    roots = roots or [os.path.join(home, d) for d in ("Desktop", "Documents", "Downloads")]
    words, best, end = name.lower().split(), None, clock() + seconds
    for root in roots:
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x.lower() != "appdata"]
            if d[len(root):].count(os.sep) >= 4 or clock() > end:
                dirs[:] = []
            for f in files:
                if all(w in f.lower() for w in words):
                    p = os.path.join(d, f)
                    try:
                        if best is None or os.path.getmtime(p) > os.path.getmtime(best):
                            best = p
                    except OSError:
                        pass
    return best


PERM = {"brightness": "control", "find": "files", "note": "notes", "notes": "notes", "screenshot": "screenshots", "close": "control", "app": "open", "open": "open", "search": "open", "scroll": "control", "volume": "control",
        "type": "control", "key": "control", "scroller": "camera", "screen": "screen", "point": "screen"}


PERM_LABEL = {"open": "Open websites and apps", "control": "Control the mouse and keyboard", "camera": "Camera", "screen": "Look at my screen",
              "notes": "Save and read my notes", "screenshots": "Save screenshots to Pictures", "files": "Find files by name (Desktop, Documents, Downloads)"}


class Actions:
    """get_cfg: returns the live config (for permission checks; None = everything allowed, used by tests).
    on_scroller(arg): switches camera tracking ('pinch' | 'blink' | 'off'); on_app(type, arg): screen reading, pointing and
    HUD commands. Both are provided by the app."""

    def __init__(self, get_cfg=None, on_scroller=None, on_app=None):
        self.get_cfg, self.on_scroller, self.on_app = get_cfg, on_scroller, on_app

    def stop(self):
        pass

    def run(self, a):
        """Execute one validated action. Returns None on success or a sentence to speak on failure."""
        t, arg = a["type"], a["arg"]
        need = PERM.get(t)
        if need and self.get_cfg and not self.get_cfg()["permissions"][need]:
            return (f"That's switched off on this PC. Open the Talos panel from the tray icon, go to Permissions, and tick "
                    f"'{PERM_LABEL.get(need, need)}' (or press Allow everything).")
        if t in ("screen", "point", "hud", "timer"):
            return self.on_app(t, arg) if self.on_app else "That isn't available."
        if t == "note":
            add_note(arg)
            return None
        if t == "notes":
            return read_notes()
        if t == "brightness":
            return set_brightness(arg)
        if t == "find":
            p = find_file(arg)
            if not p:
                return f"I couldn't find a file called {arg} in Desktop, Documents or Downloads."
            try:
                subprocess.Popen(["explorer", "/select,", p])  # opens the folder with the file highlighted; Windows only
            except OSError:
                return f"I found {os.path.basename(p)} but couldn't open its folder."
            return f"Found {os.path.basename(p)} in {os.path.basename(os.path.dirname(p))}."
        import pyautogui
        if t == "open":
            if arg in core.SITES:
                webbrowser.open(core.SITES[arg])
            else:
                try:
                    os.startfile(core.APPS[arg])  # Windows only
                except (AttributeError, OSError):
                    return f"I couldn't open {arg}."
        elif t == "app":
            lnk = find_app(arg, start_menu_apps())
            if not lnk:
                return f"I couldn't find an app called {arg} in your Start Menu."
            try:
                os.startfile(lnk)  # Windows only
            except (AttributeError, OSError):
                return f"I couldn't open {arg}."
        elif t == "close":
            if arg in PROTECTED or arg.replace(" ", "") in PROTECTED or set(arg.split()) & PROTECTED or not SAFE_NAME.match(arg):
                return f"I won't close {arg}."
            if arg in core.SITES:  # a website is a tab, not a program: close it only if it is the tab in front of you
                from screen import window_title
                if arg not in window_title().lower():
                    return f"Switch to the {arg} tab first, then say close tab."
                pyautogui.hotkey("ctrl", "w")
            elif not close_app(arg):
                return f"I couldn't find a running app called {arg}."
        elif t == "search":
            webbrowser.open("https://www.google.com/search?q=" + quote_plus(arg))
        elif t == "scroll":
            pyautogui.scroll((5 if arg == "up" else -5) * UNIT)
        elif t == "volume":
            key = {"up": "volumeup", "down": "volumedown", "mute": "volumemute"}[arg]
            for _ in range(1 if arg == "mute" else 5):
                pyautogui.press(key)
        elif t == "screenshot":
            d = os.path.join(os.path.expanduser("~"), "Pictures")
            os.makedirs(d, exist_ok=True)
            pyautogui.screenshot(os.path.join(d, datetime.datetime.now().strftime("talos_%Y%m%d_%H%M%S.png")))
        elif t == "type":
            paste(arg)
        elif t == "key":
            pyautogui.hotkey(*core.KEYS[arg])
        elif t == "scroller":
            if not self.on_scroller:
                return "Camera tracking isn't available."
            return self.on_scroller(arg)
        return None
