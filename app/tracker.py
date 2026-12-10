"""Camera tracking: MediaPipe hands + face -> gestures.py events -> mouse/keyboard. Needs a real camera (not unit-tested here;
the decision logic it calls is tested in test_gestures.py / test_calib.py). Runs only while hand or eye control is switched on."""
import os
import sys
import threading
import time

import core
import gestures as g

RIGHT_EYE = (33, 160, 158, 133, 153, 144)
LEFT_EYE = (362, 385, 387, 263, 373, 380)
MODEL_DIR = os.path.join(core.HOME, "models")  # the setup script puts the two .task files here (inside the pendrive)


HAND_EDGES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14),
              (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))


def draw_preview(cv2, rgb, hands, eye_pts, ear, ear_ref):
    """The mirrored camera picture with your hand skeleton and eye outline drawn on it. Returns a new RGB array (the input is left alone)."""
    im = rgb.copy()
    h, w = im.shape[:2]
    px = lambda p: (int(p[0] * w), int(p[1] * h))
    for lm in hands:
        for a, b in HAND_EDGES:
            cv2.line(im, px(lm[a]), px(lm[b]), (0, 229, 255), 2)
        for i, p in enumerate(lm):
            cv2.circle(im, px(p), 6 if i == 8 else 3, (255, 90, 90) if i == 8 else (255, 255, 255), -1)  # the index fingertip drives the cursor
    shut = ear is not None and ear_ref and ear < 0.7 * ear_ref
    for pts in eye_pts:
        cv2.polylines(im, [np_int(px(p) for p in pts)], True, (255, 60, 60) if shut else (80, 255, 120), 2)
    if ear is not None:
        cv2.putText(im, "EYES CLOSED / BLINK" if shut else "EYES OPEN", (10, h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    (255, 60, 60) if shut else (80, 255, 120), 2)
    cv2.putText(im, "HAND: %s" % ("seen" if hands else "not seen"), (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return im


def np_int(pts):
    import numpy as np
    return np.array(list(pts), dtype=np.int32)


class TrackerError(Exception):
    """Message is safe to show the user."""


class Tracker:
    def __init__(self, get_cfg, status_cb=None):
        self.get_cfg, self.status_cb = get_cfg, status_cb or (lambda s: None)
        self.thread, self.stop_evt = None, threading.Event()
        self.cap = self.hands = self.face = None
        self.testing = False  # guided checks read frames without moving your mouse
        self.on_frame, self.ear_ref = None, 0.0  # on_frame(rgb array): set while a guided check runs, to show the mirror window
        self.hc = self.ec = self.gc = None
        self.gaze = None  # latest (gx, gy) iris position, see gestures.gaze_feature
        self.lock = threading.Lock()
        self.t0 = time.monotonic()

    # ---------------------------------------------------------- setup
    def _open(self):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        paths = {n: os.path.join(MODEL_DIR, n) for n in ("hand_landmarker.task", "face_landmarker.task")}
        for n, p in paths.items():
            if not os.path.exists(p):
                raise TrackerError(f"Missing {n}. Run 'Setup (run once)' again, or put the file in {MODEL_DIR}.")
        self.cv2, self.mp = cv2, mp
        run = vision.RunningMode.VIDEO
        self.hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=paths["hand_landmarker.task"]), running_mode=run, num_hands=2,
            min_hand_detection_confidence=0.4, min_hand_presence_confidence=0.4, min_tracking_confidence=0.5))  # 0.4: picks up a hand sooner (default 0.5)
        self.face = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=paths["face_landmarker.task"]), running_mode=run, num_faces=1))
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(0)  # DirectShow: opens faster, honours the settings below
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(0)
        for prop, v in ((cv2.CAP_PROP_FRAME_WIDTH, 1280), (cv2.CAP_PROP_FRAME_HEIGHT, 720), (cv2.CAP_PROP_FPS, 30), (cv2.CAP_PROP_BUFFERSIZE, 1)):
            self.cap.set(prop, v)  # a sharper picture finds fingers better; a 1-frame buffer removes the lag that feels like "inaccurate"
        if not self.cap.isOpened():
            raise TrackerError("I can't open the camera. Is another app using it, or is camera access blocked in Windows privacy settings?")

    def close(self):
        for o in (self.hands, self.face):
            if o is not None:
                o.close()
        if self.cap is not None:
            self.cap.release()
        self.hands = self.face = self.cap = None

    # ---------------------------------------------------------- one frame
    def read(self):
        """-> (hands, ear, t). hands: list of 21-point (x, y) lists in a mirrored frame; ear: average eye ratio or None."""
        ok, frame = self.cap.read()
        t = time.monotonic() - self.t0
        if not ok:
            time.sleep(0.05)
            return [], None, t
        cv2 = self.cv2
        rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)  # mirror, so moving your hand right moves the cursor right
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        ts = int(t * 1000)
        cfg = self.get_cfg()
        hands, e, eye_pts, self.gaze = [], None, [], None
        g.ASPECT = rgb.shape[1] / rgb.shape[0]
        if cfg["hand"]["enabled"] or self.testing:
            hands = [[(p.x, p.y, p.z) for p in h] for h in self.hands.detect_for_video(img, ts).hand_landmarks]
        if cfg["eyes"]["enabled"] or self.testing:
            fl = self.face.detect_for_video(img, ts).face_landmarks
            if fl:
                p = fl[0]
                eye_pts = [[(p[i].x, p[i].y) for i in idx] for idx in (RIGHT_EYE, LEFT_EYE)]
                e = (g.ear(eye_pts[0]) + g.ear(eye_pts[1])) / 2
                if len(p) > 473:  # the face model also tracks both irises (468-477)
                    self.gaze = g.gaze_feature([tuple((p[i].x, p[i].y) for i in idx) for idx in ((33, 133, 159, 145, 468), (263, 362, 386, 374, 473))])
                self.ear_ref = max(self.ear_ref * 0.998, e)  # slowly forgotten maximum = "eyes open" reference for the blink indicator
        if self.on_frame:
            self.on_frame(draw_preview(cv2, rgb, hands, eye_pts, e, self.ear_ref))
        return hands, e, t

    # ---------------------------------------------------------- doing things
    def _do(self, ev, pg, W, H):
        op = ev["op"]
        if op == "move":
            pg.moveTo(min(W - 3, max(3, int(ev["x"] * W))), min(H - 3, max(3, int(ev["y"] * H))), _pause=False)  # 3 px: never touch the fail-safe corners
        elif op == "click":
            pg.click()
        elif op == "double_click":
            pg.doubleClick()
        elif op == "right_click":
            pg.rightClick()
        elif op == "down":
            pg.mouseDown()
        elif op == "up":
            pg.mouseUp()
        elif op == "scroll":
            pg.scroll(ev["amount"] * 120)
        elif op == "zoom":
            pg.keyDown("ctrl")
            pg.scroll(ev["steps"] * 120)
            pg.keyUp("ctrl")
        elif op == "key":
            pg.hotkey(*ev["arg"].split("+"))
        elif op == "pause":
            self.status_cb("Paused (hold your open palm again to resume)" if ev["paused"] else "Active")

    def _loop(self):
        import pyautogui as pg
        pg.PAUSE = 0
        W, H = pg.size()
        try:
            self._open()
        except TrackerError as e:
            self.status_cb(str(e))
            self.close()
            return
        except Exception as e:
            self.status_cb(f"Camera tracking could not start: {e}")
            self.close()
            return
        cfg = self.get_cfg()
        self.hc, self.ec, self.gc = g.HandController({**cfg["hand"], "custom": cfg["custom"], "gestures": cfg["gestures"]}), g.EyeController(cfg["eyes"]), g.GazeController(cfg["eyes"])
        self.status_cb("Active")
        while not self.stop_evt.is_set():
            with self.lock:
                hands, e, t = self.read()
            if self.testing:
                continue
            cfg = self.get_cfg()
            self.hc.cfg, self.ec.cfg, self.gc.cfg = {**cfg["hand"], "custom": cfg["custom"], "gestures": cfg["gestures"]}, cfg["eyes"], cfg["eyes"]
            evs = self.hc.update(hands, t) if cfg["hand"]["enabled"] else []
            if cfg["eyes"]["enabled"]:
                if m := self.gc.update(None if hands else self.gaze, t):  # your hand has priority over your eyes
                    evs.append(m)
                k = self.ec.update(e, t)
                if k and (x := g.eye_event(k, cfg["eyes"])):
                    evs.append(x)
            for ev in evs:
                try:
                    self._do(ev, pg, W, H)
                except pg.FailSafeException:
                    self.status_cb("Stopped by the screen-corner safety. Toggle tracking on again to continue.")
                    self.stop_evt.set()
                except Exception as ex:
                    self.status_cb(f"Action failed: {ex}")
        self.close()
        self.status_cb("Off")

    # ---------------------------------------------------------- public
    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_evt.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_evt.set()
        if self.thread:
            self.thread.join(timeout=3)

    def sync(self):
        """Start or stop the camera to match the saved settings (call after any toggle)."""
        cfg = self.get_cfg()
        on = cfg["permissions"]["camera"] and cfg["permissions"]["control"] and (cfg["hand"]["enabled"] or cfg["eyes"]["enabled"])
        if on:
            self.start()
        elif self.thread and self.thread.is_alive():
            self.stop()
            self.status_cb("Off")

    def run_check(self, fn, *a, on_frame=None):
        """Run a guided check (selftest.run_*) on this camera; the mouse is left alone meanwhile. on_frame shows the live mirror."""
        was = self.thread is not None and self.thread.is_alive()
        if was:
            self.stop()
        try:
            self._open()
            self.testing, self.on_frame, self.ear_ref = True, on_frame, 0.0
            return fn(lambda: self.read(), *a)
        finally:
            self.testing, self.on_frame = False, None
            self.close()
            if was:
                self.sync()
