"""Talos visor HUD, built from the Stitch export (screens: "Desktop Overlay" and "Voice Interaction").

Pure scene generator, no GUI and no OS calls. ui.py draws the primitives with Qt, preview_visor.py with PIL.
Layout is designed on 1920x1080; horizontal positions are fractions of the width so other screen shapes still fit.

Primitives (col = (r, g, b), a = alpha 0..1, deg clockwise from +x):
  ("scrim", a)                                 dark tint over the whole screen
  ("rect", x, y, w, h, r, fill, fa, stroke, sa, sw)
  ("line", x1, y1, x2, y2, col, a, w, dash)    dash = None or (on, off)
  ("circle", cx, cy, r, col, a, w, dash, rot)  stroked circle; dash lengths in px along the circumference
  ("disc", cx, cy, r, col, a)
  ("glow", cx, cy, r, col, a)                  radial falloff, strongest at the centre
  ("plate", cx, cy, r, col, a)                 dark backing disc: alpha a at the centre, 0.8a at 73% of r, 0 at r
  ("ellipse", cx, cy, rx, ry, rot, col, a, w)
  ("arc", cx, cy, r, deg0, span, col, a, w)
  ("poly", pts, col, a, w, fill_a)
  ("text", x, y, s, size, col, a, font, anchor, spacing)   font: sans | mono | label ; anchor: l | c | r ; y = vertical middle
"""
import math

C = dict(primary=(195, 245, 255), cyan=(0, 229, 255), amber=(255, 189, 88), hud_amber=(255, 176, 32), ok=(46, 229, 157),
         alert=(255, 59, 92), bg=(14, 20, 27), dim=(8, 15, 22), low=(22, 28, 35), mid=(26, 32, 40), high=(36, 42, 50),
         outline=(132, 147, 150), variant=(59, 73, 76), text=(221, 227, 237), onvar=(186, 201, 204),
         onprimary=(0, 54, 61), violet=(167, 139, 250))
STATE = {  # ring/mesh colour, node colour, sweep colour (the Stitch stateConfig, plus "scanning")
    "listening": (C["cyan"], C["primary"], C["amber"]), "thinking": (C["violet"], (221, 214, 254), C["amber"]),
    "speaking": (C["amber"], (255, 238, 220), (255, 255, 255)), "scanning": (C["cyan"], C["primary"], C["amber"])}
PILL = {"listening": "listening...", "thinking": "thinking...", "speaking": "speaking...", "scanning": "scanning..."}
SPEED = {"listening": 1.0, "thinking": 3.0, "speaking": 1.6, "scanning": 4.0}
LOCK = {"listening": "LISTENING", "thinking": "PROCESSING", "speaking": "SPEAKING", "scanning": "SCANNING"}
NODES = [(92, 84, 2.2), (124, 74, 2.5), (154, 90, 2.2), (74, 116, 2.2), (112, 110, 2.8), (142, 112, 2.6), (166, 120, 2.2),
         (94, 148, 2.4), (126, 142, 2.8), (156, 146, 2.3), (122, 168, 2.4)]
EDGES = [(0, 1), (1, 2), (0, 4), (1, 4), (1, 5), (2, 5), (3, 0), (3, 4), (4, 5), (5, 6), (2, 6), (3, 7), (4, 7), (4, 8),
         (5, 8), (5, 9), (6, 9), (7, 8), (8, 9), (7, 10), (8, 10), (9, 10)]
HINT = 'SAY "WHAT IS ON MY SCREEN"  /  "WHAT IS THIS" AND POINT OR CIRCLE IT'


def _icon(name, x, y, s, col, a):
    """Tiny stand-ins for Material Symbols (x, y = centre, s = size)."""
    o, k = [], s / 24
    if name == "mic":
        o += [("rect", x - 3.5 * k, y - 10 * k, 7 * k, 12 * k, 3.5 * k, col, 0, col, a, 1.6),
              ("arc", x, y - 1 * k, 7.5 * k, 0, 180, col, a, 1.6), ("line", x, y + 6.5 * k, x, y + 10 * k, col, a, 1.6, None)]
    elif name == "eye":
        o += [("ellipse", x, y, 10 * k, 5.5 * k, 0, col, a, 1.6), ("circle", x, y, 2.6 * k, col, a, 1.6, None, 0)]
    elif name == "mail":
        o += [("rect", x - 10 * k, y - 7 * k, 20 * k, 14 * k, 2 * k, col, 0, col, a, 1.6),
              ("poly", [(x - 10 * k, y - 6 * k), (x, y + 2 * k), (x + 10 * k, y - 6 * k)], col, a, 1.6, 0)]
    elif name == "sub":
        o += [("rect", x - 10 * k, y - 7 * k, 20 * k, 14 * k, 2 * k, col, 0, col, a, 1.6),
              ("line", x - 6 * k, y - 1 * k, x + 2 * k, y - 1 * k, col, a, 1.6, None),
              ("line", x - 6 * k, y + 3 * k, x + 6 * k, y + 3 * k, col, a, 1.6, None)]
    elif name == "eq":
        for i, h in enumerate((5, 11, 16, 9, 6)):
            o.append(("line", x + (i - 2) * 4.4 * k, y - h / 2 * k, x + (i - 2) * 4.4 * k, y + h / 2 * k, col, a, 1.8, None))
    return o


def wrap(s, width_px, size, measure):
    out, cur = [], ""
    for w in s.split():
        t = (cur + " " + w).strip()
        if cur and measure(t, size, "sans", 0) > width_px:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + ([cur] if cur else [])


class Visor:
    """mode: "overlay" (full-screen, click-through, over your desktop) or "voice" (opaque log screen, clickable).
    measure(text, size, font, spacing) -> pixel width; ui.py passes real Qt metrics, the default is an estimate."""

    def __init__(self, w=1920, h=1080, mode="overlay", measure=None):
        self.w, self.h, self.mode = w, h, mode
        self.measure = measure or (lambda s, size, font="sans", sp=0: len(s) * (size * {"sans": 0.56, "mono": 0.6, "label": 0.64}[font] + sp))
        self.state, self.t, self.level, self.appear, self.burst = "listening", 0.0, 0.0, 1.0, None
        self.scrim = 0.4  # how much the desktop is dimmed; config hud.scrim
        self.hits = []  # voice mode only: (x, y, w, h, action) for the clickable buttons
        self.d = dict(clock="00:00:00", mail=0, prompt="", lock=None, window="", summary="", dictation="", cursor=None, screen_on=False,
                      mic_on=True, log=[], chips=[], session="SESSION // HANDS-FREE CONTINUOUS", audio="", inp="--", lat="--",
                      pill=None, reticle=None, trail=[], dwell=0.0, scan=None, hint="", cursor_y=0, screen_h=h)

    def set_state(self, s):
        if s == "wake":  # activation: orb pops in with expanding rings
            self.burst, self.appear, s = 0.0, 0.0, "listening"
        if s in STATE:
            self.state = s

    def tick(self, dt, level=0.0):
        self.t += dt
        self.level += (level - self.level) * (1 - math.exp(-(18 if level > self.level else 6) * dt))
        self.appear = min(1.0, self.appear + dt / 0.35)
        if self.burst is not None:
            self.burst += dt
            if self.burst > 1.0:
                self.burst = None

    # ---------------------------------------------------------------- orb
    def orb(self, cx, cy, size):
        ring, node, sweep = STATE[self.state]
        k, t, lv, sp = size / 240, self.t, self.level, SPEED[self.state]
        rev = self.mode == "voice"
        o = [("plate", cx, cy, 144 * size / 240 * 1.33, C["dim"], 0.9 * self.appear)]  # CSS: radial .88 -> .55 at 55% -> 0 at 75%
        P = lambda x, y: (cx + (x - 120) * k, cy + (y - 120) * k)
        o.append(("circle", cx, cy, 108 * k, ring, 0.35, 1, (36 * k, 22 * k), t * sp * 15))
        if self.mode == "voice":
            o.append(("circle", cx, cy, 112 * k, C["variant"], 1, 1, (10 * k, 8 * k), 0))
        o.append(("circle", cx, cy, 96 * k, C["amber"], 0.55, 1.5, (24 * k, 42 * k), -t * sp * 20 if rev else t * sp * 15))
        for i in range(24):  # radial equaliser ticks: length follows the live mic level
            a = math.radians(i * 15 - 90)
            wob = 0.5 + 0.5 * math.sin(t * 3 * sp + i * 1.7)
            out = 88 + 3 + 13 * lv * wob + (2 * wob if self.state != "listening" else 0)
            o.append(("line", cx + 76 * k * math.cos(a), cy + 76 * k * math.sin(a), cx + out * k * math.cos(a),
                      cy + out * k * math.sin(a), ring, 0.85, 1.5, None))
        o.append(("disc", cx, cy, 64 * k, ring, 0.10 + 0.08 * lv))
        o.append(("circle", cx, cy, 64 * k, ring, 0.45, 1, None, 0))
        pts = [P(x + 2.2 * math.sin(t * 0.9 * sp + i), y + 2.2 * math.cos(t * 0.7 * sp + i * 1.3)) for i, (x, y, _) in enumerate(NODES)]
        for a, b in EDGES:
            o.append(("line", *pts[a], *pts[b], ring, 0.55 + 0.2 * lv, 0.9, None))
        for (x, y), (_, _, r) in zip(pts, NODES):
            o.append(("disc", x, y, r * k * (1 + 0.25 * lv), node, 1))
        o.append(("ellipse", cx, cy, 68 * k, 26 * k, -24 + 14 * math.sin(t * 0.6 * sp), sweep, 0.7, 1.2))
        if self.burst is not None:  # activation shockwaves
            for j in range(2):
                q = max(0.0, self.burst - j * 0.18) / 0.82
                if 0 < q < 1:
                    o.append(("circle", cx, cy, (70 + 330 * q) * k, ring, 0.7 * (1 - q), 2.2 * (1 - q) + 0.6, None, 0))
        return o

    # ---------------------------------------------------------------- shared pieces
    def pill(self, x, y, w, h, fill=C["dim"], fa=0.85, stroke=C["variant"], sa=1.0, r=None):
        return ("rect", x, y, w, h, h / 2 if r is None else r, fill, fa, stroke, sa, 1)

    def _w(self, s, size, font="sans", sp=0):
        return self.measure(s, size, font, sp)

    def switcher(self, cx, y, bw, o):
        sw = 3 * (bw + 4) + 12
        sx = cx - sw / 2
        o.append(self.pill(sx - 6, y - 6, sw + 12, 40, C["dim"], 0.9))
        for i, name in enumerate(("listening", "thinking", "speaking")):
            bx = sx + i * (bw + 4)
            on = name == self.state or (name == "thinking" and self.state == "scanning")
            o += [("rect", bx, y - 1, bw, 30, 15, C["primary"], 1 if on else 0, C["primary"], 0, 1),
                  ("text", bx + bw / 2, y + 14, name.upper(), 12, C["onprimary"] if on else C["onvar"], 1, "label", "c", 1)]

    def reticle(self, o):
        r = self.d["reticle"]
        if not r:
            return
        x, y, lock = r  # lock 0..1: rings close in on the target ("reticle-lock")
        e = 1 - (1 - lock) ** 3
        rad = 34 + 40 * (1 - e)
        o += [("circle", x, y, rad, C["cyan"], 0.9, 1.6, None, 0), ("circle", x, y, rad * 0.62, C["amber"], 0.8, 1.2, (8, 6), self.t * 40),
              ("disc", x, y, 2.5, C["primary"], 1)]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            o.append(("line", x + dx * (rad + 4), y + dy * (rad + 4), x + dx * (rad + 16), y + dy * (rad + 16), C["cyan"], 0.9, 1.5, None))
        o.append(("text", x, y + rad + 30, "TARGET %d,%d" % (x, y), 11, C["cyan"], 1, "mono", "c", 0.6))

    def trail(self, o):
        pts = self.d["trail"]
        for i in range(1, len(pts)):
            f = i / len(pts)
            o.append(("line", *pts[i - 1], *pts[i], C["cyan"], 0.55 * f, 1 + 1.6 * f, None))
        if self.d["dwell"] > 0.05 and self.d["cursor"]:
            x, y = self.d["cursor"]
            o.append(("arc", x, y, 26, -90, 360 * self.d["dwell"], C["amber"], 0.95, 2.5))

    def scan(self, o):
        s = self.d["scan"]
        if s is None:
            return
        y = (s % 1.0) * self.h
        for i, a in enumerate((0.9, 0.35, 0.18, 0.09)):
            o.append(("line", 0, y - i * 5, self.w, y - i * 5, C["cyan"], a, 2 if i == 0 else 5, None))
        o.append(("text", self.w / 2, 112, "SCANNING SCREEN", 13, C["cyan"], 1, "mono", "c", 3))

    # ---------------------------------------------------------------- overlay
    def overlay(self):
        W, H, d, o, ap = self.w, self.h, self.d, [], self.appear
        o.append(("scrim", self.scrim * ap))
        o.append(("rect", 16, 16, W - 32, H - 32, 20, C["cyan"], 0, C["cyan"], 0.2 * ap, 1))
        # header
        y = 46
        label, st = "TALOS OVERLAY", "ACTIVE" if d["mic_on"] else "MUTED"
        w1 = self._w(label, 12, "label", 2.2)
        o += [self.pill(24, 24, 34 + w1 + 14 + self._w(st, 11, "mono", 0.3) + 14, 44, r=6), ("disc", 44, y, 4, C["cyan"], 1),
              ("text", 58, y, label, 12, C["primary"], 1, "label", "l", 2.2), ("text", 58 + w1 + 14, y, st, 11, C["outline"], 1, "mono", "l", 0.3)]
        prompt = d["prompt"] or "Say a command, or ask what is on your screen"
        lock = d["lock"] or LOCK[self.state]
        pw = min(W * 0.5, max(480, self._w(prompt, 14) + self._w(lock, 11, "mono", 0.3) + 110))
        px = (W - pw) / 2
        o += [("rect", px, 24, pw, 44, 22, C["dim"], 0.9, C["cyan"], 0.6, 1), *_icon("mic", px + 34, y, 20, C["cyan"], 1),
              ("text", px + 58, y, self._clip(prompt, pw - 58 - 24 - self._w(lock, 11, "mono", 0.3) - 12, 14), 14, C["text"], 1, "sans", "l", 0),
              ("text", px + pw - 24, y, lock, 11, C["ok"], 1, "mono", "r", 0.3)]
        tw = 92
        o += [self.pill(W - 24 - tw, 24, tw, 44, r=6), ("text", W - 24 - tw / 2, y, d["clock"], 11, C["primary"], 1, "mono", "c", 0.3)]
        if d["mail"]:
            s = "%02d PRIORITY MAIL" % d["mail"]
            bw = self._w(s, 11, "mono", 0.6) + 40
            bx = W - 24 - tw - 8 - bw
            o += [("rect", bx, 31, bw, 30, 6, C["dim"], 0.85, C["amber"], 0.5, 1), ("disc", bx + 16, 46, 3, C["hud_amber"], 1),
                  ("text", bx + 28, 46, s, 11, C["amber"], 1, "mono", "l", 0.6)]
        if d["screen_on"]:  # privacy: always visible while Talos may look at the screen
            s = "SCREEN ACCESS ON"
            o += [("rect", 24, 76, self._w(s, 11, "mono", 0.6) + 40, 24, 6, C["dim"], 0.9, C["hud_amber"], 0.7, 1),
                  ("disc", 40, 88, 3.5, C["alert"], 1), ("text", 52, 88, s, 11, C["amber"], 1, "mono", "l", 0.6)]
        # left ruler: real cursor height
        cy = (92 + (H - 104)) / 2
        o.append(self.pill(24, cy - 100, 134, 200, r=6))
        sh = d["screen_h"]
        for i, (s, col, ln) in enumerate((("Y %04d" % sh, C["primary"], 12), ("Y %04d" % (sh * 2 // 3), C["primary"], 12),
                                          ("FOCUS %04d" % d["cursor_y"], C["amber"], 20), ("Y %04d" % (sh // 3), C["primary"], 12))):
            yy = cy - 78 + i * 46
            o += [("text", 40, yy, s, 11, col, 1, "mono", "l", 0.3),
                  ("line", 40, yy + 16, 40 + ln, yy + 16, C["amber"] if ln > 12 else C["cyan"], 1 if ln > 12 else 0.6, 1, None)]
        # orb + state
        ox, oy = 0.2943 * W, cy - 30
        o += self.orb(ox, oy, 256 * (0.85 + 0.15 * ap))
        pill = d["pill"] or PILL[self.state]
        pwid = min(300, self._w(pill, 12) + 40)
        o += [self.pill(ox - pwid / 2, oy + 110, pwid, 28, C["dim"], 0.95), ("text", ox, oy + 124, self._clip(pill, pwid - 24, 12), 12, C["text"], 1, "sans", "c", 0)]
        self.switcher(ox, oy + 170, 86, o)
        # screen-read result card + leader line
        if d["summary"]:
            x0, cw, top = 0.5063 * W, 0.3854 * W, cy - 105
            lines = wrap(d["summary"], cw - 32, 14, self._w)[:4]
            ch = 160 + 21 * len(lines)
            o += [("line", x0 - 48, cy + 6, x0 - 26, cy - 16, C["cyan"], 1, 1.5, None), ("line", x0 - 26, cy - 16, x0, cy - 16, C["cyan"], 1, 1.5, None),
                  ("disc", x0 - 48, cy + 6, 3, C["cyan"], 1),
                  ("rect", x0, top, cw, ch, 10, C["low"], 0.92, C["cyan"], 0.6, 1),
                  ("text", x0 + 16, top + 30, "SCREEN READ TARGET", 18, C["primary"], 1, "label", "l", 1.6),
                  ("text", x0 + 16, top + 52, self._clip(d["window"], cw - 80, 11), 11, C["cyan"], 1, "mono", "l", 0.3),
                  *_icon("eye", x0 + cw - 32, top + 36, 22, C["cyan"], 1)]
            for i, ln in enumerate(lines):
                o.append(("text", x0 + 16, top + 90 + i * 21, ln, 14, C["text"], 1, "sans", "l", 0))
            fy = top + 90 + 21 * len(lines) + 10
            o.append(("line", x0 + 16, fy, x0 + cw - 16, fy, C["variant"], 0.6, 1, None))
            for label, xx in (('SAY "READ ALOUD"', x0 + 16), ('SAY "DISMISS"', None)):  # the overlay is click-through, so these are voice hints
                bw = self._w(label, 12, "label", 1) + 24
                bx = xx if xx is not None else x0 + cw - 16 - bw
                o += [("rect", bx, fy + 12, bw, 32, 6, C["high"], 1, C["cyan"], 0.5, 1), ("text", bx + bw / 2, fy + 28, label, 12, C["primary"], 1, "label", "c", 1)]
        o += [("arc", W + 16, cy, 90, 150, 60, C["cyan"], 0.5, 2), ("arc", W + 22, cy, 70, 142, 76, C["variant"], 1, 1.5)]
        # bottom dock
        by = H - 80
        if d["dictation"]:
            txt = self._clip(d["dictation"], min(0.4 * W, 700), 12)
            dw = max(420, self._w(txt, 12) + 90)
            o += [("rect", 24, by, dw, 56, 10, C["dim"], 0.9, C["variant"], 1, 1), *_icon("sub", 52, by + 28, 20, C["cyan"], 1),
                  ("text", 76, by + 18, "DICTATION BUFFER", 11, C["outline"], 1, "mono", "l", 0.3), ("text", 76, by + 38, txt, 12, C["text"], 1, "sans", "l", 0)]
        hint = d["hint"] or HINT
        o.append(("text", W / 2, H - 52, hint, 11, C["outline"], 1, "mono", "c", 0.8))
        mail = 'SAY "MAIL REPORT"'
        mw = self._w(mail, 12, "label", 1) + 70
        o += [("rect", W - 24 - mw, by + 8, mw, 40, 6, C["high"], 1, C["variant"], 1, 1), *_icon("mail", W - 24 - mw + 26, by + 28, 18, C["hud_amber"], 1),
              ("text", W - 24 - mw + 46, by + 28, mail, 12, C["text"], 1, "label", "l", 1)]
        mx = W - 24 - mw - 12 - 40
        o += [("disc", mx + 20, by + 28, 20, C["high"], 1), ("circle", mx + 20, by + 28, 20, C["cyan"] if d["mic_on"] else C["variant"], 1, 1, None, 0),
              *_icon("mic", mx + 20, by + 28, 20, C["cyan"] if d["mic_on"] else C["outline"], 1)]
        self.trail(o)
        self.reticle(o)
        self.scan(o)
        return o

    # ---------------------------------------------------------------- voice log screen
    def voice(self):
        W, H, d, o = self.w, self.h, self.d, []
        self.hits = []
        o += [("rect", 0, 0, W, H, 0, C["bg"], 1, C["bg"], 0, 0), ("glow", W * 0.35, H * 0.5, 0.36 * max(W, H), C["cyan"], 0.07)]
        y = 42
        label = "TALOS // VISOR OS"
        w1 = self._w(label, 18, "label", 2.8)
        bx = 52 + w1 + 16
        mic = "MIC ACTIVE" if d["mic_on"] else "MIC MUTED"
        o += [("disc", 34, y, 5, C["cyan"], 1), ("text", 52, y, label, 18, C["primary"], 1, "label", "l", 2.8),
              ("rect", bx, y - 13, self._w(mic, 11, "mono", 0.6) + 34, 26, 4, C["high"], 1, C["cyan"], 0.4, 1), ("disc", bx + 14, y, 3, C["ok"] if d["mic_on"] else C["alert"], 1),
              ("text", bx + 24, y, mic, 11, C["primary"], 1, "mono", "l", 0.6)]
        o += [("text", W / 2, y - 8, d["audio"], 11, C["outline"], 1, "mono", "c", 0.3), ("line", W / 2 - 160, y + 10, W / 2 + 160, y + 10, C["variant"], 1, 1, None)]
        for dx, ln in ((-120, 3), (-60, 4), (60, 4), (120, 3)):
            o.append(("line", W / 2 + dx, y + 10 - ln, W / 2 + dx, y + 10 + ln, C["outline"], 1, 1, None))
        o.append(("poly", [(W / 2, y + 14), (W / 2 - 4, y + 7), (W / 2 + 4, y + 7)], C["cyan"], 1, 1, 1))
        o += [("text", W - 24 - 92 - 14, y, "IN %s    LAT %s" % (d["inp"], d["lat"]), 11, C["onvar"], 1, "mono", "r", 0.3),
              ("rect", W - 24 - 92, y - 16, 92, 32, 4, C["mid"], 1, C["variant"], 1, 1), ("text", W - 24 - 46, y, d["clock"], 13, C["primary"], 1, "mono", "c", 0.2),
              ("line", 24, 74, W - 24, 74, C["variant"], 0.6, 1, None)]
        ox, oy = 0.2906 * W, H / 2 - 20
        o += self.orb(ox, oy, 288 * (0.9 + 0.1 * self.appear))
        pill = d["pill"] or PILL[self.state]
        pwid = min(320, self._w(pill, 12) + 40)
        o += [self.pill(ox - pwid / 2, oy + 150, pwid, 28, C["dim"], 0.95), ("text", ox, oy + 164, self._clip(pill, pwid - 24, 12), 12, C["text"], 1, "sans", "c", 0)]
        self.switcher(ox, oy + 210, 108, o)
        # log card
        cx0 = 0.5063 * W
        cw, top = W - 24 - cx0, 112
        ch = H - top - 112
        o += [("rect", cx0, top, cw, ch, 10, C["low"], 0.92, C["cyan"], 0.5, 1),
              ("text", cx0 + 24, top + 36, "VOICE INTERACTION LOG", 22, C["primary"], 1, "label", "l", 2),
              ("text", cx0 + 24, top + 62, d["session"], 11, C["outline"], 1, "mono", "l", 0.3), *_icon("eq", cx0 + cw - 40, top + 44, 26, C["cyan"], 1),
              ("line", cx0 + 24, top + 84, cx0 + cw - 24, top + 84, C["variant"], 0.6, 1, None)]
        fy = top + ch - 66  # footer line of the card
        yy = top + 104
        turns = list(d["log"])
        while turns and yy + sum(44 + 21 * len(wrap(t[2], cw - 80, 14, self._w)) + 16 for t in turns) > fy - 90:
            turns.pop(0)  # oldest turns drop off the top when the card is full
        for who, ts, text, tag in turns:
            lines = wrap(text, cw - 80, 14, self._w)
            hh = 44 + 21 * len(lines)
            you = who == "YOU"
            o += [("rect", cx0 + 24, yy, cw - 48, hh, 6, C["mid"] if you else C["high"], 1, C["variant"] if you else C["cyan"], 0.6 if you else 0.4, 1),
                  ("text", cx0 + 40, yy + 18, "%s // %s" % (who, ts), 11, C["cyan"] if you else C["hud_amber"], 1, "mono", "l", 0.3),
                  ("text", cx0 + cw - 40, yy + 18, tag, 11, C["outline"] if you else C["ok"], 1, "mono", "r", 0.3)]
            o += [("text", cx0 + 40, yy + 42 + i * 21, ln, 14, C["text"], 1, "sans", "l", 0) for i, ln in enumerate(lines)]
            yy += hh + 16
        if not turns:
            o.append(("text", cx0 + 24, yy + 10, 'Nothing yet. Say "Talos" and ask something.', 14, C["outline"], 1, "sans", "l", 0))
        if d["chips"] and yy < fy - 80:
            o.append(("text", cx0 + 24, yy + 10, "SAY A FOLLOW-UP", 11, C["outline"], 1, "mono", "l", 0.3))
            xx = cx0 + 24
            for chip in d["chips"]:
                cwid = self._w(chip, 12) + 24
                o += [("rect", xx, yy + 28, cwid, 30, 6, C["mid"], 1, C["variant"], 1, 1), ("text", xx + 12, yy + 43, chip, 12, C["text"], 1, "sans", "l", 0)]
                xx += cwid + 8
        o.append(("line", cx0 + 24, fy, cx0 + cw - 24, fy, C["variant"], 0.6, 1, None))
        self.button(o, cx0 + 24, fy + 12, 150, 40, "CLEAR SESSION", "clear", False)
        self.button(o, cx0 + cw - 24 - 170, fy + 12, 170, 40, "REPEAT RESPONSE", "repeat", True)
        # footer: round buttons act, text says how to leave
        fy = H - 64
        o.append(("line", 24, fy - 12, W - 24, fy - 12, C["variant"], 0.6, 1, None))
        o += [("disc", 44, fy + 20, 20, C["high"], 1), ("circle", 44, fy + 20, 20, C["cyan"] if d["mic_on"] else C["variant"], 0.8, 1, None, 0),
              *_icon("mic", 44, fy + 20, 20, C["cyan"] if d["mic_on"] else C["outline"], 1)]
        self.hits.append((24, fy, 40, 40, "mic"))
        o.append(("text", 76, fy + 20, "ESC  CLOSE THIS SCREEN    HOLD F9  DICTATE", 11, C["outline"], 1, "mono", "l", 0.8))
        for i, (ic, act) in enumerate((("eye", "screen"), ("mail", "mail"))):
            x = W - 24 - 18 - i * 44
            o += [("disc", x, fy + 20, 18, C["mid"], 1), ("circle", x, fy + 20, 18, C["variant"], 1, 1, None, 0), *_icon(ic, x, fy + 20, 18, C["onvar"], 1)]
            self.hits.append((x - 18, fy + 2, 36, 36, act))
        return o

    def button(self, o, x, y, w, h, label, act, primary):
        o += [("rect", x, y, w, h, 6, C["primary"] if primary else C["high"], 1, C["primary"] if primary else C["cyan"], 0 if primary else 0.5, 1),
              ("text", x + w / 2, y + h / 2, label, 12, C["onprimary"] if primary else C["primary"], 1, "label", "c", 1)]
        self.hits.append((x, y, w, h, act))

    def _clip(self, s, width, size, font="sans"):
        if self._w(s, size, font) <= width:
            return s
        while s and self._w(s + "...", size, font) > width:
            s = s[:-1]
        return s + "..."

    def primitives(self):
        return self.overlay() if self.mode == "overlay" else self.voice()
