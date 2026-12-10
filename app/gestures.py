"""Hand and eye gestures -> events. Pure logic (no camera, no OS calls) so it is unit tested with synthetic landmarks.

Hand landmarks: 21 (x, y) points in 0..1 of a MIRRORED camera frame (index tip = 8, thumb tip = 4, wrist = 0).
Events are dicts: move(x,y in 0..1 of the screen) click right_click down up scroll(amount) zoom(steps) pause key(arg).

Pinch = touch thumb tip to index fingertip. A quick touch is a click. Keep them touching while you move = drag.
"""
import math

WRIST, THUMB, INDEX, MIDDLE, MCP_M = 0, 4, 8, 12, 9
FINGERS = ((8, 6), (12, 10), (16, 14), (20, 18))  # (tip, pip) for index..pinky
TAP_MAX = 0.35  # seconds a pinch may last and still count as a click
POSE_HOLD = 0.08  # a pose must persist this long before it counts (kills one-frame flicker)
PAUSE_HOLD = 1.0  # open palm held this long toggles pause
SCROLL_DEAD = 0.03
ZOOM_STEP = 0.04
LOST_AFTER = 0.3
EDGE = 1.25  # you reach a screen edge/corner (e.g. the window's X) without stretching to the edge of your area
SWIPE_WIN, SWIPE_DIST, SWIPE_COOLDOWN = 0.4, 0.22, 0.8  # an open hand must travel this far (fraction of the frame) within this long
CUSTOM_PINCH = {"ring_pinch": 16, "pinky_pinch": 20}  # thumb tip to this fingertip


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def hand_size(lm):
    return max(dist(lm[WRIST], lm[MCP_M]), 1e-6)


def pinch_ratio(lm, other=INDEX):
    """Thumb-tip to fingertip distance in units of hand size, so it works at any distance from the camera."""
    return dist(lm[THUMB], lm[other]) / hand_size(lm)


ASPECT = 16 / 9  # camera width / height; the tracker sets it so x, y and depth are in the same units for 3D angles


def finger_up(lm, tip, pip):
    """Straight finger. Side view: the tip is farther from the wrist than the middle joint. Pointing AT the camera that fails (the finger
    is foreshortened), so also accept a finger whose joints line up in 3D (needs the depth value: lm points of 3 numbers)."""
    if dist(lm[WRIST], lm[tip]) > 1.15 * dist(lm[WRIST], lm[pip]):
        return True
    if len(lm[tip]) < 3:
        return False
    v = lambda a, b: ((lm[b][0] - lm[a][0]) * ASPECT, lm[b][1] - lm[a][1], (lm[b][2] - lm[a][2]) * ASPECT)
    a, b = v(pip - 1, pip), v(pip, tip)
    na, nb = math.sqrt(sum(c * c for c in a)), math.sqrt(sum(c * c for c in b))
    return na > 1e-6 and nb > 1e-6 and sum(x * y for x, y in zip(a, b)) / (na * nb) > 0.6


def pose(lm):
    """palm | fist | point | two | other, from which fingers are straight."""
    up = [finger_up(lm, t, p) for t, p in FINGERS]
    if all(up):
        return "palm"
    if not any(up):
        return "fist"
    if up == [True, False, False, False]:
        return "point"
    if up == [True, True, False, False]:
        return "two"
    return "other"


class OneEuro:
    """Smooths a jittery signal without lag when you move fast (Casiez et al. 2012)."""

    def __init__(self, mincutoff=1.2, beta=12.0, dcutoff=1.0):
        self.mc, self.beta, self.dc = mincutoff, beta, dcutoff
        self.x = self.dx = self.t = None

    @staticmethod
    def _a(cut, dt):
        tau = 1 / (2 * math.pi * cut)
        return 1 / (1 + tau / dt)

    def __call__(self, x, t):
        if self.x is None:
            self.x, self.dx, self.t = x, 0.0, t
            return x
        dt = max(t - self.t, 1e-3)
        d = (x - self.x) / dt
        self.dx += self._a(self.dc, dt) * (d - self.dx)
        self.x += self._a(self.mc + self.beta * abs(self.dx), dt) * (x - self.x)
        self.t = t
        return self.x

    def reset(self):
        self.x = self.dx = self.t = None


def to_screen(x, y, region):
    """Camera-frame point -> 0..1 screen point through the active region (so you never have to reach the frame edge)."""
    x0, y0, x1, y1 = region
    c = lambda v: min(1.0, max(0.0, v))
    st = lambda v, a, b: 0.5 + (((v - a) / (b - a)) - 0.5) * EDGE  # stretched: the screen edge is reached before the region's edge
    return c(st(x, x0, x1)), c(st(y, y0, y1))


TAUGHT_HOLD = 0.45  # hold a taught pose this long to trigger it
TAUGHT_TOL = (0.10, 0.22)  # allowed mean distance (hand-size units) between your pose and the recording


def normalize(lm):
    """21 points -> 42 numbers that don't depend on where the hand is, how big it looks or how it is rotated in the picture."""
    w, m = lm[WRIST], lm[MCP_M]
    k, a = hand_size(lm), -math.atan2(m[1] - w[1], m[0] - w[0]) - math.pi / 2
    c, sn = math.cos(a), math.sin(a)
    out = []
    for p in lm:
        x, y = (p[0] - w[0]) / k, (p[1] - w[1]) / k
        out += [x * c - y * sn, x * sn + y * c]
    return out


def gdist(a, b):
    """Mean distance between corresponding points of two normalized hands."""
    return sum(math.hypot(a[i] - b[i], a[i + 1] - b[i + 1]) for i in range(0, 42, 2)) / 21


def teach(frames, existing=()):
    """frames: landmark lists of one pose held for a few seconds. -> (template, tolerance). ValueError says what to do instead."""
    if len(frames) < 15:
        raise ValueError("I saw your hand too rarely. Keep the whole hand in view and hold the pose still.")
    ns = [normalize(f) for f in frames]
    mean = [sum(n[i] for n in ns) / len(ns) for i in range(42)]
    spread = sorted(gdist(n, mean) for n in ns)[int(0.9 * len(ns)) - 1]
    if spread > 0.12:
        raise ValueError("The pose wasn't steady. Hold it still for the whole time, then try again.")
    if pinch_ratio(frames[0]) < 0.4 or pose(frames[0]) in ("palm", "point", "two"):
        raise ValueError("That pose is already used for control (pointing, two fingers, open palm or a pinch). "
                         "Pick another: thumbs up, fist, rock sign (index + little finger), three fingers, shaka...")
    for e in existing:
        if gdist(mean, e["tpl"]) < 0.16:
            raise ValueError(f'That looks too much like your gesture "{e["name"]}". Make it clearly different.')
    return [round(v, 3) for v in mean], round(min(TAUGHT_TOL[1], max(TAUGHT_TOL[0], 2.5 * spread)), 3)


def gaze_feature(eyes):
    """eyes: [(corner_a, corner_b, upper_lid, lower_lid, iris_centre), ...] as (x, y) in the mirrored frame -> (gx, gy):
    where the iris sits between the eye corners (0 = image left) and between the lids (0 = top). Head movement barely changes this."""
    gx = gy = n = 0
    for a, b, u, l, c in eyes:
        wx, wy = abs(b[0] - a[0]), l[1] - u[1]
        if wx < 1e-6 or wy < 1e-6:
            continue
        gx += (c[0] - min(a[0], b[0])) / wx
        gy += (c[1] - u[1]) / wy
        n += 1
    return (gx / n, gy / n) if n else None


def fit_gaze(samples):
    """samples: [(gx, gy, screen_x, screen_y), ...] from looking at known points -> (coefficients, mean error as a fraction of the screen).
    Linear map: screen = a*gx + b*gy + c, per axis."""
    import numpy as np
    A = np.array([[x, y, 1.0] for x, y, _, _ in samples])
    sol = [np.linalg.lstsq(A, np.array([s[i] for s in samples]), rcond=None)[0] for i in (2, 3)]
    pred = np.stack([A @ sol[0], A @ sol[1]], 1)
    err = float(np.mean(np.abs(pred - np.array([[s[2], s[3]] for s in samples]))))
    return [list(map(float, v)) for v in sol], err


class GazeController:
    """Eyeball position -> cursor, once calibrated (eyes.gaze_cal). Webcams only give a rough position, so it is smoothed hard and ignores tiny moves."""

    def __init__(self, cfg):
        self.cfg, self.fx, self.fy, self.last = cfg, OneEuro(0.5, 2.0), OneEuro(0.5, 2.0), None

    def update(self, gaze, t):
        cal = self.cfg.get("gaze_cal")
        if gaze is None or not cal or not self.cfg.get("gaze"):
            self.fx.reset(), self.fy.reset()
            return None
        c = lambda v: min(1.0, max(0.0, v))
        x = self.fx(c(cal[0][0] * gaze[0] + cal[0][1] * gaze[1] + cal[0][2]), t)
        y = self.fy(c(cal[1][0] * gaze[0] + cal[1][1] * gaze[1] + cal[1][2]), t)
        if self.last is not None and math.hypot(x - self.last[0], y - self.last[1]) < 0.015:
            return None
        self.last = (x, y)
        return {"op": "move", "x": x, "y": y}


class HandController:
    def __init__(self, cfg):
        self.cfg = cfg
        self.fx, self.fy = OneEuro(), OneEuro()
        self.paused = False
        self._reset()

    def _reset(self):
        self.cur = None  # last cursor position (0..1)
        self.pinch_t = None  # when the current pinch began
        self.pinch_at = None  # cursor position frozen at pinch start
        self.dragging = False
        self.rc_down = False
        self.scroll_ref = None
        self.scroll_acc = 0.0
        self.zoom_ref = None
        self.cand, self.cand_t, self.pose = None, 0.0, "other"
        self.palm_t = None
        self.palm_armed = True
        self.track, self.swipe_at = [], -9.0
        self.cg_down = set()
        self.tg_name, self.tg_t, self.tg_lost, self.tg_fired = None, 0.0, 0.0, False  # taught gesture being held
        self.last_seen = None
        self.last_t = None
        self.fx.reset()
        self.fy.reset()

    # ------------------------------------------------------------------ helpers
    def _pose(self, p, t):
        if p != self.cand:
            self.cand, self.cand_t = p, t
        if t - self.cand_t >= POSE_HOLD:
            self.pose = p
        return self.pose

    def _release(self, ev):
        if self.dragging:
            ev.append({"op": "up"})
        self.dragging = False
        self.pinch_t = self.pinch_at = None

    def _taught(self, lm, t, ev):
        gs = self.cfg.get("gestures") or []
        if gs:
            n = normalize(lm)
            d, gest = min(((gdist(n, x["tpl"]), x) for x in gs), key=lambda z: z[0])
            if d <= gest["tol"]:
                if self.tg_name != gest["name"]:
                    self.tg_name, self.tg_t, self.tg_fired = gest["name"], t, False
                self.tg_lost = t
                if not self.tg_fired and t - self.tg_t >= TAUGHT_HOLD:
                    self.tg_fired = True  # once per hold: drop the pose to use it again
                    if e := EYE_ACTIONS.get(gest["action"]):
                        ev.append(e)
                return True
        if self.tg_name and t - self.tg_lost > 0.25:
            self.tg_name = None
        return self.tg_name is not None

    def _swipe(self, p, wrist, t):
        """Open palm moving fast one way -> 'swipe_left|right|up|down' (as you see it: the frame is mirrored), else None."""
        if p != "palm":
            self.track = []
            return None
        self.track = [(a, x, y) for a, x, y in self.track if t - a <= SWIPE_WIN] + [(t, wrist[0], wrist[1])]
        if t - self.swipe_at < SWIPE_COOLDOWN or len(self.track) < 3:
            return None
        dx, dy = wrist[0] - self.track[0][1], wrist[1] - self.track[0][2]
        big, small = (abs(dx), abs(dy)) if abs(dx) >= abs(dy) else (abs(dy), abs(dx))
        if big < SWIPE_DIST or small > 0.5 * big:
            return None
        self.swipe_at, self.track = t, []
        return ("swipe_right" if dx > 0 else "swipe_left") if abs(dx) >= abs(dy) else ("swipe_down" if dy > 0 else "swipe_up")

    # ------------------------------------------------------------------ main entry
    def update(self, hands, t):
        """hands: list of 21-point landmark lists (0, 1 or 2 hands). Returns a list of events."""
        ev = []
        cfg = self.cfg
        if not hands:
            if self.last_seen is not None and t - self.last_seen > LOST_AFTER:
                self._release(ev)
                self._reset()
            return ev
        self.last_seen = t
        dt = 0.033 if self.last_t is None else min(max(t - self.last_t, 1e-3), 0.2)
        self.last_t = t
        lm = hands[0]
        p = self._pose(pose(lm), t)

        # open palm held 1 s toggles pause (the hand tracker keeps watching only for this)
        if p == "palm":
            self.palm_t = self.palm_t if self.palm_t is not None else t
            if self.palm_armed and t - self.palm_t >= PAUSE_HOLD:
                self.paused = not self.paused
                self.palm_armed = False
                self._release(ev)
                ev.append({"op": "pause", "paused": self.paused})
        else:
            self.palm_t, self.palm_armed = None, True
        sw = None if self.paused else self._swipe(p, lm[WRIST], t)
        if sw and (e := EYE_ACTIONS.get(cfg.get("custom", {}).get(sw))):
            self.palm_t = None
            ev.append(e)
        if self.paused or p == "palm":
            return ev
        if self._taught(lm, t, ev):  # one of YOUR gestures: no cursor movement while you make it
            self._release(ev)
            return ev

        on, off = cfg["pinch_on"], cfg["pinch_off"]
        # ---- two hands pinching = zoom (spread = zoom in)
        if len(hands) == 2 and all(pinch_ratio(h) < off for h in hands):
            d = dist(hands[0][INDEX], hands[1][INDEX])
            if self.zoom_ref is None:
                self._release(ev)
                self.zoom_ref = d
            while abs(d - self.zoom_ref) >= ZOOM_STEP and cfg.get("zoom", True):
                s = 1 if d > self.zoom_ref else -1
                ev.append({"op": "zoom", "steps": s})
                self.zoom_ref += s * ZOOM_STEP
            return ev
        self.zoom_ref = None

        # ---- two fingers up = scroll, joystick style: hold the hand above/below where you started
        if p == "two":
            self._release(ev)
            y = (lm[INDEX][1] + lm[MIDDLE][1]) / 2
            if self.scroll_ref is None:
                self.scroll_ref = y
            off_y = self.scroll_ref - y  # hand up = scroll up
            if abs(off_y) > SCROLL_DEAD:
                rate = min(25.0, 170.0 * (abs(off_y) - SCROLL_DEAD) * cfg.get("scroll_speed", 1.0))  # clicks/s
                self.scroll_acc += math.copysign(rate * dt, off_y)
                n = int(self.scroll_acc)
                if n:
                    self.scroll_acc -= n
                    ev.append({"op": "scroll", "amount": n})
            return ev
        self.scroll_ref, self.scroll_acc = None, 0.0

        # ---- thumb + middle finger = right click (once per touch)
        rc = pinch_ratio(lm, MIDDLE)
        if not self.rc_down and rc < on and pinch_ratio(lm) > off:
            self.rc_down = True
            ev.append({"op": "right_click"})
        elif self.rc_down and rc > off:
            self.rc_down = False

        # ---- custom pinches: thumb + ring / pinky fingertip, once per touch, only when the index and middle fingers aren't pinching
        for name, tip in CUSTOM_PINCH.items():
            r = pinch_ratio(lm, tip)
            if name not in self.cg_down and r < on and pinch_ratio(lm) > off and rc > off:
                self.cg_down.add(name)
                if e := EYE_ACTIONS.get(cfg.get("custom", {}).get(name)):
                    ev.append(e)
            elif name in self.cg_down and r > off:
                self.cg_down.discard(name)
        if self.cg_down:
            return ev

        # ---- cursor follows the index fingertip; pinch = click / drag
        if p == "fist" and self.pinch_t is None:  # a closed fist is "resting": the cursor stays put
            return ev
        pr = pinch_ratio(lm)
        pinched = pr < on or (self.pinch_t is not None and pr < off)
        sx, sy = to_screen(lm[INDEX][0], lm[INDEX][1], cfg["region"])
        sm = cfg.get("smooth", 1.0)
        fx, fy = self.fx(sx, t), self.fy(sy, t)
        pos = (fx, fy) if sm > 0 else (sx, sy)
        if pinched and self.pinch_t is None and not self.rc_down:
            self.pinch_t, self.pinch_at = t, self.cur or pos  # freeze: closing the fingers shifts the fingertip
        if pinched and self.pinch_t is not None:
            if not self.dragging and t - self.pinch_t >= TAP_MAX:
                self.dragging = True
                ev.append({"op": "down"})
            if self.dragging:
                self.cur = pos
                ev.append({"op": "move", "x": pos[0], "y": pos[1]})
        else:
            if self.pinch_t is not None:
                if self.dragging:
                    ev.append({"op": "up"})
                else:
                    ev.append({"op": "click"})
                self.dragging = False
                self.pinch_t = self.pinch_at = None
            if not self.rc_down:
                self.cur = pos
                ev.append({"op": "move", "x": pos[0], "y": pos[1]})
        return ev


# ---------------------------------------------------------------------- eyes
def ear(pts):
    """Eye aspect ratio from 6 landmarks (p1 outer corner, p2 p3 top, p4 inner corner, p5 p6 bottom). ~0.3 open, ~0.1 closed."""
    p1, p2, p3, p4, p5, p6 = pts
    return (dist(p2, p6) + dist(p3, p5)) / (2 * max(dist(p1, p4), 1e-6))


class EyeController:
    """Blink detection on EAR relative to your own open-eye baseline (so glasses, lighting and eye shape don't matter).

    A long blink (>= long_blink s) and a double blink (two quick blinks) can each be mapped to an action.
    An ordinary quick single blink does nothing, so normal blinking never triggers anything.
    """
    MIN_BLINK = 0.05  # shorter than this is sensor noise
    MAX_LONG = 2.0  # eyes shut longer than this = resting, not a command

    def __init__(self, cfg, baseline=None):
        self.cfg = cfg
        self.base = baseline
        self.warm = []
        self.closed_at = None
        self.first_blink = None
        self.ratio = 1.0

    def update(self, ear_value, t):
        """ear_value None = no face. Returns an action name ('long', 'double') or None."""
        if ear_value is None:
            self.closed_at = None
            return None
        if self.base is None:  # learn the open-eye level from the first frames
            self.warm.append(ear_value)
            if len(self.warm) >= 20:
                self.base = sorted(self.warm)[int(len(self.warm) * 0.8)]
            return None
        self.ratio = ear_value / self.base
        closed = self.ratio < self.cfg["closed_ratio"]
        if not closed and self.ratio > 0.9:  # slowly follow lighting / posture changes using open frames only
            self.base += 0.01 * (ear_value - self.base)
        out = None
        if closed and self.closed_at is None:
            self.closed_at = t
        elif not closed and self.closed_at is not None:
            d, self.closed_at = t - self.closed_at, None
            if self.MAX_LONG >= d >= self.cfg["long_blink"]:
                out, self.first_blink = "long", None
            elif d >= self.MIN_BLINK:
                if self.first_blink is not None and t - self.first_blink <= self.cfg["double_blink"]:
                    out, self.first_blink = "double", None
                else:
                    self.first_blink = t
        return out


EYE_ACTIONS = {
    "scroll_down": {"op": "scroll", "amount": -5},
    "scroll_up": {"op": "scroll", "amount": 5},
    "click": {"op": "click"},
    "right_click": {"op": "right_click"},
    "back": {"op": "key", "arg": "alt+left"},
    "forward": {"op": "key", "arg": "alt+right"},
    "double_click": {"op": "double_click"},
    "new_tab": {"op": "key", "arg": "ctrl+t"},
    "close_tab": {"op": "key", "arg": "ctrl+w"},
    "switch_window": {"op": "key", "arg": "alt+tab"},
    "show_desktop": {"op": "key", "arg": "win+d"},
}


def eye_event(kind, cfg):
    """'long' | 'double' -> the event the user mapped it to (or None)."""
    return EYE_ACTIONS.get(cfg.get(kind))
