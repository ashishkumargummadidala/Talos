"""Run: python test_core.py   (needs only numpy)"""
import json
import os
import tempfile

import numpy as np

import core

core.HOME = tempfile.mkdtemp()  # never touch the real ~/.talos
rng = np.random.default_rng(1)
SR = core.SR


# ---------- synthetic "words": formant-like tone glides with an envelope
def word(freqs, dur=0.18, stretch=1.0, noise=0.01, gain=1.0):
    out = []
    for f in freqs:
        t = np.arange(int(dur * stretch * SR)) / SR
        sig = sum(np.sin(2 * np.pi * f * k * t + rng.uniform(0, 6)) / k for k in (1, 2, 3))
        out.append(sig * np.hanning(len(t)))
    x = gain * 0.2 * np.concatenate(out)
    return (x + rng.normal(0, noise, len(x))).astype(np.float32)


def silence(sec, noise=0.003):
    return rng.normal(0, noise, int(sec * SR)).astype(np.float32)


NAME = [220, 440, 330, 550]
OTHER = [700, 300, 900, 250]
CMD = [350, 800, 450, 600, 300]


def variant():
    return word(NAME, stretch=rng.uniform(0.9, 1.1), gain=rng.uniform(0.6, 1.4))


# ---------- wake name enrolment + matching
samples = [np.concatenate([silence(0.3), variant(), silence(0.7)]) for _ in range(5)]
w = core.Wake.enroll("talos", samples)

hits = 0
for _ in range(10):
    hit, end, d = w.match(np.concatenate([silence(0.3), variant(), silence(0.7)]))
    hits += hit
assert hits >= 9, f"name recognised only {hits}/10 times"

rej = sum(w.match(np.concatenate([silence(0.3), word(OTHER, stretch=rng.uniform(0.9, 1.1)), silence(0.7)]))[0] for _ in range(10))
assert rej == 0, f"different word accepted {rej}/10 times"
assert not w.match(silence(2))[0]  # silence

# name + command in one breath: the end index must land near the end of the name
nm = variant()
utt = np.concatenate([silence(0.3), nm, silence(0.15), word(CMD), silence(0.7)])
hit, end, d = w.match(utt)
true_end = int(0.3 * SR) + len(nm)
assert hit and abs(end - true_end) < 0.3 * SR, (hit, end / SR, true_end / SR)
assert core.voiced_seconds(utt[end:], core._frame_rms(utt).max()) > 0.4  # command is detected after the name
alone = np.concatenate([silence(0.3), variant(), silence(0.7)])
_, e2, _ = w.match(alone)
assert core.voiced_seconds(alone[e2:], core._frame_rms(alone).max()) < 0.2  # name alone -> no command

# bad enrolment is refused: one sample is a different word, another is silence
try:
    core.Wake.enroll("x", samples[:4] + [np.concatenate([silence(0.3), word(OTHER), silence(0.7)])])
    raise SystemExit("outlier sample accepted")
except ValueError:
    pass
try:
    core.Wake.enroll("x", samples[:4] + [silence(1)])
    raise SystemExit("silent sample accepted")
except ValueError:
    pass

# save / load round trip gives the same decisions
w.save()
w2 = core.Wake.load()
assert w2.name == "talos" and len(w2.templates) == 5 and abs(w2.threshold - w.threshold) < 1e-9
probe = np.concatenate([silence(0.3), variant(), silence(0.7)])
assert w.match(probe)[0] == w2.match(probe)[0]
os.remove(os.path.join(core.HOME, "wake.npz"))
assert core.Wake.load() is None

# ---------- segmenter: two bursts of speech -> two utterances; noise only -> none
seg, out = core.Segmenter(), []
stream = np.concatenate([silence(1), word(NAME), silence(1.2), word(CMD), silence(1.2)])
for i in range(0, len(stream) - 512, 512):
    u = seg.feed(stream[i:i + 512])
    if u is not None:
        out.append(u)
assert len(out) == 2, len(out)
assert 0.6 < len(out[0]) / SR < 2.5
seg = core.Segmenter()
assert all(seg.feed(silence(0.032)[:512]) is None for _ in range(200))

# noisy room: steady hiss (rms ~0.03) must not read as speech; loud speech over it must be one utterance
seg, out = core.Segmenter(), []
hiss = lambda s: rng.normal(0, 0.03, int(s * SR)).astype(np.float32)
loud = word(NAME, noise=0.0, gain=5.0)
stream = np.concatenate([hiss(3), loud + hiss(len(loud) / SR)[: len(loud)], hiss(1.5)])
for i in range(0, len(stream) - 512, 512):
    u = seg.feed(stream[i:i + 512])
    if u is not None:
        out.append(u)
assert len(out) == 1 and len(out[0]) / SR < 4, [len(o) / SR for o in out]

# ---------- personas
core.ensure_defaults()
assert core.list_personas() == ["buddy", "butler", "sunny"]
p = core.load_persona("butler")
assert p["voices"]["te"] == "te-IN-MohanNeural"
new = core.save_persona({"name": "pirate", "style": "Talks like a salty pirate.", "voices": {"en": "en-US-GuyNeural"}, "rate": "+0%", "pitch": "-3Hz"})
assert core.load_persona("pirate")["style"] == new["style"]
for bad in (
    {"name": "../evil", "style": "x" * 10, "voices": {"en": "en-US-GuyNeural"}},
    {"name": "ok", "style": "tiny", "voices": {"en": "en-US-GuyNeural"}},
    {"name": "ok", "style": "x" * 10, "voices": {"fr": "fr-FR-DeniseNeural"}},
    {"name": "ok", "style": "x" * 10, "voices": {"en": "rm -rf /"}},
    {"name": "ok", "style": "x" * 10, "voices": {"en": "en-US-GuyNeural"}, "rate": "fast"},
    {"name": "ok", "style": "x" * 10, "voices": {"en": "en-US-GuyNeural"}, "pitch": "high"},
    {"name": "ok", "style": "x" * 10},
    "not a dict",
):
    try:
        core.validate_persona(bad)
        raise SystemExit(f"accepted bad persona {bad!r}")
    except ValueError:
        pass
for bad in ("../../etc/passwd", "a/b", "", "UPPER"):
    try:
        core.load_persona(bad)
        raise SystemExit(f"loaded {bad!r}")
    except ValueError:
        pass

# ---------- language -> voice
assert core.detect_lang("hello there") == "en"
assert core.detect_lang("नमस्ते, आप कैसे हैं") == "hi"
assert core.detect_lang("నమస్కారం, మీరు ఎలా ఉన్నారు") == "te"
assert core.detect_lang("namaste kaise ho") == "en"  # romanised Hinglish: LLM is told to answer in Devanagari
assert core.pick_voice(p, "नमस्ते") == ("hi-IN-MadhurNeural", "hi")
assert core.pick_voice(core.load_persona("pirate"), "నమస్కారం")[0] == "en-US-GuyNeural"  # no te voice -> en fallback

# ---------- action whitelist (LLM output is untrusted)
V = lambda a: core.validate_action(a, ("butler", "sunny"))
assert V({"type": "open", "arg": "YouTube"}) == {"type": "open", "arg": "youtube"}
assert V({"type": "open", "arg": "calculator"})["arg"] == "calculator"
assert V({"type": "open", "arg": "cmd.exe"}) is None
assert V({"type": "open", "arg": "calc.exe && del *"}) is None
assert V({"type": "shell", "arg": "del /s /q C:\\"}) is None
assert V({"type": "scroll", "arg": "down"}) and V({"type": "scroll", "arg": "left"}) is None
assert V({"type": "volume", "arg": "mute"}) and V({"type": "volume", "arg": "max"}) is None
assert V({"type": "type", "arg": "x" * 501}) is None and V({"type": "type", "arg": "hello"})
assert V({"type": "search", "arg": ""}) is None
assert V({"type": "persona", "arg": "sunny"}) and V({"type": "persona", "arg": "ghost"}) is None
assert V({"type": "screenshot"}) == {"type": "screenshot", "arg": ""}
assert V(None) is None and V("open") is None and V({"type": None}) is None

# ---------- LLM reply parsing
P = lambda s: core.parse_reply(s, ("butler",))
assert P('{"say": "Opening it.", "action": {"type": "open", "arg": "youtube"}}') == ("Opening it.", {"type": "open", "arg": "youtube"})
assert P('Sure! {"say": "Hi", "action": null} hope that helps') == ("Hi", None)
assert P("just plain text, no json") == ("just plain text, no json", None)
assert P('{"say": "x", "action": {"type": "shell", "arg": "format c:"}}') == ("x", None)
assert P('{"say": 5, "action": []}') == ("5", None)
assert P("{broken json") == ("{broken json", None)

sp = core.system_prompt(p, "Zed", "Sunday 10:00 AM")
assert "Zed" in sp and "Devanagari" in sp and "youtube" in sp and "Sunday 10:00 AM" in sp

# ---------- config
assert core.load_config()["ollama_model"] == "qwen2.5:3b"
core.save_config({"persona": "sunny"})
assert core.load_config()["persona"] == "sunny" and core.load_config()["whisper_model"] == "small"
open(os.path.join(core.HOME, "config.json"), "w").write("{oops")
try:
    core.load_config()
    raise SystemExit("bad config accepted")
except ValueError:
    pass

# ---- triple-tap Ctrl
def taps(events, n=3):
    c, fired = core.TapCounter(n), []
    for t, kind, ctrl in events:
        if kind == "p":
            c.press(ctrl, t)
        elif c.release(ctrl, t):
            fired.append(round(t, 2))
    return fired


T = lambda *ts: [e for t in ts for e in ((t, "p", True), (t + 0.08, "r", True))]
assert taps(T(0, 0.3, 0.6)) == [0.68]
assert taps(T(0, 0.3, 0.6, 5, 5.3, 5.6)) == [0.68, 5.68]             # works again later
assert taps(T(0, 0.3)) == [] and taps(T(0, 0.9, 1.8)) == []         # too slow
assert taps(T(0, 0.3, 0.6, 0.9)) == [0.68]                            # 4th tap starts a fresh count
assert taps([(0, "p", True), (0.5, "r", True)] + T(1, 1.3)) == []   # a long press doesn't count
chord = [(0, "p", True), (0.05, "p", False), (0.1, "r", False), (0.15, "r", True)]  # Ctrl+C
assert taps(chord + chord + chord) == [] and taps(chord + T(1, 1.3, 1.6)) == [1.68]
rep = [(0, "p", True), (0.03, "p", True), (0.06, "p", True), (0.1, "r", True)]  # auto-repeat while held
assert taps(rep + T(0.3, 0.6)) == [0.68]
assert taps(T(0, 0.3, 0.6) + T(0.9, 1.2, 1.5)) == [0.68, 1.58]
core.HOME = __import__("tempfile").mkdtemp()
assert core.load_config()["chat"] == {"hotkey": True, "taps": 3, "speak": False}

# ---------- per-PC permissions: a new PC (or an old single-PC config) starts with everything off
import json as _j
core.HOME = __import__("tempfile").mkdtemp()
c = core.load_config()
assert c["permissions"]["screen"] is False and not any(c["permissions"].values()) and c["setup_done"] is False
c["permissions"]["mic"], c["setup_done"], c["name"] = True, True, "zed"
core.save_config(c)
assert "permissions" not in _j.load(open(os.path.join(core.HOME, "config.json"))), "permissions must not live in the shared config"
assert core.load_config()["permissions"]["mic"] is True and core.load_config()["name"] == "zed"
core.drive.machine_id = lambda: "otherpc000000"  # same drive, different PC
d = core.load_config()
assert not any(d["permissions"].values()) and d["setup_done"] is False and d["name"] == "zed", "settings travel, permissions do not"
core.HOME = __import__("tempfile").mkdtemp()  # an old config that still has permissions in it
open(os.path.join(core.HOME, "config.json"), "w").write(_j.dumps({"permissions": {"mic": True}, "setup_done": True}))
assert core.load_config()["permissions"]["mic"] is False and core.load_config()["setup_done"] is False

# ---------- new actions: screen, point, key, hud
assert V({"type": "screen", "arg": "what is on my screen"})["type"] == "screen" and V({"type": "screen", "arg": ""}) is not None
assert V({"type": "point", "arg": "x" * 201}) is None
assert V({"type": "key", "arg": "Copy"}) == {"type": "key", "arg": "copy"} and V({"type": "key", "arg": "alt+f4"}) is None
assert V({"type": "hud", "arg": "hide"}) and V({"type": "hud", "arg": "rm"}) is None

# the name must last about as long as the template: a far shorter or longer stretch of speech can't match
tpl = np.random.RandomState(0).randn(20, 13)
d1, j1 = core.dtw_open_end(tpl, tpl)
assert j1 == 20 and d1 < 1e-9
short, long_ = core.dtw_open_end(tpl, tpl[:10])[1], core.dtw_open_end(tpl, np.vstack([tpl, tpl, tpl]))[1]
assert long_ <= 30

# greeting: part of day, name, time; mail count only when there is some; Hindi / Telugu
import datetime as _dt
assert core.greeting("Ashish", _dt.datetime(2026, 12, 7, 8, 5)) == "Good morning, Ashish. It's 8:05 AM."
assert core.greeting("Ashish", _dt.datetime(2026, 12, 7, 15, 30), mails=1).endswith("You have 1 mail that need attention.")
assert core.greeting("A", _dt.datetime(2026, 12, 7, 19, 0), mails=3).startswith("Good evening, A. It's 7:00 PM. You have 3 mails")
assert core.greeting("A", _dt.datetime(2026, 12, 7, 2, 0)).startswith("Hello, A.")
assert "सुप्रभात" in core.greeting("A", _dt.datetime(2026, 12, 7, 8, 0), "hi") and "శుభోదయం" in core.greeting("A", _dt.datetime(2026, 12, 7, 8, 0), "te")

assert core.inverse({"type": "volume", "arg": "up"}) == {"type": "volume", "arg": "down"} and core.inverse({"type": "key", "arg": "close tab"})["arg"] == "reopen tab"
assert core.inverse({"type": "search", "arg": "x"}) is None
assert core.is_risky({"type": "close", "arg": "chrome"}) and not core.is_risky({"type": "close", "arg": "youtube"}) and core.is_risky({"type": "key", "arg": "close window"})
assert not core.is_risky({"type": "key", "arg": "close tab"})
print("all core tests passed")
