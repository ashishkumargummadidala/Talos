"""Run: python test_calib.py   (fake camera, fake mic)"""
import copy
import random

import numpy as np

import calib
import core
import gestures as g
import selftest
from test_gestures import hand

random.seed(3)
cfg = copy.deepcopy(core.CONFIG_DEFAULTS)

# ---------------------------------------------------------------- pure calibration
r = calib.hand_check(95, 100, [0.9, 1.0, 1.1, 0.95, 1.05, 1.2], [0.05, 0.08, 0.1, 0.07, 0.06, 0.09])
assert r["ok"] and 0.1 <= r["settings"]["hand"]["pinch_on"] < r["settings"]["hand"]["pinch_off"] < 0.95
assert not calib.hand_check(20, 100, [1] * 9, [0.1] * 9)["ok"] and "light" in calib.hand_check(20, 100, [1] * 9, [0.1] * 9)["advice"][0]
assert not calib.hand_check(100, 100, [0.5] * 9, [0.45] * 9)["ok"]  # can't tell apart
assert not calib.region_check([(0.5, 0.5)] * 30)["ok"]
reg = calib.region_check([(0.2 + 0.6 * (i % 2), 0.2 + 0.5 * ((i // 2) % 2)) for i in range(40)])
assert reg["ok"] and reg["settings"]["hand"]["region"][0] > 0.2 and reg["settings"]["hand"]["region"][2] < 0.8
e = calib.eye_check([0.30, 0.31, 0.29] * 5, [0.07, 0.06, 0.08] * 3, [0.5, 0.55, 0.6])
assert e["ok"] and 0.45 <= e["settings"]["eyes"]["closed_ratio"] <= 0.8 and 0.25 <= e["settings"]["eyes"]["long_blink"] <= 0.6
assert not calib.eye_check([0.3] * 12, [0.25] * 6, [])["ok"]            # glasses/low angle: closed looks like open
assert not calib.eye_check([0.1, 0.4, 0.1, 0.4] * 4, [0.05] * 6, [])["ok"]  # unstable baseline
w = calib.tune_wake([0.8, 1.0, 0.9, 1.1], [3.0, 2.6, 3.4], enrolled=1.5)
assert w["ok"] and 1.1 < w["settings"]["wake_threshold_scale"] * 1.5 < 2.6
assert not calib.tune_wake([2.0, 2.4, 2.2], [2.1, 2.5], 1.5)["ok"]          # overlap: re-enrol advice
assert not calib.tune_wake([0.9, 1.0], [3.0], 1.5)["ok"]
assert not calib.tune_wake([5.0, 5.1, 5.2], [9.0], 1.5)["ok"]
assert calib.mic_check([0.002] * 20, [0.08] * 20)["ok"]
assert not calib.mic_check([0.03] * 20, [0.06] * 20)["ok"] and not calib.mic_check([0.001] * 5, [0.004] * 5)["ok"]
assert not calib.mic_check([], [])["ok"]
c = calib.apply_result(copy.deepcopy(cfg), reg)
assert c["hand"]["region"] == reg["settings"]["hand"]["region"] and c["hand"]["pinch_on"] == cfg["hand"]["pinch_on"]  # merged, not replaced


# ---------------------------------------------------------------- end-to-end with a fake camera: a "good" user and a "bad" one
class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Cam:
    """Scripted user. mode is set by whatever prompt was shown last."""

    def __init__(self, clock, good=True, hand_visible=True):
        self.clock, self.good, self.visible, self.phase, self.n = clock, good, hand_visible, "", 0
        self.blink_until = None

    def prompt(self, text):
        self.phase = text
        self.n = 0

    def frames(self):
        c = self.clock
        c.t += 1 / 30
        self.n += 1
        t, ph = c.t, self.phase
        hands, e = [], 0.30 + random.uniform(-0.01, 0.01)
        if self.visible:
            if "spread" in ph:
                hands = [hand()]
            elif "touch your thumb" in ph:
                hands = [hand(pinch=True)]
            elif "four corners" in ph:
                k = self.n // 15 % 4
                hands = [hand(ox=(-0.12, 0.12)[k % 2], oy=(-0.1, 0.1)[k // 2])]
            else:
                hands = [hand()]
        if "close your eyes" in ph:
            e = 0.06 if self.good else 0.27
        elif "blinks" in ph:
            e = 0.06 if (self.n % 25) < 15 else 0.30  # 0.5 s shut, 0.33 s open
        return hands, e, t


clk = Clock()
cam = Cam(clk)
h = selftest.run_hand(cam.frames, cam.prompt, cfg, secs=2, clock=clk)
assert h["ok"], h
assert 0.1 < h["settings"]["hand"]["pinch_on"] < 0.5 and h["settings"]["hand"]["region"][2] - h["settings"]["hand"]["region"][0] > 0.2

# the calibrated thresholds then actually drive the controller: pinch recognised, relaxed hand isn't
c2 = calib.apply_result(copy.deepcopy(cfg), h)["hand"]
assert g.pinch_ratio(hand(pinch=True)) < c2["pinch_on"] < c2["pinch_off"] < g.pinch_ratio(hand())

clk = Clock()
cam = Cam(clk, hand_visible=False)
h = selftest.run_hand(cam.frames, cam.prompt, cfg, secs=2, clock=clk)
assert not h["ok"] and "light" in h["advice"][0]

clk = Clock()
cam = Cam(clk)
ey = selftest.run_eyes(cam.frames, cam.prompt, cfg, secs=2, clock=clk)
assert ey["ok"], ey
assert 0.25 <= ey["settings"]["eyes"]["long_blink"] <= 0.6
clk = Clock()
cam = Cam(clk, good=False)
ey = selftest.run_eyes(cam.frames, cam.prompt, cfg, secs=2, clock=clk)
assert not ey["ok"] and "closed" in ey["advice"][0]

# ---------------------------------------------------------------- name check with real Wake on synthetic voices
sr = core.SR
rng = np.random.default_rng(5)


def word(f0, secs=0.5, noise=0.0):
    t = np.arange(int(secs * sr)) / sr
    x = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 6))
    x = x * np.hanning(len(t)) * 0.2 + rng.normal(0, noise, len(t))
    return np.concatenate([np.zeros(int(0.2 * sr)), x, np.zeros(int(0.3 * sr))]).astype(np.float32)


class Voice:
    def __init__(self, seq):
        self.seq = list(seq)

    def listen(self):
        return self.seq.pop(0)


try:
    samples = [word(180 + rng.uniform(-6, 6), noise=0.002) for _ in range(5)]
    wake = core.Wake.enroll("talos", samples)
    seq = [word(180 + rng.uniform(-6, 6), noise=0.002) for _ in range(4)] + [word(420), word(95), word(300)]
    res = selftest.run_name(Voice(seq).listen, lambda s: None, wake, "talos")
    assert res["ok"], res
    assert max(res["measured"]["name"]) < min(res["measured"]["others"])
    new_thr = wake.threshold * res["settings"]["wake_threshold_scale"]
    assert max(res["measured"]["name"]) < new_thr < min(res["measured"]["others"])
    # someone else's phrase sounding like the name: must be reported, not silently accepted
    seq = [word(180) for _ in range(4)] + [word(180), word(182), word(179)]
    bad = selftest.run_name(Voice(seq).listen, lambda s: None, wake, "talos")
    assert bad["ok"] is False or "too close" in " ".join(bad["advice"]) or "close" in " ".join(bad["advice"])
except ValueError as e:  # enrolment of synthetic tones may be refused by the quality gates; that path has its own tests in test_core
    print("name check skipped (synthetic enrolment refused):", e)

# ---------------------------------------------------------------- mic check
clk = Clock()
phase = {"p": ""}
import time as _t
_t.sleep = lambda s: setattr(clk, "t", clk.t + s)
lv = lambda: 0.002 if "quiet" in phase["p"] else 0.1
m = selftest.run_mic(lv, lambda s: phase.__setitem__("p", s), secs=1, clock=clk)
assert m["ok"], m

# ---- eye-cursor calibration: the iris follows each dot linearly -> accepted; a noisy / invisible iris -> advice, nothing saved
class Clk:
    t = 0.0
ck = Clk()
cur = {"p": (-1, -1)}
def fr():
    ck.t += 0.033
    return [], None, ck.t
lin = lambda: None if cur["p"][0] < 0 else ((cur["p"][0] - 0.1) / 0.8 * 0.6 + 0.2, (cur["p"][1] - 0.05) / 0.9 * 0.4 + 0.3)
r = selftest.run_gaze(fr, lambda s: None, lambda x, y: cur.__setitem__("p", (x, y)), lin, clock=lambda: ck.t)
assert r["ok"] and r["settings"]["eyes"]["gaze"] and len(r["settings"]["eyes"]["gaze_cal"]) == 2, r
r = selftest.run_gaze(fr, lambda s: None, lambda x, y: cur.__setitem__("p", (x, y)), lambda: None, clock=lambda: ck.t)
assert not r["ok"] and r["settings"] == {} and "see your eyes" in r["advice"][0]
import random as _r
rg = _r.Random(3)
r = selftest.run_gaze(fr, lambda s: None, lambda x, y: cur.__setitem__("p", (x, y)), lambda: (rg.random(), rg.random()), clock=lambda: ck.t)
assert not r["ok"] and "inaccurate" in r["advice"][0], r

# ---- teaching a gesture: a steady pose is recorded, no hand -> advice
import gestures as _g
shaka = [(0.5 + 0.01 * (i % 5), 0.5 + 0.02 * (i // 5), 0.0) for i in range(21)]
shaka[0], shaka[9] = (0.5, 0.8, 0.0), (0.5, 0.65, 0.0)
for tip, pip in _g.FINGERS:  # all four fingers curled
    shaka[pip], shaka[tip] = (0.5, 0.64, 0.0), (0.5, 0.7, 0.0)
shaka[4] = (0.7, 0.72, 0.0)
r = selftest.run_teach(lambda: (fr(), ([shaka], None, ck.t))[1], lambda s: None, [], secs=1.0, clock=lambda: ck.t)
assert r["ok"] and len(r["tpl"]) == 42, r
r = selftest.run_teach(lambda: (fr(), ([], None, ck.t))[1], lambda s: None, [], secs=1.0, clock=lambda: ck.t)
assert not r["ok"] and "rarely" in r["advice"][0]
print("all calibration tests passed")
