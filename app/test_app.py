"""Run: python test_app.py   Exercises the real controller (app.Ctl) with a fake bus, mic, tracker and OS; no Qt/camera/audio needed."""
import datetime
import os
import sys
import tempfile
import threading
import time
import types

import numpy as np

import core

core.HOME = tempfile.mkdtemp()
calls = []
sys.modules["pyautogui"] = types.SimpleNamespace(scroll=lambda n: calls.append(("scroll", n)), press=lambda k: calls.append(("press", k)),
                                                 hotkey=lambda *k: calls.append(("hotkey", k)), screenshot=lambda p: None)
sys.modules["pyperclip"] = types.SimpleNamespace(paste=lambda: "", copy=lambda t: None)
import webbrowser
webbrowser.open = lambda u: calls.append(("web", u))

# the one place the controller opens a dialog (password) - fake it: user cancels
qw = types.ModuleType("PySide6.QtWidgets")
qw.QInputDialog = types.SimpleNamespace(getText=lambda *a: ("", False))
qw.QLineEdit = types.SimpleNamespace(Password=2)
sys.modules["PySide6"], sys.modules["PySide6.QtWidgets"] = types.ModuleType("PySide6"), qw
import app


class Sig:
    def __init__(self, log, name):
        self.log, self.name = log, name

    def emit(self, *a):
        self.log.append((self.name, *a))


class Bus:
    def __init__(self):
        self.log = []
        for n in ("state", "level", "caption", "quit", "chat_toggle", "chat_line", "status", "hud", "point", "log_toggle"):
            setattr(self, n, Sig(self.log, n))

    def lines(self, name):
        return [e[1:] for e in self.log if e[0] == name]


class Tk:
    def __init__(self):
        self.n = 0

    def sync(self):
        self.n += 1

    def stop(self):
        pass


core.ensure_defaults()
bus = Bus()
ctl = app.Ctl(types.SimpleNamespace(debug=False), types.SimpleNamespace(thread=lambda: None), bus)
ctl.tracker = tk = Tk()
ctl.act = __import__("actions").Actions(ctl.cfg, ctl.on_scroller, ctl.on_app)
wait = lambda cond, s=3: [time.sleep(0.02) for _ in range(int(s / 0.02)) if not cond()]

# ---- everything off by default: a command is refused with a spoken reason, nothing happens
assert not any(ctl.cfg()["permissions"].values()) and ctl.cfg()["automations"] == {}
say = ctl.respond("open youtube", speak=False)
assert "Permissions" in say and not any(c[0] == "web" for c in calls)
ctl.cfg()["permissions"]["open"] = True
say = ctl.respond("open youtube", speak=False)
assert say == "Opening YouTube." and calls[-1] == ("web", "https://www.youtube.com")
assert ctl.respond("search about today's current affairs", speak=False).startswith("Searching") and "search?q=today" in calls[-1][1]
assert bus.lines("caption")[-1] == ("Searching for today's current affairs.",)

# ---- persona switch by voice + saved
core.save_persona({**core.load_persona("butler"), "name": "sunny2"})
ctl.respond("switch to sunny2", speak=False)
assert ctl.persona["name"] == "sunny2" and core.load_config()["persona"] == "sunny2"

# ---- automations: off until enabled; voice trigger runs the steps; permissions respected
ctl.respond("block ads", speak=False)
time.sleep(0.2)
assert not any("uBlock" in str(c) for c in calls)
ctl.cfg()["automations"]["ad-blocker-guide"] = {"enabled": True, "last_run": ""}
say = ctl.respond("please block ads", speak=False)
assert say == "Running Stop ads (advanced, guided)."
wait(lambda: any("uBlock" in str(c) for c in calls))
assert any("uBlock" in str(c) for c in calls)
assert core.load_config()["automations"]["ad-blocker-guide"]["last_run"], "last run saved"

# ---- scheduled mail report: needs the permission AND this session's password; never stores the password
import mailreport
_rp = os.path.join(core.HOME, "mail.md")
open(_rp, "w").write("# r\n\n## Needs your attention\n- Ann: hello\n- Bob: hi\n\n## Promotions filtered out\n- None.\n")
mailreport.run_report = lambda cfg, pw, **k: ("3 new emails. 1 looks personal.", _rp)
ctl.cfg()["automations"]["mail-report"] = {"enabled": True, "last_run": ""}
ctl.cfg()["mail"]["user"] = "me@gmail.com"
bus.log.clear()
for a in ctl.sched.due(datetime.datetime(2026, 12, 1, 8, 1)):
    ctl.run_auto(a)
wait(lambda: bus.lines("chat_line"))
assert any("needs permission: mail" in l[1] for l in bus.lines("chat_line"))
ctl.cfg()["permissions"]["mail"] = True
bus.log.clear()
ctl.run_auto(next(a for a in ctl.autos() if a["id"] == "mail-report"))
wait(lambda: bus.lines("chat_line"))
assert any("Run the mail report once" in l[1] for l in bus.lines("chat_line"))  # no password yet: asks, doesn't guess
ctl.mail_pw = "app-password"
bus.log.clear()
ctl.run_auto(next(a for a in ctl.autos() if a["id"] == "mail-report"))
wait(lambda: any("3 new emails" in l[1] for l in bus.lines("chat_line")))
assert any("3 new emails" in l[1] for l in bus.lines("chat_line"))
assert "app-password" not in open(os.path.join(core.HOME, "config.json")).read()
assert ctl.mail_count == 2 and ({"mail": 2},) in bus.lines("hud"), "priority-mail badge gets the real count"

# ---- camera toggles by voice go through permissions and the tracker
assert "Permissions" in ctl.respond("start hand scroll", speak=False)       # camera permission off
ctl.cfg()["permissions"]["camera"] = True
assert "Allow 'control" in ctl.on_scroller("pinch")                           # control off
ctl.cfg()["permissions"]["control"] = True
assert ctl.on_scroller("pinch") == "Hand control on." and ctl.cfg()["hand"]["enabled"] and tk.n >= 1
assert ctl.on_scroller("blink") == "Eye control on." and ctl.cfg()["eyes"]["enabled"] and not ctl.cfg()["hand"]["enabled"]
assert ctl.on_scroller("off") and not ctl.cfg()["eyes"]["enabled"]


# ---- name test and name change with a fake mic
class W:
    name, threshold = "talos", 1.5

    def match(self, a):
        return a[0] < 3, 0, float(a[0])

    def save(self):
        pass


class Mic:
    def __init__(self, vals):
        self.vals, self.user_muted = list(vals), False

    def next_utterance(self, timeout=None):
        return np.array([self.vals.pop(0)], np.float32) if self.vals else None

    def interrupt(self):
        pass

    def stop_capture(self):
        pass


ctl.mic, ctl.wake, ctl.wake_base = Mic([0.8, 1.0, 0.9, 1.1, 3.0, 2.6, 3.4]), W(), 1.5
ctl.wake.threshold = 1.5
msgs = []
out = ctl.check("name", msgs.append)
assert out.startswith("Name pronunciation: works"), out
sc = core.load_config()["wake_threshold_scale"]
assert 1.1 < sc * 1.5 < 2.6 and abs(ctl.wake.threshold - 1.5 * sc) < 1e-6
assert len(msgs) == 7  # it prompted for each try
ctl.mic = Mic([2.0, 2.4, 2.2, 2.3, 2.1, 2.5, 2.2])
bad = ctl.check("name", lambda s: None)
assert "needs attention" in bad and "alike" in bad and core.load_config()["wake_threshold_scale"] == sc  # failure changes nothing
core.Wake.enroll = staticmethod(lambda name, samples: (_ for _ in ()).throw(ValueError("Those samples were too quiet")) if len(samples) < 5 else W())
ctl.mic = Mic([1, 1, 1, 1, 1])
assert ctl.rename("jarvis!", lambda s: None).startswith("The name must")
ctl.mic = Mic([1, 1, 1])
assert "didn't hear" in ctl.rename("friday", lambda s: None)
ctl.mic = Mic([1, 1, 1, 1, 1])
assert ctl.rename("friday", lambda s: None) == 'Saved. I will answer to "friday".' and core.load_config()["name"] == "friday"
assert core.load_config()["wake_threshold_scale"] == 1.0

# ---- ctrl x3 and dictation key are wired in start_keys (needs pynput: skipped here), chat reply path:
bus.log.clear()
ctl.cfg()["chat"]["speak"] = False
ctl.on_chat("scroll down")
wait(lambda: bus.lines("chat_line"))
assert bus.lines("chat_line")[-1][0] == "Talos"

# ---- screen reading: off by default, then scan -> card -> spoken answer; the answer is never run as a command
import screen
bus.log.clear()
assert "Look at my screen" in ctl.respond("what is on my screen", speak=False), "refused until the screen permission is on"
assert not ctl.perm("screen")
asked = []
screen.read = lambda cfg, q, region=None, **k: asked.append((q, region)) or "It is a code editor."
screen.window_title = lambda: "main.ts"
ctl.set_perm("screen", True)
assert ({"screen_on": True},) in bus.lines("hud")
bus.log.clear()
assert ctl.respond("what is on my screen", speak=False) == "Looking at your screen."
wait(lambda: not ctl.scanning and ctl.last_say == "It is a code editor.")
assert asked == [("what is on my screen", None)] and not ctl.scanning
assert ("scanning",) in bus.lines("state") and bus.lines("state")[-1] == ("idle",)
card = [h[0] for h in bus.lines("hud") if "summary" in h[0]][0]
assert card == {"summary": "It is a code editor.", "window": "WINDOW: MAIN.TS"}
assert [t[0] for t in ctl.log][-3:] == ["YOU", "TALOS", "TALOS"]
screen.read = lambda *a, **k: (_ for _ in ()).throw(screen.ScreenError("The screen-reading model isn't installed."))
bus.log.clear()
ctl.read_screen("x", None)
assert ({"clear": True},) in bus.lines("hud") and ctl.last_say.startswith("The screen-reading model")
assert not ctl.scanning

# ---- pointing: "what is this" starts watching the mouse; a circle reads only that region; a timeout says so
screen.read = lambda cfg, q, region=None, **k: asked.append((q, region)) or "A save button."
bus.log.clear()
assert ctl.respond("what is this", speak=False).startswith("Point at it")
assert bus.lines("point") == [()] and ctl.pending_q == "what is this"
asked.clear()
ctl.on_pointed(("circle", 800, 400, 90))
wait(lambda: asked and not ctl.scanning)
assert asked == [("what is this", (680, 280, 920, 520))], asked
ctl.on_pointed(None)
wait(lambda: ctl.last_say.startswith("I didn't see"))
assert ctl.last_say.startswith("I didn't see")

# ---- HUD voice commands and voice keyboard shortcuts
bus.log.clear()
ctl.respond("dismiss", speak=False)
assert ({"clear": True},) in bus.lines("hud") and not bus.lines("caption"), "hud commands are silent"
ctl.respond("show log", speak=False)
assert bus.lines("log_toggle") == [()]
ctl.respond("clear session", speak=False)
assert ({"log": []},) in bus.lines("hud")
ctl.cfg()["permissions"]["control"] = False
n = len(calls)
assert "Permissions" in ctl.respond("copy", speak=False) and len(calls) == n, "keys need the control permission"
ctl.cfg()["permissions"]["control"] = True
ctl.respond("select all", speak=False)
assert calls[-1] == ("hotkey", ("ctrl", "a"))
assert ctl.on_log_action("screen") is None

# ---- dictation must not throw the full-screen HUD over your work
bus.log.clear()
ctl.stt = types.SimpleNamespace(transcribe=lambda a, lang=None: ("hello there", "en"))
ctl.dictate(np.zeros(16000, np.float32))
assert {s[0] for s in bus.lines("state")} == {"dictating", "idle"} and ({"dictation": '"hello there"'},) in bus.lines("hud")

# ---- drive pulled: everything is released and the app quits
stopped, timers = [], []
ctl.tracker.stop = lambda: stopped.append("tracker")
app.threading.Timer = lambda *a, **k: types.SimpleNamespace(start=lambda: timers.append(a), daemon=False)
bus.log.clear()
ctl.on_drive_lost()
assert ctl.stop.is_set() and stopped == ["tracker"] and bus.lines("quit") == [()] and timers and timers[0][1] is app.os._exit

# ---- open any installed app by name (Start Menu lookup is faked)
import actions
apps = {"google chrome": "C:/p/Google Chrome.lnk", "spotify": "C:/p/Spotify.lnk", "visual studio code": "C:/p/VS Code.lnk"}
assert actions.find_app("chrome", apps).endswith("Google Chrome.lnk") and actions.find_app("Spotify", apps).endswith("Spotify.lnk")
assert actions.find_app("spotfy", apps).endswith("Spotify.lnk") and actions.find_app("photoshop", apps) is None
assert core.validate_action({"type": "app", "arg": "Google Chrome"}) == {"type": "app", "arg": "google chrome"}
assert core.validate_action({"type": "app", "arg": "..\\evil.exe"}) is None and core.validate_action({"type": "app", "arg": "a/b"}) is None
ac = actions.Actions(lambda: {"permissions": {"open": False}})
assert "Open websites and apps" in ac.run({"type": "app", "arg": "chrome"}), "refusal says exactly which box to tick"


# ---- close apps / tabs / windows
assert core.validate_action({"type": "close", "arg": "Chrome"}) == {"type": "close", "arg": "chrome"} and core.validate_action({"type": "close", "arg": "a;b"}) is None
assert core.validate_action({"type": "key", "arg": "close window"}) == {"type": "key", "arg": "close window"}
calls = []
class R:
    def __init__(s, rc): s.returncode = rc
assert actions.close_app("google chrome", run=lambda a, **k: calls.append(a) or R(1 if "/IM" in a else 0)) is True
assert calls == [["taskkill", "/IM", "googlechrome.exe"], ["taskkill", "/FI", "WINDOWTITLE eq *google chrome*"]] and "/F" not in sum(calls, [])
assert actions.close_app("nothing", run=lambda a, **k: R(128)) is False
ac = actions.Actions(None)
assert "won't close" in ac.run({"type": "close", "arg": "ollama"}) and "won't close" in ac.run({"type": "close", "arg": "task explorer"})
assert "Switch to the youtube tab" in ac.run({"type": "close", "arg": "youtube"})  # not the tab in front (no window title off Windows)
ac2 = actions.Actions(lambda: {"permissions": {"control": False}})
assert "Control the mouse and keyboard" in ac2.run({"type": "close", "arg": "chrome"})

# ---- false wake triggers: the threshold learns to stay below the distances that woke Talos for nothing
ct = object.__new__(app.Ctl)
ct.wake, ct.wake_base = types.SimpleNamespace(threshold=1.3), 1.3
ct.cfg_ = {"wake_threshold_scale": 1.0, "wake_false": []}
ct.save = lambda: None
ct.tune_threshold()
assert ct.wake.threshold == 1.3
ct.false_trigger(1.2)
assert abs(ct.wake.threshold - 1.14) < 1e-6 and ct.cfg_["wake_false"] == [1.2]
ct.false_trigger(0.5)
assert abs(ct.wake.threshold - 1.04) < 1e-6, "never below 0.8 x the enrolled threshold"
for _ in range(12):
    ct.false_trigger(1.0)
assert len(ct.cfg_["wake_false"]) == 8

# ---- greeting
said = []
cg = object.__new__(app.Ctl)
cg.cfg_, cg.mail_count, cg.say = {"greet": True, "user_name": "ashish kumar", "stt_language": "auto"}, 2, said.append
cg.greet()
assert "Ashish Kumar" in said[0] and "2 mails" in said[0]
cg.cfg_["greet"] = False
cg.greet()
assert len(said) == 1, "greeting can be switched off"

# ---- timer, notes, brightness, find file, media keys
import tempfile
core.HOME = tempfile.mkdtemp()
actions.core.HOME = core.HOME
ac = actions.Actions(None)
assert ac.run({"type": "note", "arg": "buy milk"}) is None and ac.run({"type": "note", "arg": "call mom"}) is None
r = ac.run({"type": "notes", "arg": "read"})
assert "buy milk" in r and "call mom" in r
assert core.validate_action({"type": "timer", "arg": "300"}) and core.validate_action({"type": "timer", "arg": "300|drink water"})
assert core.validate_action({"type": "timer", "arg": "2"}) is None and core.validate_action({"type": "timer", "arg": "300;rm"}) is None
assert core.validate_action({"type": "brightness", "arg": "40"}) and core.validate_action({"type": "brightness", "arg": "400"}) is None
assert core.validate_action({"type": "brightness", "arg": "up; calc"}) is None and core.validate_action({"type": "find", "arg": "../x"}) is None
assert core.validate_action({"type": "key", "arg": "play pause"})
d = tempfile.mkdtemp()
os.makedirs(os.path.join(d, "Docs", "old"))
for n_, mt in (("resume old.pdf", 1000), ("resume 2026.pdf", 2000), ("notes.txt", 3000)):
    p_ = os.path.join(d, "Docs", n_)
    open(p_, "w").write("x")
    os.utime(p_, (mt, mt))
assert actions.find_file("resume", [d]).endswith("resume 2026.pdf"), "newest match wins"
assert actions.find_file("resume pdf", [d]).endswith("resume 2026.pdf") and actions.find_file("nothing", [d]) is None
ran = []
class RP:
    def __init__(s, out=""): s.stdout = out
assert actions.set_brightness("up", run=lambda a, **k: ran.append(a[-1]) or RP("50")) is None and "WmiSetBrightness(1,60)" in ran[-1]
assert actions.set_brightness("30", run=lambda a, **k: ran.append(a[-1]) or RP("50")) is None and "WmiSetBrightness(1,30)" in ran[-1]
assert "can't change the brightness" in actions.set_brightness("up", run=lambda a, **k: RP(""))
timers = []
ct = object.__new__(app.Ctl)
ct.say = lambda s, *a, **k: timers.append(s)
_T = app.threading.Timer
app.threading.Timer = lambda s, f: types.SimpleNamespace(start=lambda: (timers.append(s), f()))
ct.on_app("timer", "300|drink water")
app.threading.Timer = _T
assert timers == [300, "Time's up. drink water"], timers

# ---- confirm before closing, and undo of the last command
ran = []
ctl.act.run = lambda a: ran.append(a) and None
ctl.cfg_["confirm_risky"] = True
assert "Say yes" in ctl.respond("close chrome", speak=False) and ran == []
ctl.respond("yes", speak=False)
assert ran == [{"type": "close", "arg": "chrome"}], ran
ctl.respond("close notepad", speak=False)
assert "cancelled" in ctl.respond("cancel", speak=False) and len(ran) == 1
ctl.respond("close notepad", speak=False)
ctl.respond("volume up", speak=False)  # not an answer: the pending close is dropped, the new command runs
assert ran[-1] == {"type": "volume", "arg": "up"} and ctl.pending is None
ctl.respond("yes", speak=False)  # nothing pending now: not executed as a command
assert ran[-1] == {"type": "volume", "arg": "up"}
ctl.respond("undo last command", speak=False)
assert ran[-1] == {"type": "volume", "arg": "down"}
assert "nothing I can undo" in ctl.respond("undo last command", speak=False)
ctl.cfg_["confirm_risky"] = False
ctl.respond("close chrome", speak=False)
assert ran[-1] == {"type": "close", "arg": "chrome"}

# ---- Esc: cancel listening / thinking / speaking without running anything
ctl.cfg_["esc_cancel"] = True
ctl.st("idle")
assert not ctl.esc_active(), "idle: Esc belongs to your apps"
for st_ in ("wake", "listening", "thinking", "speaking", "dictating"):
    ctl.st(st_)
    assert ctl.esc_active(), st_
ctl.st("idle")
ctl.st("listening")
ctl.cfg_["esc_cancel"] = False
assert not ctl.esc_active()
ctl.cfg_["esc_cancel"] = True
ctl.state_t -= 100
assert not ctl.esc_active(), "a stuck state stops swallowing Esc after 90 s"

# cancel while the LLM is still thinking: the late answer is dropped and its action never runs
ran.clear()
gate = threading.Event()
real_chat = ctl.br.chat
ctl.br.chat = lambda *a, **k: (gate.wait(3), ("Closing everything.", {"type": "volume", "arg": "up"}))[1]
res = []
th = threading.Thread(target=lambda: res.append(ctl.respond("tell me a story about dragons", speak=False)), daemon=True)
th.start()
wait(lambda: ctl.state == "thinking")
ctl.pending = ({"type": "close", "arg": "x"}, time.monotonic() + 20)
bus.log.clear()
ctl.cancel()
gate.set()
th.join(3)
assert res == [""] and ran == [] and ctl.pending is None and ctl.state == "idle"
assert ("state", "idle") in bus.log and bus.lines("caption")[-1] == ("Cancelled.",)
ctl.br.chat = real_chat

# cancel stops speech, wakes the mic wait and throws away a key recording
class M2:
    def __init__(self):
        self.n, self.stopped, self.intr = 0, 0, 0

    def interrupt(self):
        self.intr += 1

    def stop_capture(self):
        self.stopped += 1


class Sp:
    stopped = 0

    def stop(self):
        Sp.stopped += 1


ctl.mic, ctl.speaker = M2(), Sp()
ctl.held.set()
ctl.cheld.set()
ctl.cancel()
assert ctl.mic.intr == 1 and ctl.mic.stopped == 1 and Sp.stopped == 1 and not ctl.held.is_set() and not ctl.cheld.is_set()
ctl.speaker = None

# Esc while waiting for the command after the name: no command, and it is not counted as a false trigger
class Wait:
    def next_utterance(self, timeout=None):
        wait_ev.wait(3)
        return None

    def drain(self):
        pass

    def interrupt(self):
        wait_ev.set()

    def stop_capture(self):
        pass


wait_ev = threading.Event()
ctl.mic, ctl.wake = Wait(), W()
ctl.cfg_["wake_ack"], ctl.cfg_["wake_false"] = False, []
th = threading.Thread(target=lambda: ctl.converse(np.zeros(16000, np.float32), 16000), daemon=True)
th.start()
wait(lambda: ctl.state == "listening")
ctl.cancel()
th.join(3)
assert not th.is_alive() and ctl.cfg_["wake_false"] == [] and ctl.state == "idle"

# a second launch / Stop Talos reach the running one through the lock port
import socket
lk = socket.socket()
lk.bind(("127.0.0.1", 0))
got = []
threading.Thread(target=app.serve_lock, args=(lk, got.append), daemon=True).start()
port = lk.getsockname()[1]
assert app.tell_running("show", port) and app.tell_running("quit", port)
wait(lambda: len(got) == 2)
assert got == [b"show", b"quit"], got
free = socket.socket()
free.bind(("127.0.0.1", 0))
dead = free.getsockname()[1]
free.close()
assert not app.tell_running("show", dead), "nothing running: reported, not raised"

# ---- audit trail: every executed action is recorded with what you said and why; confirm/undo too
import audit
import actions
audit.clear()
ctl.cfg_["confirm_risky"] = True
ran.clear()
ctl.respond("volume up", speak=False)
ctl.respond("close notepad", speak=False)
ctl.respond("yes", speak=False)
rows = audit.recent()
assert [(r["action"], r["route"]) for r in rows] == [("volume up", "voice command"), ("close notepad", "asked you to confirm"), ("close notepad", "confirmed by you")], rows
assert rows[0]["heard"] == "volume up" and rows[0]["source"] == "typed"
audit.clear()
for i in range(1200):
    audit.record("voice", "x" * 150, "voice command", {"type": "note", "arg": "y" * 100}, "done")
assert len(audit.recent(5000)) <= 1200 and os.path.getsize(audit.path()) < 600_000
audit.clear()
assert audit.recent() == []

# ---- finer permissions: notes, screenshots and file search each have their own switch (all off by default)
a2 = actions.Actions(lambda: {"permissions": {k: False for k in ("open", "control", "camera", "screen", "notes", "screenshots", "files")}}, None, None)
for t, arg, label in (("note", "zqxnote", "Save and read my notes"), ("notes", "", "Save and read my notes"), ("screenshot", "", "Save screenshots"),
                      ("find", "report", "Find files by name")):
    assert label in a2.run({"type": t, "arg": arg}), t
assert not os.path.exists(actions.note_file()) or "zqxnote" not in open(actions.note_file()).read()

# ---- closing apps: only plain spoken names; wildcards, short names and system programs are refused
a3 = actions.Actions(lambda: {"permissions": {"control": True}}, None, None)
closed = []
actions.close_app = lambda n, **k: closed.append(n) or True
for bad in ("*", "chrome*", 'a" /f', "ab", "task manager", "windows terminal", "..\\evil"):
    assert "won't close" in a3.run({"type": "close", "arg": bad}), bad
assert closed == [] and a3.run({"type": "close", "arg": "notepad"}) is None and closed == ["notepad"]

# ---- the voice list is only fetched from Microsoft with the online-voice permission
import types as _t
fetched = []
sys.modules["edge_tts"] = _t.SimpleNamespace(list_voices=lambda: fetched.append(1) or [])
ctl.cfg_["permissions"]["online_voice"] = False
ctl.fetch_voices()
assert fetched == [] and ctl.voices_live() is None
ctl.cfg_["permissions"]["online_voice"] = True
ctl.fetch_voices()
assert fetched == [1]
ctl.cfg_["permissions"]["online_voice"] = False

# ---- erase keeps the downloaded models, removes every personal file; a torn config write cannot happen
h = tempfile.mkdtemp()
for d in ("hf", "ollama-models", "machines", "personas"):
    os.makedirs(os.path.join(h, d))
for f in ("setup-done.txt", "config.json", "notes.txt", "audit.jsonl", "talos.log", "wake.npz", os.path.join("machines", "x.json")):
    open(os.path.join(h, f), "w").write("x")
gone = app.erase_data(h)
assert sorted(os.listdir(h)) == ["hf", "ollama-models", "setup-done.txt"] and "notes.txt" in gone and "machines" in gone
core.save_config(core.load_config())
assert not [f for f in os.listdir(core.HOME) if f.endswith(".tmp")] and core.load_config()["name"]
print("all app wiring tests passed")
