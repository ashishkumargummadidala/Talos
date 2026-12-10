"""Qt pieces: the full-screen HUD (draws visor.py's scene), the voice-log screen, the typed chat box and the tray menu.
Needs PySide6 and a display. The HUD is click-through and never takes focus, so dictation keeps typing into whatever app you were in."""
import os
import time
from collections import deque

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QIcon, QImage, QPainter, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSystemTrayIcon, QTextBrowser, QVBoxLayout, QWidget

import mousewatch
import visor

DARK = """
QWidget { background: #14161c; color: #e6eaf2; font-family: 'Segoe UI'; font-size: 13px; }
QLineEdit, QTextBrowser { background: #1b1e26; border: 1px solid #2c303b; border-radius: 6px; padding: 6px; }
QLineEdit:focus { border: 1px solid #cd8c3c; }
QPushButton { background: #cd8c3c; color: #14161c; border: 0; border-radius: 6px; padding: 7px 14px; font-weight: 600; }
QPushButton:hover { background: #e0a05a; } QPushButton:focus { border: 2px solid #e6eaf2; }
"""


class Bus(QObject):
    """Worker threads emit these; Qt delivers them on the GUI thread."""
    state = Signal(str)  # idle | wake | listening | thinking | scanning | speaking
    level = Signal(float)  # mic RMS
    caption = Signal(str)
    quit = Signal()
    chat_toggle = Signal()  # Ctrl x3
    chat_line = Signal(str, str)  # (who, text)
    status = Signal(str)  # tracker status for the panel
    point = Signal()  # start watching the mouse for a circle or a hover
    log_toggle = Signal()  # show / hide the voice-log screen
    show_panel = Signal()  # a second launch asks the running Talos to open its panel
    mirror_show = Signal(bool)  # open / close the live camera window used by the hand and eye tests
    mirror_frame = Signal(object)  # one RGB picture (numpy array) for it
    gaze_target = Signal(float, float)  # show a calibration dot at this fraction of the screen; (-1, -1) hides it
    mirror_text = Signal(str)  # what to do now ("Show your hand...")
    hud = Signal(dict)  # partial updates for the HUD's data (visor.Visor.d), plus {"clear": True} to dismiss the result card


FAMILIES = {"sans": ["Ubuntu", "Segoe UI"], "mono": ["Spline Sans Mono", "Consolas"], "label": ["Blinker", "Segoe UI Semibold"]}


def load_fonts(folder):
    """The Stitch fonts if Setup downloaded them; otherwise Qt falls back to the Segoe UI / Consolas entries above."""
    if os.path.isdir(folder):
        for f in os.listdir(folder):
            if f.lower().endswith(".ttf"):
                QFontDatabase.addApplicationFont(os.path.join(folder, f))


def _q(col, a):
    return QColor(col[0], col[1], col[2], int(255 * max(0.0, min(1.0, a))))


class Painter:
    """Draws visor.py primitives with Qt (one method per primitive, named after it)."""

    def __init__(self):
        self.fonts, self.W, self.H = {}, 1920, 1080

    def font(self, kind, size, sp):
        k = (kind, round(size, 1), round(sp, 2))
        f = self.fonts.get(k)
        if f is None:
            f = QFont()
            f.setFamilies(FAMILIES[kind])
            f.setPixelSize(max(1, int(round(size))))
            f.setWeight(QFont.Weight.DemiBold if kind == "label" else QFont.Weight.Normal)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, sp)
            f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
            self.fonts[k] = f
        return f

    def measure(self, s, size, kind="sans", sp=0):
        return QFontMetricsF(self.font(kind, size, sp)).horizontalAdvance(s.upper() if kind == "label" else s)

    def paint(self, p, prims, W, H):
        self.W, self.H = W, H
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        for pr in prims:
            getattr(self, "_" + pr[0])(p, *pr[1:])

    @staticmethod
    def _pen(col, a, w, dash=None, rot=0.0):
        pen = QPen(_q(col, a), max(0.5, w))
        if dash:
            pen.setCapStyle(Qt.FlatCap)
            pen.setDashPattern([dash[0] / pen.widthF(), dash[1] / pen.widthF()])
            pen.setDashOffset(rot / pen.widthF())
        else:
            pen.setCapStyle(Qt.RoundCap)
        return pen

    def _scrim(self, p, a):
        p.fillRect(QRectF(0, 0, self.W, self.H), _q((8, 15, 22), a))

    def _rect(self, p, x, y, w, h, r, fill, fa, stroke, sa, sw):
        p.setBrush(QBrush(_q(fill, fa)) if fa else Qt.NoBrush)
        p.setPen(QPen(_q(stroke, sa), sw) if sa and sw else Qt.NoPen)
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def _line(self, p, x1, y1, x2, y2, col, a, w, dash):
        p.setPen(self._pen(col, a, w, dash))
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def _circle(self, p, x, y, r, col, a, w, dash, rot):
        p.setBrush(Qt.NoBrush)
        p.setPen(self._pen(col, a, w, dash, rot))
        p.drawEllipse(QPointF(x, y), r, r)

    def _disc(self, p, x, y, r, col, a):
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(_q(col, a)))
        p.drawEllipse(QPointF(x, y), r, r)

    def _radial(self, p, x, y, r, stops):
        g = QRadialGradient(QPointF(x, y), max(r, 1))
        for pos, col, a in stops:
            g.setColorAt(pos, _q(col, a))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(x, y), r, r)

    def _glow(self, p, x, y, r, col, a):
        self._radial(p, x, y, r, [(0, col, a), (1, col, 0)])

    def _plate(self, p, x, y, r, col, a):
        self._radial(p, x, y, r, [(0, col, a), (0.733, col, 0.8 * a), (1, col, 0)])

    def _ellipse(self, p, x, y, rx, ry, rot, col, a, w):
        p.save()
        p.translate(x, y)
        p.rotate(rot)
        p.setBrush(Qt.NoBrush)
        p.setPen(self._pen(col, a, w))
        p.drawEllipse(QPointF(0, 0), rx, ry)
        p.restore()

    def _arc(self, p, x, y, r, d0, span, col, a, w):
        p.setBrush(Qt.NoBrush)
        p.setPen(self._pen(col, a, w))
        p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), int(-d0 * 16), int(-span * 16))  # scene angles run clockwise, Qt's counter-clockwise

    def _poly(self, p, pts, col, a, w, fill_a):
        p.setBrush(QBrush(_q(col, a)) if fill_a else Qt.NoBrush)
        p.setPen(self._pen(col, a, w))
        p.drawPolygon([QPointF(x, y) for x, y in pts])

    def _text(self, p, x, y, s, size, col, a, kind, anchor, sp):
        f = self.font(kind, size, sp)
        s = s.upper() if kind == "label" else s
        wd = QFontMetricsF(f).horizontalAdvance(s)
        x0 = x - (wd / 2 if anchor == "c" else wd if anchor == "r" else 0)
        p.setFont(f)
        p.setPen(_q(col, a))
        p.drawText(QRectF(x0 - 2, y - size, wd + 4, 2 * size), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine, s)


class HudOverlay(QWidget):
    """The full-screen Talos visor. Appears when Talos wakes, covers the main screen, never takes focus or clicks.
    Also watches the mouse for circles and hovers, but only while Talos is waiting for you to point (start_point)."""
    pointed = Signal(object)  # ("circle", x, y, r) | ("dwell", x, y) in screen pixels, or None if nothing happened in time
    RESULT_SECONDS = 25

    def __init__(self, bus, get_cfg):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        scr = QGuiApplication.primaryScreen()
        g = scr.geometry()
        # one pixel short of full height: a translucent window exactly the size of the screen can render black on some Windows GPUs
        self.setGeometry(g.x(), g.y(), g.width(), g.height() - 1)
        self.origin, self.dpr, self.k = g.topLeft(), scr.devicePixelRatio(), g.height() / 1080
        self.pa = Painter()
        self.v = visor.Visor(g.width() / self.k, 1080, "overlay", self.pa.measure)
        self.get_cfg = get_cfg
        self.v.scrim = get_cfg()["hud"]["scrim"]
        self.v.d.update(screen_h=int(g.height() * self.dpr))
        self.state, self.level, self.alpha, self.hold_until, self.point_until = "idle", 0.0, 0.0, 0.0, 0.0
        self.idle_at, self.reticle, self.trail, self.watch = time.monotonic(), None, deque(maxlen=40), mousewatch.MouseWatch()
        self.last = time.monotonic()
        bus.state.connect(self.set_state)
        bus.level.connect(lambda v: setattr(self, "level", min(1.0, v * 8)))  # raw RMS is small; scale to 0..1
        bus.caption.connect(lambda s: self.v.d.update(prompt=s[:160]))
        bus.hud.connect(self.merge)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)  # 30 fps: smooth enough, light on a CPU-only laptop

    # ---- data in
    def set_state(self, s):
        if s == "dictating" or not self.get_cfg()["hud"].get("enabled", True):  # F9 dictation must not throw a full-screen overlay over your text; HUD can be off
            return
        self.state = s
        self.idle_at = time.monotonic() if s == "idle" else None
        if s != "idle":
            self.v.set_state(s)

    def merge(self, d):
        if d.get("clear"):
            self.v.d.update(summary="", window="")
            self.hold_until, self.reticle = 0.0, None
            self.stop_point()
            d = {k: v for k, v in d.items() if k != "clear"}
        self.v.d.update(d)
        if d.get("summary"):
            self.hold_until = time.monotonic() + self.RESULT_SECONDS

    def start_point(self, seconds=12):
        self.watch.reset()
        self.trail.clear()
        self.reticle, self.point_until = None, time.monotonic() + seconds
        self.v.d.update(hint="POINT OR CIRCLE WHAT YOU MEAN")

    def stop_point(self):
        self.point_until = 0.0
        self.trail.clear()
        self.v.d.update(hint="", trail=[], dwell=0.0, cursor=None)

    # ---- frame
    def _mouse(self, now):
        p = QCursor.pos() - self.origin
        x, y = p.x(), p.y()
        self.v.d.update(cursor_y=int(y * self.dpr))
        if now < self.point_until and self.reticle is None:
            self.trail.append((x / self.k, y / self.k))
            ev = self.watch.update(now, x, y)
            self.v.d.update(trail=list(self.trail), cursor=(x / self.k, y / self.k), dwell=self.watch.progress)
            if ev:
                self.reticle, self.point_until = (ev[1] / self.k, ev[2] / self.k, now), 0.0
                self.v.d.update(trail=[], dwell=0.0, hint="")
                self.pointed.emit(ev)
        elif self.point_until and now >= self.point_until and self.reticle is None:
            self.stop_point()
            self.pointed.emit(None)  # nothing was pointed at in time
        if self.reticle:
            rx, ry, t0 = self.reticle
            self.v.d["reticle"] = (rx, ry, min(1.0, (now - t0) / 0.32))
        else:
            self.v.d["reticle"] = None

    def tick(self):
        now = time.monotonic()
        dt, self.last = min(now - self.last, 0.1), now
        if self.hold_until and now > self.hold_until:
            self.hold_until, self.reticle = 0.0, None
            self.v.d.update(summary="", window="")
        want = self.state != "idle" or now < self.hold_until or now < self.point_until \
            or (self.idle_at is not None and now - self.idle_at < 0.6)
        self.alpha = min(1.0, self.alpha + dt / 0.2) if want else max(0.0, self.alpha - dt / 0.25)
        if self.alpha <= 0:
            self.reticle = None
            if self.isVisible():
                self.hide()
            return
        if not self.isVisible():
            self.show()
        self.v.d.update(clock=time.strftime("%H:%M:%S"), scan=(now * 0.7) % 1.0 if self.state == "scanning" else None)
        self._mouse(now)
        self.v.tick(dt, self.level if self.state == "listening" else 0.0)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setOpacity(self.alpha)
        p.scale(self.k, self.k)
        self.pa.paint(p, self.v.primitives(), self.v.w, self.v.h)
        p.end()


class LogScreen(QWidget):
    """The Stitch "Voice Interaction" screen: opaque, full screen, clickable. Esc closes it."""
    action = Signal(str)  # clear | repeat | mic | screen | mail

    def __init__(self, bus):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Talos")
        scr = QGuiApplication.primaryScreen()
        self.setGeometry(scr.geometry())
        self.k = scr.geometry().height() / 1080
        self.pa = Painter()
        self.v = visor.Visor(scr.geometry().width() / self.k, 1080, "voice", self.pa.measure)
        self.last = time.monotonic()
        self.level = 0.0
        bus.state.connect(lambda s: self.v.set_state(s) if s != "idle" else None)
        bus.level.connect(lambda v: setattr(self, "level", min(1.0, v * 8)))
        bus.hud.connect(lambda d: self.v.d.update({k: x for k, x in d.items() if k != "clear"}))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

    def toggle(self):
        self.hide() if self.isVisible() else self.showFullScreen()

    def showEvent(self, e):
        self.last = time.monotonic()
        self.v.appear = 0.0
        self.timer.start(33)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def tick(self):
        now = time.monotonic()
        dt, self.last = min(now - self.last, 0.1), now
        self.v.d["clock"] = time.strftime("%H:%M:%S")
        self.v.tick(dt, self.level)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.scale(self.k, self.k)
        self.pa.paint(p, self.v.primitives(), self.v.w, self.v.h)
        p.end()

    def mousePressEvent(self, e):
        x, y = e.position().x() / self.k, e.position().y() / self.k
        for hx, hy, hw, hh, act in self.v.hits:
            if hx <= x <= hx + hw and hy <= y <= hy + hh:
                self.action.emit(act)
                return

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()


class Mirror(QWidget):
    """Live camera picture, mirrored like a mirror, with your hand and eyes drawn on it. Shown only during the hand / eye tests."""

    def __init__(self, bus):
        super().__init__(None, Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setWindowTitle("Talos camera (mirror)")
        self.setStyleSheet(DARK)
        self.pic, self.msg = QLabel("Starting the camera..."), QLabel("")
        self.pic.setMinimumSize(640, 480)
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setAccessibleName("Live camera")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet("font-size: 16px; font-weight: 600; color: #e0a05a;")
        lay = QVBoxLayout(self)
        lay.addWidget(self.msg)
        lay.addWidget(self.pic, 1)
        bus.mirror_show.connect(self.toggle)
        bus.mirror_frame.connect(self.frame)
        bus.mirror_text.connect(self.msg.setText)

    def toggle(self, on):
        if on:
            self.msg.setText("")
            self.pic.setText("Starting the camera...")
            self.show()
            self.raise_()
        else:
            self.hide()

    def frame(self, arr):
        h, w = arr.shape[:2]
        img = QImage(arr.data, w, h, 3 * w, QImage.Format_RGB888).copy()  # copy: the numpy buffer is reused
        self.pic.setPixmap(QPixmap.fromImage(img).scaled(self.pic.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))


class GazeTarget(QWidget):
    """Dim full-screen layer with one dot, used while calibrating the eye cursor. Click-through."""

    def __init__(self, bus):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        g = QGuiApplication.primaryScreen().geometry()
        self.setGeometry(g.x(), g.y(), g.width(), g.height() - 1)  # 1 px short of full height: Windows turns true full-screen translucent windows black
        self.pt = None
        bus.gaze_target.connect(self.at)

    def at(self, x, y):
        if x < 0:
            self.pt = None
            self.hide()
            return
        self.pt = (x, y)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 150))
        if self.pt:
            c = QPointF(self.pt[0] * self.width(), self.pt[1] * self.height())
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 200, 60))
            p.drawEllipse(c, 16, 16)
            p.setBrush(QColor(20, 20, 20))
            p.drawEllipse(c, 4, 4)


class ChatBox(QWidget):
    """Type to Talos instead of talking. Opened with Ctrl x3 or from the tray."""
    submitted = Signal(str)

    def __init__(self, bus):
        super().__init__(None, Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setWindowTitle("Talos chat")
        self.setStyleSheet(DARK)
        self.resize(420, 480)
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.right() - 440, g.bottom() - 500)
        self.view = QTextBrowser()
        self.view.setAccessibleName("Conversation")
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Type a message and press Enter")
        self.edit.setAccessibleName("Message")
        btn = QPushButton("Send")
        row = QHBoxLayout()
        row.addWidget(self.edit, 1)
        row.addWidget(btn)
        lay = QVBoxLayout(self)
        lay.addWidget(self.view, 1)
        lay.addLayout(row)
        self.edit.returnPressed.connect(self._send)
        btn.clicked.connect(self._send)
        bus.chat_toggle.connect(self.toggle)
        bus.chat_line.connect(self.add)

    def _send(self):
        t = self.edit.text().strip()
        if t:
            self.edit.clear()
            self.add("You", t)
            self.submitted.emit(t)

    def add(self, who, text):
        esc = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.view.append(f"<p><b>{who}</b><br>{esc}</p>")

    def toggle(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.edit.setFocus()


class Tray(QSystemTrayIcon):
    def __init__(self, h, hand_on=False, eyes_on=False, screen_on=False):
        """h: dict of callbacks: panel, chat, log, readscreen, mute(bool), hand(bool), eyes(bool), screen(bool), quit."""
        pm = QPixmap(32, 32)
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.Antialiasing)
        q.setPen(Qt.NoPen)
        q.setBrush(QColor(205, 140, 60))
        q.drawEllipse(4, 4, 24, 24)
        q.end()
        super().__init__(QIcon(pm))
        self.menu = QMenu()  # keep a reference or Qt drops it
        self.menu.addAction("Open Talos panel").triggered.connect(h["panel"])
        self.menu.addAction("Chat (Ctrl x3)").triggered.connect(h["chat"])
        self.menu.addAction("Voice log screen").triggered.connect(h["log"])
        self.menu.addAction("Read my screen now").triggered.connect(h["readscreen"])
        self.menu.addSeparator()
        for label, key, on in (("Mute microphone", "mute", False), ("Hand control", "hand", hand_on), ("Eye control", "eyes", eyes_on),
                               ("Screen access (look at my screen)", "screen", screen_on)):
            a = self.menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(on)
            a.toggled.connect(h[key])
            setattr(self, "act_" + key, a)
        self.menu.addSeparator()
        self.menu.addAction("Quit").triggered.connect(h["quit"])
        self.setContextMenu(self.menu)
        self.activated.connect(lambda r: h["panel"]() if r == QSystemTrayIcon.Trigger else None)
        self.setToolTip("Talos")
        self.show()
