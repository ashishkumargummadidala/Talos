"""Mouse circle and hover detection from (time, x, y) samples. Pure logic, no OS calls: unit tested (test_mouse.py).

Only used while Talos is waiting for you to point at something (after "what is this?"), and only with the screen permission.
Positions are kept in memory for a few seconds and never written anywhere.
"""
import math
from collections import deque


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _circle(pts, min_r, max_r):
    """(cx, cy, r) if pts go round once, tidily; else None. pts: [(t, x, y)]"""
    n = len(pts)
    if n < 12:
        return None
    cx, cy = sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n
    ang = [math.atan2(p[2] - cy, p[1] - cx) for p in pts]
    rad = [math.hypot(p[1] - cx, p[2] - cy) for p in pts]
    steps = [_wrap(b - a) for a, b in zip(ang, ang[1:])]
    sweep, r = sum(steps), sum(rad) / n
    if max(abs(d) for d in steps) > 1.3:  # real circles advance smoothly; a big jump about the centre is a zig-zag
        return None
    if abs(sweep) < 2 * math.pi * 0.85 or not min_r <= r <= max_r:
        return None
    if math.sqrt(sum((x - r) ** 2 for x in rad) / n) / r > 0.35:  # not round: a zig-zag or an oval stretched far
        return None
    return cx, cy, r


class MouseWatch:
    def __init__(self, window=4.0, min_r=30, max_r=500, dwell_s=1.2, dwell_px=14, cooldown=1.5):
        self.window, self.min_r, self.max_r = window, min_r, max_r
        self.dwell_s, self.dwell_px, self.cooldown = dwell_s, dwell_px, cooldown
        self.reset()

    def reset(self):
        self.pts, self.anchor, self.fired, self.quiet_until = deque(), None, False, 0.0

    @property
    def progress(self):
        """0..1: how far the mouse is into a hover (for the HUD's filling ring)."""
        return 0.0 if self.anchor is None or self.fired else min(1.0, (self.last_t - self.anchor[2]) / self.dwell_s)

    def update(self, t, x, y):
        """Feed one sample. -> None | ("circle", cx, cy, r) | ("dwell", x, y)"""
        self.last_t = t
        if t < self.quiet_until:
            return None
        self.pts.append((t, x, y))
        while self.pts and t - self.pts[0][0] > self.window:
            self.pts.popleft()
        if self.anchor is None or math.hypot(x - self.anchor[0], y - self.anchor[1]) > self.dwell_px:
            self.anchor, self.fired = (x, y, t), False
        elif not self.fired and t - self.anchor[2] >= self.dwell_s:
            self.fired = True
            return "dwell", self.anchor[0], self.anchor[1]
        pts = list(self.pts)
        for start in (0, len(pts) // 4, len(pts) // 2):  # the first part of the window may be the approach, not the circle
            c = _circle(pts[start:], self.min_r, self.max_r)
            if c:
                self.pts.clear()
                self.quiet_until = t + self.cooldown
                return ("circle", *c)
        return None


def region_for(ev, screen_w, screen_h, scale=1.0, pad=30, min_side=240, dwell_box=(420, 320)):
    """Screenshot box (left, top, right, bottom) in physical pixels for a circle or hover event.
    Event coordinates are logical (Qt) pixels; scale = physical / logical."""
    if ev[0] == "circle":
        _, cx, cy, r = ev
        half_w = half_h = max(r + pad, min_side / 2)
    else:
        _, cx, cy = ev
        half_w, half_h = dwell_box[0] / 2, dwell_box[1] / 2
    l, t, r_, b = (cx - half_w) * scale, (cy - half_h) * scale, (cx + half_w) * scale, (cy + half_h) * scale
    W, H = screen_w * scale, screen_h * scale
    l, t, r_, b = max(0, l), max(0, t), min(W, r_), min(H, b)
    return int(l), int(t), int(r_), int(b)
