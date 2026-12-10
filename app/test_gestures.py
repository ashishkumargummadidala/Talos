import math
"""Run: python test_gestures.py   (synthetic hands and eyes, no camera)"""
import copy

import core
import gestures as g

CFG = copy.deepcopy(core.CONFIG_DEFAULTS["hand"])
ECFG = {**copy.deepcopy(core.CONFIG_DEFAULTS["eyes"]), "long": "scroll_down", "double": "scroll_up"}  # the shipped defaults are "none"


def hand(up=(True, False, False, False), pinch=False, mid_pinch=False, ox=0.0, oy=0.0, near=False):
    """A fake hand. up = [index, middle, ring, pinky] extended. Wrist (0.5,0.8)+offset, middle MCP 0.15 above it."""
    lm = [(0.5 + ox, 0.8 + oy)] * 21
    lm = list(lm)
    for i, x in enumerate((0.45, 0.50, 0.55, 0.60)):
        base = 5 + 4 * i
        ext = up[i]
        lm[base] = (x + ox, 0.66 + oy)
        lm[base + 1] = (x + ox, 0.58 + oy)  # pip
        lm[base + 2] = (x + ox, 0.52 + oy if ext else 0.64 + oy)
        lm[base + 3] = (x + ox, 0.45 + oy if ext else 0.69 + oy)  # tip
    lm[9] = (0.50 + ox, 0.65 + oy)
    ix = lm[8]
    lm[4] = (ix[0] + 0.005, ix[1] + 0.005) if pinch else (0.36 + ox, 0.62 + oy)
    if mid_pinch:
        lm[4] = (lm[12][0] + 0.005, lm[12][1] + 0.005)
    return lm


def run(ctrl, frames, t0=0.0, fps=30):
    """frames: list of hand-lists; returns all events with timestamps."""
    out, t = [], t0
    for hs in frames:
        for e in ctrl.update(hs, t):
            out.append((round(t, 3), e))
        t += 1 / fps
    return out, t


ops = lambda evs: [e["op"] for _, e in evs]

# ---- pose classification
assert g.pose(hand((True, True, True, True))) == "palm"
assert g.pose(hand((False,) * 4)) == "fist"
assert g.pose(hand()) == "point"
assert g.pose(hand((True, True, False, False))) == "two"
assert g.pose(hand((False, True, False, False))) == "other"
assert g.pinch_ratio(hand(pinch=True)) < 0.1 and g.pinch_ratio(hand()) > 0.8

# ---- pinch ratio is distance independent: a hand half the size gives the same number
small = [(0.5 + (x - 0.5) / 2, 0.8 + (y - 0.8) / 2) for x, y in hand()]
assert abs(g.pinch_ratio(small) - g.pinch_ratio(hand())) < 1e-6

# ---- cursor moves with the index tip and stays inside 0..1
c = g.HandController(CFG)
ev, _ = run(c, [[hand()]] * 10)
mv = [e for _, e in ev if e["op"] == "move"]
assert mv and all(0 <= e["x"] <= 1 and 0 <= e["y"] <= 1 for e in mv)
c = g.HandController(CFG)
ev, _ = run(c, [[hand(ox=-0.3)]] * 10)  # far off to the left edge of the region -> clamped, not negative
assert all(e["x"] >= 0 for _, e in ev if e["op"] == "move")
# moving the hand right moves the cursor right (mirrored frame already)
c = g.HandController(CFG)
ev, _ = run(c, [[hand(ox=0.0 + i * 0.01)] for i in range(30)])
xs = [e["x"] for _, e in ev if e["op"] == "move"]
assert xs[-1] > xs[0] + 0.1 and xs == sorted(xs)

# ---- quick pinch = ONE click, and the cursor did not slide while pinching
c = g.HandController(CFG)
fr = [[hand()]] * 8 + [[hand(pinch=True)]] * 5 + [[hand()]] * 6
ev, _ = run(c, fr)
assert ops(ev).count("click") == 1 and "down" not in ops(ev)
moves_at_pinch = [e for t, e in ev if e["op"] == "move" and 0.24 <= t < 0.43]
assert not moves_at_pinch, "cursor must be frozen during the tap"

# ---- hold the pinch and move = drag (down, moves, up), no click
c = g.HandController(CFG)
fr = [[hand()]] * 8 + [[hand(pinch=True, ox=0.0 + i * 0.01)] for i in range(25)] + [[hand(ox=0.25)]] * 6
ev, _ = run(c, fr)
o = ops(ev)
assert "click" not in o and o.count("down") == 1 and o.count("up") == 1 and o.index("down") < o.index("up")
d0 = o.index("down")
assert any(x == "move" for x in o[d0:o.index("up")])

# ---- thumb+middle = one right click
c = g.HandController(CFG)
fr = [[hand((True, True, False, False))]] * 6  # two fingers... but thumb on middle is a pinch of the middle finger
fr = [[hand((True, True, False, False), mid_pinch=True)]] * 6
c2 = g.HandController(CFG)
# "two" pose means scroll; right-click must come from a point-like pose with middle slightly bent -> use 'other'
fr = [[hand((False, True, False, False), mid_pinch=True)]] * 8
ev, _ = run(c2, fr)
assert ops(ev).count("right_click") == 1

# ---- scroll: two fingers, hand up = scroll up, hand down = scroll down, resting = nothing
c = g.HandController(CFG)
ev, _ = run(c, [[hand((True, True, False, False))]] * 15)
assert "scroll" not in ops(ev)
ev, _ = run(c, [[hand((True, True, False, False), oy=-0.15)]] * 30, t0=2.0)
sc = [e["amount"] for _, e in ev if e["op"] == "scroll"]
assert sc and all(a > 0 for a in sc) and sum(sc) >= 5
c = g.HandController(CFG)
run(c, [[hand((True, True, False, False))]] * 10)
ev, _ = run(c, [[hand((True, True, False, False), oy=0.12)]] * 30, t0=1.0)
assert all(e["amount"] < 0 for _, e in ev if e["op"] == "scroll") and "scroll" in ops(ev)

# ---- two-hand zoom: spread = in, squeeze = out
def two(gap):
    a = hand(pinch=True, ox=-gap / 2)
    b = hand(pinch=True, ox=gap / 2)
    return [a, b]
c = g.HandController(CFG)
ev, _ = run(c, [two(0.2)] * 5 + [two(0.2 + i * 0.02) for i in range(1, 16)])
z = [e["steps"] for _, e in ev if e["op"] == "zoom"]
assert z and all(s == 1 for s in z) and len(z) >= 5
ev, _ = run(c, [two(0.5 - i * 0.02) for i in range(1, 16)], t0=3.0)
z = [e["steps"] for _, e in ev if e["op"] == "zoom"]
assert z and all(s == -1 for s in z)
assert "click" not in ops(ev), "releasing a zoom must not click"

# ---- open palm 1 s pauses; paused = no cursor events; again = resume
c = g.HandController(CFG)
palm = hand((True, True, True, True))
ev, t = run(c, [[palm]] * 36)
assert [e["paused"] for _, e in ev if e["op"] == "pause"] == [True]
ev, t = run(c, [[hand()]] * 10, t0=t)
assert ops(ev) == [] and c.paused
ev, t = run(c, [[palm]] * 5, t0=t)  # leave the palm up less than a second: no toggle yet
ev2, t = run(c, [[palm]] * 36, t0=t)
assert [e["paused"] for _, e in ev2 if e["op"] == "pause"] == [False]
assert not c.paused
# a quick palm flash (0.3 s) must NOT pause
c = g.HandController(CFG)
ev, _ = run(c, [[hand()]] * 5 + [[palm]] * 9 + [[hand()]] * 5)
assert "pause" not in ops(ev)

# ---- losing the hand mid-drag releases the button
c = g.HandController(CFG)
fr = [[hand()]] * 5 + [[hand(pinch=True)]] * 15 + [[]] * 15
ev, _ = run(c, fr)
assert ops(ev).count("down") == 1 and ops(ev).count("up") == 1

# ---- One-Euro filter: kills jitter, follows a real move
f = g.OneEuro()
import random
random.seed(1)
vals = [f(0.5 + random.uniform(-0.004, 0.004), i / 30) for i in range(60)]
assert max(vals[20:]) - min(vals[20:]) < 0.006
f = g.OneEuro()
for i in range(30):
    v = f(i / 30, i / 30)
assert abs(v - 29 / 30) < 0.08

# ---- EAR + blinks
open_eye = [(0, 0), (0.3, -0.15), (0.7, -0.15), (1, 0), (0.7, 0.15), (0.3, 0.15)]
shut_eye = [(0, 0), (0.3, -0.03), (0.7, -0.03), (1, 0), (0.7, 0.03), (0.3, 0.03)]
assert 0.25 < g.ear(open_eye) < 0.35 and g.ear(shut_eye) < 0.1


def eyes(seq, fps=30):
    """seq: list of (is_closed, seconds)."""
    e = g.EyeController(ECFG)
    out, t = [], 0.0
    for _ in range(25):
        e.update(0.30, t)
        t += 1 / fps
    for closed, secs in seq:
        for _ in range(round(secs * fps)):
            r = e.update(0.06 if closed else 0.30, t)
            if r:
                out.append(r)
            t += 1 / fps
    e.update(0.30, t)
    return out


assert eyes([(True, 0.12), (False, 1.0)]) == []  # ordinary blink: nothing
assert eyes([(True, 0.5), (False, 1.0)]) == ["long"]
assert eyes([(True, 0.12), (False, 0.2), (True, 0.12), (False, 1.0)]) == ["double"]
assert eyes([(True, 0.12), (False, 0.9), (True, 0.12), (False, 1.0)]) == []  # too far apart
assert eyes([(True, 3.0), (False, 1.0)]) == []  # eyes shut for a long rest
assert eyes([(True, 0.5), (False, 0.4), (True, 0.5), (False, 1.0)]) == ["long", "long"]
assert g.eye_event("long", ECFG) == {"op": "scroll", "amount": -5} and g.eye_event("double", ECFG)["amount"] == 5
assert g.eye_event("long", {"long": "none"}) is None
# baseline adapts: a person whose open EAR is 0.22 still works
e = g.EyeController(ECFG)
t = 0.0
for _ in range(25):
    e.update(0.22, t); t += 0.033
r = []
for v, n in ((0.05, 15), (0.22, 30)):
    for _ in range(n):
        r.append(e.update(v, t)); t += 0.033
assert "long" in r

# ---- custom gestures: open-hand swipes and ring / pinky pinches run the action you mapped
CU = {**CFG, "custom": {**copy.deepcopy(core.CONFIG_DEFAULTS["custom"]), "swipe_left": "back", "swipe_right": "forward", "ring_pinch": "double_click"}}
palm = hand((True, True, True, True))
nm = lambda ev: [o for o in ops(ev) if o != "move"]
def sw(dx, dy=0.0, n=12):
    return [[hand((True, True, True, True), ox=dx * i / (n - 1), oy=dy * i / (n - 1))] for i in range(n)]
for dx, dy, want in ((-0.4, 0, "alt+left"), (0.4, 0, "alt+right")):
    c = g.HandController(CU)
    ev, _ = run(c, sw(dx, dy))
    assert [e["arg"] for _, e in ev if e["op"] == "key"] == [want], (dx, ev)
c = g.HandController({**CU, "custom": {**CU["custom"], "swipe_up": "click"}})
ev, _ = run(c, sw(0, -0.4))
assert nm(ev) == ["click"], ev
c = g.HandController(CU)
ev, _ = run(c, sw(0, -0.4))
assert nm(ev) == [], "swipe_up is 'none' by default"
c = g.HandController(CU)
ev, _ = run(c, sw(0.12))  # a short wave is not a swipe
assert nm(ev) == []
c = g.HandController(CU)
ev, _ = run(c, sw(0.4, 0.35))  # diagonal: ambiguous, ignored
assert nm(ev) == []
c = g.HandController(CU)
ev, _ = run(c, sw(-0.4) + sw(-0.4))  # cooldown: one swipe, not two
assert [e["op"] for _, e in ev].count("key") == 1
c = g.HandController(CU)
c.paused = True
ev, _ = run(c, sw(-0.4))
assert nm(ev) == [], "paused: no swipes"

def ring(on):
    lm = hand((False, False, False, False))
    lm[16] = (0.72, 0.69)  # ring tip out to the side, clear of the middle finger
    if on:
        lm[4] = (lm[16][0] + 0.005, lm[16][1] + 0.005)
    return lm
c = g.HandController(CU)
ev, _ = run(c, [[ring(False)]] * 5 + [[ring(True)]] * 10 + [[ring(False)]] * 5 + [[ring(True)]] * 5)
assert ops(ev).count("double_click") == 2 and "click" not in ops(ev), ops(ev)
print("custom gesture tests passed")

# ---- pointing straight at the camera: the finger is foreshortened in 2D but its joints line up in depth
def toward_camera():
    lm = [(0.5, 0.7, 0.0)] * 21
    lm = list(lm)
    lm[0], lm[9] = (0.5, 0.8, 0.0), (0.5, 0.65, 0.0)
    lm[5], lm[6], lm[7], lm[8] = (0.45, 0.66, 0.0), (0.45, 0.64, -0.02), (0.45, 0.635, -0.05), (0.45, 0.63, -0.09)
    for tip, x in ((12, 0.5), (16, 0.55), (20, 0.6)):
        lm[tip - 3], lm[tip - 2], lm[tip - 1], lm[tip] = (x, 0.66, 0.0), (x, 0.64, 0.0), (x, 0.68, 0.0), (x, 0.70, 0.0)
    lm[4] = (0.55, 0.72, 0.0)
    return lm
tc = toward_camera()
assert g.pose([p[:2] for p in tc]) == "fist", "without depth the pointing finger is invisible (the old behaviour)"
assert g.pose(tc) == "point", g.pose(tc)

# ---- taught gestures: record a pose, get its action when you hold it, wherever and however big/rotated the hand is
def rot(lm, a, k, dx):
    c, s_ = math.cos(a), math.sin(a)
    return [(0.5 + k * ((x - 0.5) * c - (y - 0.5) * s_) + dx, 0.5 + k * ((x - 0.5) * s_ + (y - 0.5) * c)) for x, y in lm]
shaka = hand((False, False, False, True))
rng = random.Random(1)
frames = [[(x + rng.uniform(-.002, .002), y + rng.uniform(-.002, .002)) for x, y in shaka] for _ in range(30)]
tpl, tol = g.teach(frames)
assert 0.10 <= tol <= 0.22 and len(tpl) == 42
for bad, why in ((frames[:5], "rarely"), ([palm] * 30, "already used")):
    try:
        g.teach(bad)
        assert False, why
    except ValueError:
        pass
try:
    g.teach(frames, [{"name": "rock", "tpl": tpl}])
    assert False
except ValueError as e:
    assert "rock" in str(e)
TG = {**CU, "gestures": [{"name": "shaka", "action": "show_desktop", "tpl": tpl, "tol": tol}]}
def hold(c, lm, n=25):
    ev, _ = run(c, [[lm]] * n)
    return ev
c = g.HandController(TG)
ev = hold(c, rot(shaka, 0.3, 0.8, 0.05))  # rotated, smaller, shifted
assert [e["arg"] for _, e in ev if e["op"] == "key"] == ["win+d"], ev
assert "move" not in ops(ev)[3:], "no cursor movement while making your gesture"
assert [e["op"] for _, e in ev].count("key") == 1, "once per hold"
c = g.HandController(TG)
assert "key" not in ops(hold(c, hand((False, False, True, True)))), "a different pose does nothing"
c = g.HandController(TG)
assert "key" not in ops(hold(c, shaka, 8)), "must be held a moment"

# ---- gaze: iris position -> cursor after a calibration fit
eyeL = ((0.30, 0.40), (0.40, 0.40), (0.35, 0.38), (0.35, 0.42))
mk = lambda fx, fy: [(*eyeL[:4], (0.30 + 0.10 * fx, 0.38 + 0.04 * fy)), (*[(x + 0.2, y) for x, y in eyeL[:4]], (0.50 + 0.10 * fx, 0.38 + 0.04 * fy))]
gf = g.gaze_feature(mk(0.5, 0.5))
assert abs(gf[0] - 0.5) < 1e-6 and abs(gf[1] - 0.5) < 1e-6 and g.gaze_feature([((0, 0), (0, 0), (0, 0), (0, 0), (0, 0))]) is None
pts = [(fx, fy, 0.1 + 0.8 * fx, 0.05 + 0.9 * fy) for fx in (0.2, 0.5, 0.8) for fy in (0.3, 0.5, 0.7)]
coef, err = g.fit_gaze(pts)
assert err < 1e-6 and abs(coef[0][0] - 0.8) < 1e-6
gc = g.GazeController({"gaze": True, "gaze_cal": coef})
m = gc.update((0.5, 0.5), 0.0)
assert m["op"] == "move" and abs(m["x"] - 0.5) < 1e-6 and abs(m["y"] - 0.5) < 1e-6
assert gc.update((0.5, 0.5), 0.03) is None, "tiny movements are ignored"
assert g.GazeController({"gaze": False, "gaze_cal": coef}).update((0.5, 0.5), 0.0) is None
assert g.GazeController({"gaze": True, "gaze_cal": None}).update((0.5, 0.5), 0.0) is None
print("hand pose / taught gesture / gaze tests passed")
print("all gesture tests passed")

assert set(core.CONFIG_DEFAULTS["custom"].values()) == {"none"} and core.CONFIG_DEFAULTS["eyes"]["long"] == "none", "gestures and blinks are opt-in"
