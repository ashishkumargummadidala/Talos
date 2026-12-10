"""Pure logic for Talos: no mic, GUI or network here, so all of it is unit tested (test_core.py)."""
import json
import os
import re
from collections import deque

import numpy as np

import drive

HOME = os.environ.get("TALOS_HOME") or os.path.join(os.path.expanduser("~"), ".talos")  # the pendrive launcher sets TALOS_HOME
SR = 16000
STT_LANGS = ("en", "hi", "te")
# Whisper often mislabels short clips as a neighbouring language; redo them in the closest one we support
STT_LANG_FIX = {"ur": "hi", "ne": "hi", "mr": "hi", "pa": "hi", "kn": "te", "ml": "te", "ta": "te"}
WIN, HOP = 400, 160  # 25 ms window, 10 ms hop at 16 kHz

CONFIG_DEFAULTS = {
    "name": "talos",
    "persona": "butler",
    "whisper_model": "small",  # shortcut: weak at Telugu; use "medium" if you can wait longer per command
    "ollama_model": "qwen2.5:3b",  # ~2x faster than 7b on CPU; use "qwen2.5:7b" for better Telugu/Hindi
    "stt_language": "auto",  # "en", "hi" or "te" pins the language: faster and more accurate if you mostly use one
    "ollama_host": "http://localhost:11434",
    "dictation_key": "f9",  # hold to dictate (Wispr-Flow style)
    "command_key": "f8",  # hold and speak a command (no name needed): works even when the wake name isn't recognised
    "dictation_cleanup": False,  # True = Ollama tidies dictated text (adds seconds on CPU)
    "confirm_risky": True,  # ask "Close chrome? Say yes" before closing an app or window
    "esc_cancel": True,  # Esc cancels listening/thinking/speaking; swallowed only while Talos is active, otherwise your apps get it
    "greet": True,  # say hello when Talos starts and when the laptop wakes from sleep
    "user_name": "",  # what to call you in greetings (empty = your Windows account name)
    "wake_ack": True,  # say "Yes?" when you say just the name
    "wake_false": [],  # distances of recent false triggers (name heard, no command followed): the threshold learns to stay below them
    "wake_threshold_scale": 1.0,  # raise if it misses your name, lower if it triggers by mistake
    "follow_up_seconds": 5,
    "setup_done": False,  # first-run permissions dialog has been answered
    # Everything that touches your mic, camera, PC or the internet starts OFF until you allow it.
    "permissions": {"mic": False, "camera": False, "control": False, "open": False, "online_voice": False, "mail": False,
                    "screen": False, "notes": False, "screenshots": False, "files": False},  # screen = look at screenshots (local vision model) and watch the mouse while Talos is awake
    "hand": {"enabled": False, "pinch_on": 0.25, "pinch_off": 0.40, "region": [0.20, 0.30, 0.80, 0.85],
             "smooth": 1.0, "scroll_speed": 1.0, "zoom": True},
    # your own gestures: open-hand swipes and thumb+ring / thumb+pinky pinches, each mapped to an action (or "none")
    "gestures": [],  # poses you taught Talos: [{"name", "action", "tpl", "tol"}] (panel > Gestures)
    "custom": {"swipe_left": "none", "swipe_right": "none", "swipe_up": "none", "swipe_down": "none",
               "ring_pinch": "none", "pinky_pinch": "none"},  # all opt-in: choose them in panel > Hand & eyes
    "eyes": {"enabled": False, "closed_ratio": 0.70, "long_blink": 0.30, "double_blink": 0.60,
             "long": "none", "double": "none",  # blink actions are opt-in: normal blinks must never do anything
             "gaze": False, "gaze_cal": None},  # gaze: the cursor follows where your eyes look (after the 9-dot calibration)
    "automations": {},  # id -> {"enabled": bool, "last_run": "YYYY-MM-DD HH:MM"}
    "chat": {"hotkey": True, "taps": 3, "speak": False},  # tap Ctrl 3x -> type to Talos instead of talking; replies silent unless speak
    "mail": {"host": "imap.gmail.com", "user": "", "max": 60, "days": 1},
    "screen_mode": "fast",  # "fast" = read the text on screen (OCR) + the normal model; "detailed" = always use the picture model (slower)
    "vision_model": "qwen2.5vl:3b",  # reads screenshots locally via Ollama; slow on CPU-only PCs (tens of seconds)
    "hud": {"scrim": 0.4, "enabled": True},  # how much the full-screen HUD dims your desktop, 0 (not at all) to 0.8
}
# Saved per PC (data/machines/<id>.json), never in config.json: a new PC always starts with everything off and asks again.
MACHINE_KEYS = ("permissions", "setup_done")


# ---------------------------------------------------------------- config
def _merge(base, new):
    """Deep merge so a config saved by an older version still gets new nested defaults."""
    for k, v in new.items():
        base[k] = _merge(dict(base[k]), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def _machine_path():
    return os.path.join(HOME, "machines", drive.machine_id() + ".json")


def _read(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError as e:
        raise ValueError(f"{p} is not valid JSON: {e}")


def load_config():
    cfg = json.loads(json.dumps(CONFIG_DEFAULTS))
    shared = _read(os.path.join(HOME, "config.json"))
    for k in MACHINE_KEYS:
        shared.pop(k, None)  # an old single-PC config must not grant anything on a different PC
    _merge(cfg, shared)
    _merge(cfg, _read(_machine_path()))
    return cfg


def write_json(path, obj):
    """Write to a temp file, then swap it in: pulling the pendrive mid-save can no longer leave a half-written (unreadable) config."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def save_config(cfg):
    os.makedirs(HOME, exist_ok=True)
    write_json(os.path.join(HOME, "config.json"), {k: v for k, v in cfg.items() if k not in MACHINE_KEYS})
    mine = {k: cfg[k] for k in MACHINE_KEYS if k in cfg}
    if mine:
        os.makedirs(os.path.dirname(_machine_path()), exist_ok=True)
        write_json(_machine_path(), mine)


# ---------------------------------------------------------------- personas
NAME_RE = re.compile(r"^[a-z0-9_-]{1,32}$")  # also blocks path traversal in persona file names
VOICE_RE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural$")
RATE_RE = re.compile(r"^[+-]\d{1,3}%$")
PITCH_RE = re.compile(r"^[+-]\d{1,3}Hz$")
LANGS = ("en", "hi", "te")

# Edge-TTS only has two voices per Indian language, so personas differ by rate/pitch there.
# Voice names are from memory: verify with `python app.py voices`.
DEFAULT_PERSONAS = {
    "butler": {
        "name": "butler",
        "style": "Calm, formal, dry-witted British butler. Says 'sir' or 'ma'am' sparingly. Precise and brief.",
        "voices": {"en": "en-GB-RyanNeural", "hi": "hi-IN-MadhurNeural", "te": "te-IN-MohanNeural"},
        "rate": "-5%",
        "pitch": "-2Hz",
    },
    "sunny": {
        "name": "sunny",
        "style": "Warm, quick and friendly. Encouraging, light humour, casual wording.",
        "voices": {"en": "en-IN-NeerjaNeural", "hi": "hi-IN-SwaraNeural", "te": "te-IN-ShrutiNeural"},
        "rate": "+5%",
        "pitch": "+0Hz",
    },
    "buddy": {
        "name": "buddy",
        "style": "Casual, jokey friend who talks like a college mate. Short, playful sentences.",
        "voices": {"en": "en-IN-PrabhatNeural", "hi": "hi-IN-MadhurNeural", "te": "te-IN-MohanNeural"},
        "rate": "+12%",
        "pitch": "+4Hz",
    },
}


def validate_persona(p):
    if not isinstance(p, dict):
        raise ValueError("persona must be an object")
    name = str(p.get("name", ""))
    if not NAME_RE.match(name):
        raise ValueError("persona name must be 1-32 chars of a-z, 0-9, _ or -")
    style = str(p.get("style", "")).strip()
    if not 5 <= len(style) <= 1000:
        raise ValueError("style must be 5-1000 characters")
    voices = p.get("voices")
    if not isinstance(voices, dict) or "en" not in voices:
        raise ValueError("voices must be an object that includes 'en'")
    for k, v in voices.items():
        if k not in LANGS or not VOICE_RE.match(str(v)):
            raise ValueError(f"bad voice entry {k}: {v!r}")
    rate, pitch = str(p.get("rate", "+0%")), str(p.get("pitch", "+0Hz"))
    if not RATE_RE.match(rate):
        raise ValueError("rate must look like +10% or -5%")
    if not PITCH_RE.match(pitch):
        raise ValueError("pitch must look like +4Hz or -2Hz")
    return {"name": name, "style": style, "voices": dict(voices), "rate": rate, "pitch": pitch}


def _pdir():
    return os.path.join(HOME, "personas")


def save_persona(p):
    p = validate_persona(p)
    os.makedirs(_pdir(), exist_ok=True)
    with open(os.path.join(_pdir(), p["name"] + ".json"), "w", encoding="utf-8") as f:
        json.dump(p, f, indent=2, ensure_ascii=False)
    return p


def ensure_defaults():
    for p in DEFAULT_PERSONAS.values():
        if not os.path.exists(os.path.join(_pdir(), p["name"] + ".json")):
            save_persona(p)


def load_persona(name):
    if not NAME_RE.match(str(name)):
        raise ValueError(f"bad persona name {name!r}")
    path = os.path.join(_pdir(), name + ".json")
    try:
        with open(path, encoding="utf-8") as f:
            return validate_persona(json.load(f))
    except FileNotFoundError:
        raise ValueError(f"no persona called {name!r}; see: python app.py persona list")


def list_personas():
    try:
        return sorted(f[:-5] for f in os.listdir(_pdir()) if f.endswith(".json") and NAME_RE.match(f[:-5]))
    except FileNotFoundError:
        return []


# ---------------------------------------------------------------- language -> voice
def detect_lang(text):
    te = sum("ఀ" <= c <= "౿" for c in text)
    hi = sum("ऀ" <= c <= "ॿ" for c in text)
    if max(te, hi) == 0:
        return "en"
    return "te" if te > hi else "hi"


def pick_voice(persona, text):
    lang = detect_lang(text)
    v = persona["voices"]
    return v.get(lang, v["en"]), lang


# ---------------------------------------------------------------- actions (LLM output is untrusted)
SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com",
}
APPS = {"calculator": "calc.exe", "notepad": "notepad.exe", "paint": "mspaint.exe", "explorer": "explorer.exe"}
# Voice keyboard shortcuts (Voice-OS style). Closing a window is allowed (apps still ask to save); no Delete, no shutdown.
KEYS = {"copy": ("ctrl", "c"), "paste": ("ctrl", "v"), "cut": ("ctrl", "x"), "undo": ("ctrl", "z"), "redo": ("ctrl", "y"),
        "select all": ("ctrl", "a"), "save": ("ctrl", "s"), "new tab": ("ctrl", "t"), "close tab": ("ctrl", "w"),
        "back": ("alt", "left"), "forward": ("alt", "right"), "enter": ("enter",), "escape": ("esc",), "refresh": ("f5",),
        "switch window": ("alt", "tab"), "close window": ("alt", "f4"), "next tab": ("ctrl", "tab"),
        "previous tab": ("ctrl", "shift", "tab"), "reopen tab": ("ctrl", "shift", "t"), "find": ("ctrl", "f"), "full screen": ("f11",), "show desktop": ("win", "d"), "minimize": ("win", "down"), "maximize": ("win", "up"),
        "play pause": ("playpause",), "next track": ("nexttrack",), "previous track": ("prevtrack",)}
YES = {"yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "do it", "haan", "han", "ha", "ji", "हाँ", "हां", "जी", "అవును", "సరే"}
NO = {"no", "nope", "cancel", "stop", "dont", "don't", "nahi", "नहीं", "వద్దు"}
UNDO_PHRASES = {"undo last command", "undo last action", "undo that command", "undo the last command", "reverse that", "take that back", "undo my last command"}
_INVERSE = {("volume", "up"): ("volume", "down"), ("volume", "down"): ("volume", "up"), ("scroll", "up"): ("scroll", "down"),
            ("scroll", "down"): ("scroll", "up"), ("brightness", "up"): ("brightness", "down"), ("brightness", "down"): ("brightness", "up"),
            ("key", "close tab"): ("key", "reopen tab"), ("key", "new tab"): ("key", "close tab")}


def inverse(a):
    """The action that undoes `a`, or None (typing, searching, opening and closing apps can't be undone)."""
    i = _INVERSE.get((a["type"], a["arg"]))
    return {"type": i[0], "arg": i[1]} if i else None


def is_risky(a):
    """Actions that throw something away: closing an app or a window. Websites are just tabs and are checked by the action itself."""
    return (a["type"] == "close" and a["arg"] not in SITES) or (a["type"] == "key" and a["arg"] == "close window")


HUD_CMDS = ("hide", "repeat", "log", "clear")
TIMER_RE = re.compile(r"^(\d{1,5})(\|[\w .,'-]{0,60})?$")  # "seconds" or "seconds|what to say when it ends"
APP_RE = re.compile(r"^[\w][\w .+&'-]{0,59}$")  # a plain app name: no paths, no slashes, no shell characters


def validate_action(a, personas=()):
    """Return a clean {'type','arg'} or None. Anything off the whitelist is dropped."""
    if not isinstance(a, dict):
        return None
    t = a.get("type")
    arg = "" if a.get("arg") is None else str(a["arg"]).strip()
    ok = (
        (t == "open" and arg.lower() in {**SITES, **APPS})
        or (t in ("app", "close") and APP_RE.match(arg))  # any installed app, found by name in the Start Menu (actions.py)
        or (t == "search" and 0 < len(arg) <= 200)
        or (t == "type" and 0 < len(arg) <= 500)
        or (t == "scroll" and arg in ("up", "down"))
        or (t == "volume" and arg in ("up", "down", "mute"))
        or t == "screenshot"
        or (t in ("screen", "point") and len(arg) <= 200)  # arg = the user's question about the screen / what they point at
        or (t == "key" and arg.lower() in KEYS)
        or (t == "hud" and arg.lower() in HUD_CMDS)
        or (t == "scroller" and arg in ("pinch", "blink", "off"))
        or (t == "persona" and arg in personas)
        or (t == "timer" and (m := TIMER_RE.match(arg)) and 5 <= int(m.group(1)) <= 86400)
        or (t == "note" and 0 < len(arg) <= 200)
        or (t == "notes" and arg == "read")
        or (t == "brightness" and (arg in ("up", "down") or (arg.isdigit() and int(arg) <= 100)))
        or (t == "find" and APP_RE.match(arg))
    )
    return {"type": t, "arg": arg.lower() if t in ("open", "key", "hud", "app", "close", "find") else arg} if ok else None


def parse_reply(raw, personas=()):
    """LLM text -> (say, action). Tolerates prose around the JSON; falls back to plain speech."""
    s = raw.strip()
    obj = None
    for cand in (s, s[s.find("{"): s.rfind("}") + 1] if "{" in s else ""):
        try:
            obj = json.loads(cand)
            break
        except ValueError:
            pass
    if not isinstance(obj, dict):
        return s, None
    return str(obj.get("say", "")).strip(), validate_action(obj.get("action"), personas)


def system_prompt(persona, name, now):
    return (
        f"You are {name}, a voice assistant living on the user's Windows PC. Personality: {persona['style']}\n"
        "Rules:\n"
        "- Reply in the language the user spoke: English, Hindi, Telugu or Hinglish. For Hindi or Hinglish "
        "input, write the reply in Hindi using Devanagari script. For Telugu, use Telugu script. "
        "(The voice engine can only read native script.)\n"
        "- Replies are spoken aloud: at most 2 short sentences unless asked for more. No markdown, no emoji, no lists.\n"
        "- To control the PC set \"action\"; otherwise null. Only one action per reply. Allowed actions "
        "(type / arg): open / one of "
        f"{', '.join(list(SITES) + list(APPS))}; search / query text; app / name of any installed app; timer / seconds, or seconds|reminder text; note / text to save; notes / read; brightness / up|down|0-100; find / part of a file name; close / name of an app or site to close (asks it to close politely); scroll / up|down; volume / up|down|mute; "
        "screenshot / none; type / text to type into the focused window; scroller / pinch|blink|off "
        "(camera scrolling); persona / name of a saved persona; screen / the user's question about what is on the screen; "
        "point / the user's question about what their mouse points at; "
        f"key / one of {', '.join(KEYS)}; hud / hide|repeat|log|clear.\n"
        "- Never say you did something unless you set the action for it. If you can't do it, say so.\n"
        f"- Current time: {now}.\n"
        'Return ONLY JSON: {"say": "...", "action": null or {"type": "...", "arg": "..."}}'
    )


# ---------------------------------------------------------------- audio: segmentation
def _frame_rms(x, n=320):  # 20 ms frames
    k = len(x) // n
    return np.sqrt((x[: k * n].reshape(k, n) ** 2).mean(1)) if k else np.zeros(0)


def speech_bounds(x):
    """(first, last) sample of audible speech, relative to the loudest frame; None if silent."""
    r = _frame_rms(np.asarray(x, np.float32))
    if not len(r) or r.max() < 1e-4:
        return None
    idx = np.nonzero(r > 0.15 * r.max())[0]
    return int(idx[0]) * 320, (int(idx[-1]) + 1) * 320


def voiced_seconds(x, ref):
    """Seconds of x louder than 15% of ref (ref = peak frame RMS of the whole utterance)."""
    return float((_frame_rms(np.asarray(x, np.float32)) > 0.15 * ref).sum()) * 0.02


class Segmenter:
    """Energy VAD: feed 32 ms blocks, get back a full utterance once the speaker pauses."""

    def __init__(self, block=512, hang=0.7, preroll=0.3, max_len=15.0, min_len=0.25, k=3.0, floor=0.008):
        self.block, self.k, self.floor = block, k, floor
        self.hang_n = int(hang * SR / block)
        self.max_n = int(max_len * SR / block)
        self.min_n = int(min_len * SR / block)
        self.pre = deque(maxlen=max(1, int(preroll * SR / block)))
        self.noise, self.warm = 0.003, 30  # first ~1 s only measures the room's noise floor
        self.reset()

    def reset(self):  # keeps the learned noise floor
        self.run, self.active, self.buf, self.silence = 0, False, [], 0
        self.pre.clear()

    def feed(self, blk):
        rms = float(np.sqrt(np.mean(np.square(blk))))
        if self.warm > 0:
            self.warm -= 1
            self.noise = 0.9 * self.noise + 0.1 * rms
            return None
        if rms < self.noise:  # follow the floor down quickly (e.g. if speech inflated it)
            self.noise = 0.9 * self.noise + 0.1 * rms
        speech = rms > max(self.noise * self.k, self.floor)
        if not self.active:
            self.pre.append(blk)
            if speech:
                self.run += 1
            else:
                self.run = 0
                self.noise = 0.95 * self.noise + 0.05 * rms
            if self.run >= 2:
                self.active, self.buf, self.silence = True, list(self.pre), 0
            return None
        self.buf.append(blk)
        self.silence = 0 if speech else self.silence + 1
        if self.silence >= self.hang_n or len(self.buf) >= self.max_n:
            out, n = np.concatenate(self.buf), len(self.buf)
            self.reset()
            return out if n >= self.min_n else None
        return None


# ---------------------------------------------------------------- audio: custom wake name
def _mel(f):
    return 2595 * np.log10(1 + f / 700)


def _imel(m):
    return 700 * (10 ** (m / 2595) - 1)


def mfcc(x, n_mfcc=13, n_mels=26, n_fft=512):
    """12 MFCCs (c1..c12) per 10 ms frame."""
    x = np.asarray(x, np.float32)
    if len(x) < WIN:
        x = np.pad(x, (0, WIN - len(x)))
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])
    n = 1 + (len(x) - WIN) // HOP
    fr = x[np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]] * np.hamming(WIN)
    p = np.abs(np.fft.rfft(fr, n_fft)) ** 2 / n_fft
    bins = np.floor((n_fft + 1) * _imel(np.linspace(_mel(0), _mel(SR / 2), n_mels + 2)) / SR).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for m in range(1, n_mels + 1):
        l, c, r = bins[m - 1: m + 2]
        if c > l:
            fb[m - 1, l:c] = (np.arange(l, c) - l) / (c - l)
        if r > c:
            fb[m - 1, c:r] = (r - np.arange(c, r)) / (r - c)
    e = np.log(p @ fb.T + 1e-10)
    dct = np.cos(np.pi * np.arange(n_mfcc)[:, None] * (2 * np.arange(n_mels)[None, :] + 1) / (2 * n_mels))
    return (e @ dct.T)[:, 1:]


def _prep(x):
    f = mfcc(x)
    return f - f.mean(0)


def dtw_open_end(t, q):
    """Align template t to the START of query q, free end. Returns (distance per step, end frame in q)."""
    n, m = len(t), len(q)
    c = np.linalg.norm(t[:, None, :] - q[None, :, :], axis=2).tolist()
    inf = float("inf")
    D = [[inf] * (m + 1) for _ in range(n + 1)]
    D[0][0] = 0.0
    for i in range(1, n + 1):
        Di, Dp, ci = D[i], D[i - 1], c[i - 1]
        for j in range(1, m + 1):
            Di[j] = ci[j - 1] + min(Dp[j], Di[j - 1], Dp[j - 1])
    best, end = inf, m
    for j in range(max(1, int(0.6 * n)), min(m, int(1.5 * n)) + 1):  # the name must last about as long as the recording: kills most look-alikes
        d = D[n][j] / (n + j)
        if d < best:
            best, end = d, j
    return best, end


def _query(x, nmax):
    """Features of the first ~1.6x name-length of speech in x. Returns (features, start sample) or None."""
    b = speech_bounds(x)
    if b is None:
        return None
    f = mfcc(x[b[0]: b[0] + int(1.6 * nmax) * HOP + WIN])
    return f - f.mean(0), b[0]


def greeting(name, now, lang="en", mails=0):
    """The spoken hello: part of day, name, time, and the mail count when there is something to look at."""
    h = now.hour
    tm = now.strftime("%I:%M %p").lstrip("0")
    if lang == "hi":
        return f"{'सुप्रभात' if 5 <= h < 12 else 'नमस्ते'} {name}। अभी {tm} बजे हैं।" + (f" {mails} ईमेल देखने लायक हैं।" if mails else "")
    if lang == "te":
        return f"{'శుభోదయం' if 5 <= h < 12 else 'నమస్కారం'} {name}. ఇప్పుడు సమయం {tm}." + (f" {mails} మెయిల్స్ చూడాలి." if mails else "")
    hello = "Good morning" if 5 <= h < 12 else "Good afternoon" if 12 <= h < 17 else "Good evening" if 17 <= h < 22 else "Hello"
    return f"{hello}, {name}. It's {tm}." + (f" You have {mails} mail{'s' if mails > 1 else ''} that need attention." if mails else "")


class Wake:
    """Speaker-dependent custom wake name: DTW over MFCC templates recorded by saying the name 5 times."""

    def __init__(self, name, templates, threshold):
        self.name, self.templates, self.threshold = name, templates, float(threshold)

    @staticmethod
    def enroll(name, samples):
        if len(samples) < 3:
            raise ValueError("need at least 3 samples")
        tpl = []
        for i, x in enumerate(samples, 1):
            b = speech_bounds(x)
            if b is None or b[1] - b[0] < 0.2 * SR or _frame_rms(np.asarray(x, np.float32)).max() < 0.01:
                raise ValueError(f"sample {i} was too short, too quiet or silent")
            tpl.append(_prep(np.asarray(x, np.float32)[b[0]: b[1]]))
        n, nmax = len(tpl), max(len(t) for t in tpl)
        qs = [_query(np.asarray(x, np.float32), nmax)[0] for x in samples]  # same view as live matching
        d = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                if i != j:
                    d[i, j] = dtw_open_end(tpl[i], qs[j])[0]
        per = d.sum(1) / (n - 1)
        bad = [i + 1 for i in range(n) if per[i] > 1.7 * np.median(per)]
        if bad:
            raise ValueError(f"sample(s) {bad} sounded too different from the others")
        return Wake(name, tpl, 1.3 * d.max())

    def match(self, x):
        """-> (hit, sample index where the name ends, distance). Anything after `end` is the command."""
        x = np.asarray(x, np.float32)
        q = _query(x, max(len(t) for t in self.templates))
        if q is None:
            return False, 0, float("inf")
        f, s = q
        best, end = float("inf"), 0
        for t in self.templates:
            d, j = dtw_open_end(t, f)
            if d < best:
                best, end = d, j
        return best <= self.threshold, s + end * HOP + WIN, best

    def save(self):
        os.makedirs(HOME, exist_ok=True)
        np.savez(
            os.path.join(HOME, "wake.npz"),
            name=np.array(self.name), threshold=np.array(self.threshold),
            **{f"t{i}": t for i, t in enumerate(self.templates)},
        )

    @staticmethod
    def load():
        try:
            z = np.load(os.path.join(HOME, "wake.npz"), allow_pickle=False)
        except FileNotFoundError:
            return None
        tpl = [z[k] for k in sorted((k for k in z.files if k.startswith("t") and k[1:].isdigit()), key=lambda k: int(k[1:]))]
        return Wake(str(z["name"]), tpl, float(z["threshold"]))


class TapCounter:
    """Detects N quick taps of Ctrl (for opening the chat box). A tap = press and release within MAX_HOLD with no other
    key in between, so Ctrl+C, Ctrl+V etc. never count. Feed it key events from any keyboard hook."""
    MAX_HOLD, GAP = 0.35, 0.6

    def __init__(self, taps=3):
        self.n, self.taps, self.down_at, self.clean = taps, [], None, True

    def press(self, is_ctrl, t):
        if not is_ctrl:
            self.clean = False  # a chord, or normal typing: not a tap
            self.taps = []
        elif self.down_at is None:  # ignore auto-repeat presses while held
            self.down_at, self.clean = t, True

    def release(self, is_ctrl, t):
        """True when the Nth tap in a row has just completed."""
        if not is_ctrl or self.down_at is None:
            return False
        held, ok, self.down_at = t - self.down_at, self.clean, None
        if not ok or held > self.MAX_HOLD:
            self.taps = []
            return False
        self.taps = [x for x in self.taps if t - x <= self.GAP * self.n] + [t]
        if len(self.taps) >= 2 and self.taps[-1] - self.taps[-2] > self.GAP:
            self.taps = [t]
        if len(self.taps) >= self.n:
            self.taps = []
            return True
        return False
