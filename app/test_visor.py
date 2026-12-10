"""Run: python test_visor.py   Layout sanity for the HUD scene on common screen shapes (no GUI)."""
import math

import visor

ARITY = {"scrim": 2, "rect": 11, "line": 9, "circle": 9, "disc": 6, "glow": 6, "plate": 6, "ellipse": 9, "arc": 9, "poly": 6, "text": 10}
LONG = "This is a long answer from the screen reader that should wrap onto several lines inside the card and never run off its edge. " * 2

for W, H in ((1920, 1080), (2560, 1080), (1440, 1080), (1920, 1200)):
    for mode in ("overlay", "voice"):
        v = visor.Visor(W, H, mode)
        v.d.update(summary=LONG, window="WINDOW: " + "A VERY LONG WINDOW TITLE " * 5, dictation="word " * 80, mail=12, screen_on=True,
                   prompt="a very long thing the user said " * 6, clock="08:00:00",
                   log=[("YOU", "08:00:00", "hello " * 40, "EN")] * 6, chips=['"one"', '"two"'])
        for st in ("listening", "thinking", "speaking", "scanning"):
            v.set_state(st)
            v.tick(0.05, 0.9)
            for p in v.primitives():
                assert len(p) == ARITY[p[0]], p
                nums = [x for x in p[1:] if isinstance(x, (int, float))]
                assert all(math.isfinite(x) for x in nums), p
                if p[0] == "rect":
                    _, x, y, w, h, *_ = p
                    assert x >= -1 and y >= -1 and x + w <= W + 1 and y + h <= H + 1, (W, H, mode, p)
                if p[0] == "text":
                    _, x, y, s, size, col, a, font, anc, sp = p
                    wd = v.measure(s, size, font, sp)
                    x0 = x - (wd / 2 if anc == "c" else wd if anc == "r" else 0)
                    assert -1 <= x0 and x0 + wd <= W + 1 and 0 <= y <= H, (W, H, mode, s[:30], x0, wd)
        if mode == "voice":
            assert v.hits and all(0 <= x and x + w <= W and 0 <= y and y + h <= H for x, y, w, h, _ in v.hits)
            assert {a for *_, a in v.hits} == {"clear", "repeat", "mic", "screen", "mail"}

# the orb never overlaps the result card on any shape
for W in (1920, 2560, 1440):
    v = visor.Visor(W, 1080, "overlay")
    v.d["summary"] = "x"
    cards = [p for p in v.primitives() if p[0] == "rect" and p[5] == 10 and p[4] > 150]
    assert cards and 0.2943 * W + 140 < cards[0][1], (W, cards[0][1])

# wake: shockwave rings appear, then end
v = visor.Visor(1920, 1080, "overlay")
v.set_state("wake")
v.tick(0.2)
ring = lambda: [p for p in v.primitives() if p[0] == "circle" and p[3] > 120]
assert ring() and v.appear < 1
for _ in range(40):
    v.tick(0.05)
assert v.burst is None and v.appear == 1.0
# fake numbers must not creep back in
src = open("visor.py").read()
for bad in ("NLU", "SNR", "99%"):
    assert bad not in src, bad
print("all visor tests passed")
