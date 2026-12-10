"""Run: python test_esc.py   Esc guard, Mic.interrupt and Speaker.stop (no audio device, no Windows needed)."""
import sys
import threading
import time
import types

import numpy as np

sys.modules["sounddevice"] = types.SimpleNamespace(InputStream=lambda **k: types.SimpleNamespace(start=lambda: 0, stop=lambda: 0, close=lambda: 0))
import audio
import core
import esc

ESC, A = 0x1B, 0x41
DN, UP = 0x100, 0x101

# ---- idle: Esc is never touched and nothing is cancelled
state, cancelled, now = {"active": False}, [], [0.0]
g = esc.EscGuard(lambda: state["active"], lambda: cancelled.append(1), clock=lambda: now[0])
assert g.handle(DN, ESC) is False and g.handle(UP, ESC) is False and not cancelled

# ---- active: the press is swallowed (and cancels once), repeats and the release too; the next idle press passes through
state["active"] = True
assert g.handle(DN, ESC) is True and cancelled == [1]
state["active"] = False  # cancel made Talos idle: the auto-repeat of the SAME press must still be swallowed
now[0] = 0.5
assert g.handle(DN, ESC) is True and cancelled == [1]
assert g.handle(UP, ESC) is True
assert g.handle(DN, ESC) is False and g.handle(UP, ESC) is False and cancelled == [1]

# ---- other keys are never swallowed, even while active; sys-key messages count too
state["active"] = True
assert g.handle(DN, A) is False and g.handle(UP, A) is False
assert g.handle(0x104, ESC) is True and len(cancelled) == 2 and g.handle(0x105, ESC) is True

# ---- a key-up that never arrives must not swallow Esc for good
state["active"] = False
assert g.handle(DN, ESC) is False
state["active"] = True
g.handle(DN, ESC)  # swallowed again
now[0] = 10.0
state["active"] = False
assert g.handle(DN, ESC) is False, "stale swallow expired"

# ---- Mic.interrupt wakes a waiting next_utterance at once, and only that wait
m = audio.Mic()
out = []
t = threading.Thread(target=lambda: out.append(m.next_utterance(timeout=None)), daemon=True)
t.start()
time.sleep(0.4)
assert t.is_alive()
m.interrupt()
t.join(2)
assert not t.is_alive() and out == [None]
t0 = time.monotonic()
assert m.next_utterance(timeout=0.3) is None and time.monotonic() - t0 >= 0.25, "a later wait is not affected"
m.q.put(np.zeros(512, np.float32))
m.interrupt()
assert m.q.empty(), "audio heard before Esc is dropped"

# ---- Speaker.stop ends playback; the next say() starts clean
mixer = types.SimpleNamespace(on=False, init=lambda: None, get_init=lambda: True)
music = types.SimpleNamespace(load=lambda p: None, play=lambda: None, get_busy=lambda: True, stop=lambda: None, unload=lambda: None)
sys.modules["pygame"] = types.SimpleNamespace(mixer=types.SimpleNamespace(get_init=lambda: True, init=lambda: None, music=music))
sp = audio.Speaker(None, lambda: {"permissions": {"online_voice": False}})
th = threading.Thread(target=sp._play, args=("x.mp3",), daemon=True)
th.start()
time.sleep(0.3)
assert th.is_alive()
sp.stop()
th.join(2)
assert not th.is_alive()
spoken = []
sp._fallback = lambda text: spoken.append(text)
import tempfile
core.HOME = tempfile.mkdtemp()
core.ensure_defaults()
sp.say("hello", core.load_persona("butler"))
assert spoken == ["hello"] and not sp.halt.is_set()
print("esc tests passed")
