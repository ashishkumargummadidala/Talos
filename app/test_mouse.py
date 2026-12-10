"""Run: python test_mouse.py"""
import math
import random

import mousewatch as mw

random.seed(3)


def feed(w, pts, t0=0.0, dt=1 / 30):
    out = []
    for i, (x, y) in enumerate(pts):
        r = w.update(t0 + i * dt, x, y)
        if r:
            out.append((i, r))
    return out


def circle(cx, cy, r, turns=1.1, n=45, wobble=4, cw=True):
    return [(cx + (r + random.uniform(-wobble, wobble)) * math.cos((1 if cw else -1) * 2 * math.pi * turns * i / n),
             cy + (r + random.uniform(-wobble, wobble)) * math.sin((1 if cw else -1) * 2 * math.pi * turns * i / n)) for i in range(n)]


# a hand-drawn circle (either direction), after an approach from elsewhere, is found once, near the right place
for cw in (True, False):
    w = mw.MouseWatch()
    approach = [(100 + i * 8, 700 - i * 8) for i in range(15)]
    ev = feed(w, approach + circle(800, 400, 90, cw=cw))
    assert len(ev) == 1 and ev[0][1][0] == "circle", ev
    _, cx, cy, r = ev[0][1]
    assert abs(cx - 800) < 40 and abs(cy - 400) < 40 and 60 < r < 130, (cx, cy, r)

# half a circle, a straight sweep, a zig-zag and a tiny jitter are not circles
for pts in (circle(500, 400, 90, turns=0.5), [(100 + i * 12, 300) for i in range(60)],
            [(300 + (i % 2) * 120, 300 + i * 4) for i in range(60)], circle(500, 400, 5, turns=3)):
    assert not [e for e in feed(mw.MouseWatch(), pts) if e[1][0] == "circle"], "false circle"

# hover: fires once after the dwell time, not before; moving away re-arms it
w = mw.MouseWatch(dwell_s=1.0)
ev = feed(w, [(600 + random.uniform(-3, 3), 300 + random.uniform(-3, 3)) for _ in range(75)])
assert len(ev) == 1 and ev[0][1][0] == "dwell" and 28 <= ev[0][0] <= 32, ev  # ~1.0 s at 30 fps
assert abs(ev[0][1][1] - 600) < 5
t = 75 / 30
assert w.update(t, 900, 700) is None and w.progress < 0.1
ev2 = feed(w, [(900, 700)] * 40, t0=t)
assert len(ev2) == 1 and ev2[0][1][0] == "dwell"
w2 = mw.MouseWatch(dwell_s=1.0)
feed(w2, [(10, 10)] * 15)
assert 0.4 < w2.progress < 0.6, w2.progress

# after a circle it stays quiet for the cooldown, so one circle can't trigger twice
w = mw.MouseWatch()
ev = feed(w, circle(800, 400, 90, turns=2.3, n=100))
assert len([e for e in ev if e[1][0] == "circle"]) == 1

# screenshot regions: logical -> physical pixels, clamped to the screen
l, t_, r, b = mw.region_for(("circle", 800, 400, 90), 1920, 1080)
assert (l, t_, r, b) == (680, 280, 920, 520), (l, t_, r, b)  # r+pad=120 each side
assert mw.region_for(("dwell", 10, 10), 1920, 1080) == (0, 0, 220, 170)
assert mw.region_for(("dwell", 1915, 1075), 1920, 1080)[2:] == (1920, 1080)
l, t_, r, b = mw.region_for(("dwell", 500, 500), 1536, 864, scale=1.25)
assert (l, t_, r, b) == (362, 425, 887, 825), (l, t_, r, b)  # 420x320 logical box around (625,625) physical
big = mw.region_for(("circle", 100, 100, 9000), 1920, 1080)
assert big == (0, 0, 1920, 1080)
print("all mouse tests passed")
