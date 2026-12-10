"""Run: python test_ui.py
PySide6 isn't available where this is developed, so Qt is replaced by a stand-in that accepts any call. That catches typos, wrong
primitive names and logic errors in ui.py (every primitive visor.py can emit is painted; the HUD's point/circle flow is run).
It cannot catch misuse of Qt's real API: that only shows on a real PC (see README, "If something looks wrong")."""
import math
import sys
import time
import types


class Meta(type):
    def __getattr__(cls, n):
        return Stub()


class Stub(metaclass=Meta):
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, n):
        return Stub()

    def __call__(self, *a, **k):
        return Stub()

    def _num(self, *a):
        return 10.0
    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __truediv__ = __rtruediv__ = __or__ = __ror__ = _num

    def __float__(self):
        return 10.0


def _mod(name):
    m = types.ModuleType(name)
    m.__getattr__ = lambda n: n if n.startswith("__") and n.endswith("__") else type(n, (Stub,), {})
    return m


for n in ("PySide6", "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets"):
    sys.modules[n] = _mod(n)
sys.modules["PySide6.QtCore"].Signal = lambda *a: Stub()
sys.modules["PySide6.QtCore"].QObject = Stub
sys.modules["PySide6.QtWidgets"].QWidget = Stub
sys.modules["PySide6"].__path__ = []

import ui
import visor
from ui import Painter

# ---- every primitive of every screen and state paints without error
rec = Stub()
pa = Painter()
kinds = set()
for mode in ("overlay", "voice"):
    for state in ("listening", "thinking", "speaking", "scanning"):
        v = visor.Visor(1920, 1080, mode)
        v.set_state("wake")
        v.set_state(state)
        v.d.update(summary="It is a code editor with one error.", window="WINDOW: X", dictation='"hi"', mail=2, screen_on=True, scan=0.4,
                   reticle=(500, 400, 0.5), trail=[(1, 2), (3, 4), (5, 6)], dwell=0.5, cursor=(5, 6), prompt="hello",
                   log=[("YOU", "08:00:00", "hello there", "EN"), ("TALOS", "08:00:01", "hi", "SPOKEN")], chips=['"a"'])
        for _ in range(10):
            v.tick(0.03, 0.5)
        prims = v.primitives()
        kinds |= {p[0] for p in prims}
        pa.paint(rec, prims, v.w, v.h)
assert {"scrim", "rect", "line", "circle", "disc", "plate", "ellipse", "arc", "poly", "text"} <= kinds
assert Painter._glow and Painter._radial  # glow is part of the primitive set even though the current screens don't emit it
pa.paint(rec, [("glow", 10, 10, 50, (0, 229, 255), 0.5)], 1920, 1080)

# ---- the camera mirror window takes a numpy frame without error
import numpy as np
mw = object.__new__(ui.Mirror)
mw.pic = Stub()
mw.frame(np.zeros((480, 640, 3), np.uint8))

gt = object.__new__(ui.GazeTarget)
gt.pt = (0.5, 0.5)
gt.paintEvent(None)
gt.at(0.3, 0.3)
assert gt.pt == (0.3, 0.3)
gt.at(-1, -1)
assert gt.pt is None

# ---- the HUD's point flow: a circle of mouse positions is reported once, in screen pixels, and the reticle locks on
class P:
    def __init__(self, x, y):
        self.px, self.py = x, y

    def __sub__(self, o):
        return P(self.px - o.px, self.py - o.py)

    def x(self):
        return self.px

    def y(self):
        return self.py


pos = [P(0, 0)]
ui.QCursor = types.SimpleNamespace(pos=lambda: pos[0])
h = object.__new__(ui.HudOverlay)
h.k, h.dpr, h.origin = 1.0, 1.0, P(0, 0)
h.v = visor.Visor(1920, 1080, "overlay")
h.watch, h.trail, h.reticle, h.point_until = ui.mousewatch.MouseWatch(), ui.deque(maxlen=40), None, 0.0
got = []
h.pointed = types.SimpleNamespace(emit=got.append)
h.start_point(5)
assert h.point_until > time.monotonic() and h.v.d["hint"] == "POINT OR CIRCLE WHAT YOU MEAN"
t0 = time.monotonic()
for i in range(45):
    a = 2 * math.pi * 1.1 * i / 45
    pos[0] = P(800 + 90 * math.cos(a), 400 + 90 * math.sin(a))
    h._mouse(t0 + i / 30)
assert len(got) == 1 and got[0][0] == "circle" and abs(got[0][1] - 800) < 40 and abs(got[0][2] - 400) < 40, got
assert h.reticle and h.v.d["reticle"][2] > 0 and h.point_until == 0.0 and h.v.d["hint"] == ""
h._mouse(t0 + 3)  # reticle lock-on finishes
assert h.v.d["reticle"][2] == 1.0

# nothing pointed at: times out once and says so
got.clear()
h.reticle = None
h.start_point(0.01)
time.sleep(0.05)
h._mouse(time.monotonic())
assert got == [None] and h.point_until == 0.0
h._mouse(time.monotonic())
assert got == [None], "the timeout is reported once"

# result card, clear
h.hold_until = 0.0
h.merge({"summary": "x"})
assert h.hold_until > time.monotonic() and h.v.d["summary"] == "x"
h.merge({"clear": True})
assert h.v.d["summary"] == "" and h.hold_until == 0.0 and h.reticle is None

# dictation is not a reason to show the HUD
h.state, h.idle_at = "idle", None
h.get_cfg = lambda: {"hud": {"enabled": True}}
h.set_state("dictating")
assert h.state == "idle" and h.idle_at is None
h.get_cfg = lambda: {"hud": {"enabled": False}}  # HUD switched off in the panel: calling Talos shows nothing
h.set_state("listening")
assert h.state == "idle"
print("all ui tests passed")
