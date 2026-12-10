"""The Talos control panel (PySide6). Every control writes the live config through `ctl` and takes effect at once.
ctl (built in app.py) provides: cfg(), save(), apply(), personas(), voices_live(), preview_voice(persona), save_persona(p),
use_persona(name), autos(), run_auto(a), run_mail(), rename(name, prompt_cb, done_cb), check(kind, prompt_cb, done_cb),
open_data(), delete_voice_data(), chat(). Only the Qt layer lives here; the logic it calls is unit tested elsewhere."""
import getpass
import html
import platform
import threading

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QTextOption
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog,
                               QFrame, QGridLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSlider, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget, QMessageBox, QApplication, QTextBrowser)

import audit
import automations
import core
import logs
import profiles
from ui import DARK

PERMS = {
    "mic": ("Microphone", "Listen for your name and for dictation. Audio is processed on this PC and never saved."),
    "camera": ("Camera", "Needed for hand and eye control. Video stays on this PC and is never saved."),
    "control": ("Control the mouse and keyboard", "Lets hand/eye control, scrolling, volume, screenshots and typing act on your PC."),
    "open": ("Open websites and apps", "Lets Talos open YouTube, Google, Notepad and run web searches in your browser."),
    "online_voice": ("Online voices: SENDS WHAT TALOS SAYS TO MICROSOFT (Edge TTS)", "Better voices, but every sentence Talos speaks (including parts of your notes, mail summaries or screen answers) is sent over the internet to Microsoft's voice service. "
                     "Off = offline Windows voice, nothing leaves this PC. Never switched on by 'Allow everything'."),
    "screen": ("Look at my screen", "Lets Talos take a screenshot when you ask 'what is on my screen' or point at something, and read the mouse position while it waits. "
               "The picture goes only to the local AI on this PC and is not saved. A red SCREEN ACCESS ON tag shows while this is on."),
    "notes": ("Save and read my notes", "'Take a note ...' writes your words to notes.txt in the Talos data folder; 'read my notes' reads them out. Stays on this drive."),
    "screenshots": ("Save screenshots", "'Take a screenshot' saves a picture of your whole screen into your Pictures folder on THIS PC."),
    "files": ("Find files by name", "'Find my report' looks at file NAMES (not contents) in Desktop, Documents and Downloads and opens the folder."),
    "mail": ("Read my email (read-only)", "For the daily mail report. Only reads headers and the start of each message; deletes nothing."),
}
EYE_ACTIONS = ["scroll_down", "scroll_up", "click", "right_click", "double_click", "back", "forward", "new_tab", "close_tab", "switch_window", "show_desktop", "none"]
PINCH_HELP = ("Pinch means touching your thumb tip to your index fingertip.\n"
              "  - Quick touch = click.\n  - Touch and keep holding while you move your hand = drag.\n"
              "  - Thumb to middle finger = right click.\n  - Two fingers up (index + middle) = scroll: hold your hand above or below where you started.\n"
              "  - Your own gestures (below): swipe an open hand, or touch thumb to ring / little finger.\n  - Both hands pinching, then moving apart or together = zoom.\n  - Open palm held for 1 second = pause / resume.")


PANEL_QSS = """
QWidget { background: #0b0c0f; color: #e8e9ec; font-family: 'Segoe UI'; font-size: 13px; }
QLabel, QCheckBox { background: transparent; }
QScrollArea, QStackedWidget { border: 0; }
QFrame#card { background: #14161a; border: 1px solid #23262d; border-radius: 14px; }
QLabel#muted { color: #8a8e98; font-size: 11px; }
QLabel#caption { color: #8a8e98; font-size: 11px; }
QLabel#title { font-size: 26px; font-weight: 700; }
QLabel#ctitle { font-size: 15px; font-weight: 600; }
QLabel#big { font-size: 32px; font-weight: 700; }
QPushButton { background: #1d2026; color: #e8e9ec; border: 1px solid #2a2e36; border-radius: 8px; padding: 7px 14px; font-weight: 500; }
QPushButton:hover { background: #272b33; }
QPushButton:focus { border: 2px solid #e8e9ec; }
QPushButton#primary { background: #19c37d; color: #04140c; border: 0; font-weight: 700; }
QPushButton#primary:hover { background: #2bd790; }
QListWidget { background: #0b0c0f; border: 0; outline: 0; }
QListWidget::item { padding: 9px 14px; border-radius: 8px; color: #b4b8c2; }
QListWidget::item:selected { background: #13241c; color: #ffffff; border: 1px solid #1f6b4a; }
QLineEdit, QTextBrowser, QComboBox, QSpinBox { background: #101216; border: 1px solid #23262d; border-radius: 8px; padding: 6px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid #19c37d; }
QGroupBox { border: 1px solid #23262d; border-radius: 12px; margin-top: 14px; padding-top: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; color: #8a8e98; }
QProgressBar { background: #23262d; border: 0; border-radius: 2px; max-height: 4px; min-height: 4px; }
QProgressBar::chunk { background: #e8e9ec; border-radius: 2px; }
"""
GREEN, RED = "#19c37d", "#e5484d"


class Toggle(QCheckBox):
    """A checkbox drawn as a pill switch with its text on the left. Same API as QCheckBox; the whole row is clickable and shows a focus ring."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setMinimumHeight(30 if len(text) < 70 else 46)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(320, self.minimumHeight())

    def hitButton(self, pos):
        return True

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        p.setPen(QColor("#e8e9ec" if self.isEnabled() else "#6b6f78"))
        opt = QTextOption(Qt.AlignVCenter)
        opt.setWrapMode(QTextOption.WordWrap)
        p.drawText(QRectF(r.adjusted(0, 0, -50, 0)), self.text(), opt)
        t = QRectF(r.right() - 38, r.center().y() - 10, 36, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(GREEN if self.isChecked() else "#3a3e47"))
        p.drawRoundedRect(t, 10, 10)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(t.right() - 18 if self.isChecked() else t.left() + 2, t.top() + 2, 16, 16))
        if self.hasFocus():
            p.setPen(QPen(QColor("#e8e9ec"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(t.adjusted(-3, -3, 3, 3), 12, 12)


def dot(text, ok=True):
    """Status line: a coloured dot AND the words (colour is never the only signal)."""
    return f'<span style="color:{GREEN if ok else RED}">\u25cf</span>&nbsp; {html.escape(text)}'


class Msg(QObject):
    text = Signal(str)


def setp(cfg, path, v):
    d = cfg
    for k in path[:-1]:
        d = d[k]
    d[path[-1]] = v


def getp(cfg, path):
    for k in path:
        cfg = cfg[k]
    return cfg


class Panel(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl, self.msg = ctl, Msg()
        self.setWindowTitle("Talos")
        self.setStyleSheet(DARK + PANEL_QSS)
        self.resize(1000, 680)
        self.h = {}  # live labels on the Home page, refreshed once a second
        self.nav, self.stack = QListWidget(), QStackedWidget()
        pages = [("Home", self.home), ("Voice & language", self.voice), ("Personas", self.personas), ("Automations", self.autos),
                 ("Hand & eyes", self.handeyes), ("Your gestures", self.gestures_page), ("Doctor", self.doctor_page), ("Activity", self.activity_page), ("Permissions", self.perms), ("Privacy & data", self.privacy), ("About", self.about)]
        for name, build in pages:
            self.nav.addItem(name)
            self.stack.addWidget(self.scroll(build()))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.currentRowChanged.connect(lambda r: self.fill_activity() if self.nav.item(r).text() == "Activity" else None)
        self.nav.setCurrentRow(0)
        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 16, 8, 12)
        brand = QLabel("<b style='font-size:18px;letter-spacing:3px'>TALOS</b>")
        sv.addWidget(brand)
        sv.addWidget(self.nav, 1)
        hc, hv = self.card("Something wrong?", "The Doctor checks mic, camera, AI and drive.")
        hb = QPushButton("Run the Doctor")
        hb.setObjectName("primary")
        hb.clicked.connect(lambda: self.go("Doctor"))
        hv.addWidget(hb)
        sv.addWidget(hc)
        side.setFixedWidth(210)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(side)
        row.addWidget(self.stack, 1)
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.refresh_home)
        self.tick.start(1000)
        self.refresh_home()

    # ------------------------------------------------------------ helpers
    def cfg(self):
        return self.ctl.cfg()

    def scroll(self, w):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(w)
        return sa

    def go(self, name):
        for i in range(self.nav.count()):
            if self.nav.item(i).text() == name:
                self.nav.setCurrentRow(i)

    def card(self, title, sub=""):
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(6)
        if title:
            t = QLabel(title)
            t.setObjectName("ctitle")
            v.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setObjectName("muted")
            s.setWordWrap(True)
            v.addWidget(s)
        return f, v

    def page(self, title, note=""):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(20, 16, 20, 16)
        cap = QLabel("THIS PC  \u00b7  " + platform.node())
        cap.setObjectName("caption")
        h = QLabel(title)
        h.setObjectName("title")
        lay.addWidget(cap)
        lay.addWidget(h)
        if note:
            n = QLabel(note)
            n.setWordWrap(True)
            lay.addWidget(n)
        return w, lay

    def check(self, text, path, after=None):
        c = Toggle(text)
        c.setChecked(bool(getp(self.cfg(), path)))
        c.toggled.connect(lambda v: self.set(path, v, after))
        return c

    def set(self, path, v, after=None):
        setp(self.cfg(), path, v)
        self.ctl.save()
        self.ctl.apply()
        if after:
            after()

    def combo(self, items, path, conv=str):
        c = QComboBox()
        c.addItems([str(i) for i in items])
        c.setCurrentText(str(getp(self.cfg(), path)))
        c.currentTextChanged.connect(lambda v: self.set(path, conv(v)))
        return c

    def need(self, *perms):
        """True if the permissions are on; otherwise tells the user which switch to flip."""
        missing = [PERMS[p][0] for p in perms if not self.cfg()["permissions"][p]]
        if missing:
            QMessageBox.information(self, "Permission needed", "Turn on in Permissions first:\n- " + "\n- ".join(missing))
        return not missing

    def run_bg(self, label, work):
        """Run work(prompt_cb) off the GUI thread; prompts and the final result appear in label."""
        label.setText("Starting...")
        self.msg = m = Msg()  # a fresh signal object per run, so old runs can't write into a newer label
        m.text.connect(label.setText)
        def go():
            try:
                m.text.emit(work(lambda s: m.text.emit(s)))
            except Exception as e:
                m.text.emit(f"That didn't work: {e}")
        threading.Thread(target=go, daemon=True).start()

    # ------------------------------------------------------------ pages
    def home(self):
        w, lay = self.page("Home")
        g = QGridLayout()
        g.setSpacing(12)
        H = self.h

        def label(key, text="", obj=None, rich=True):
            l = H[key] = QLabel(text)
            l.setTextFormat(Qt.RichText if rich else Qt.PlainText)
            l.setWordWrap(True)
            if obj:
                l.setObjectName(obj)
            return l

        def button(text, page, primary=False):
            b = QPushButton(text + "  >")
            b.setObjectName("primary" if primary else "")
            b.clicked.connect(lambda: self.go(page))
            return b

        f, v = self.card("")
        wl = QLabel("Welcome back")
        wl.setObjectName("muted")
        v.addWidget(wl)
        nm = label("who", "", "big", rich=False)
        v.addWidget(nm)
        for k in ("w_mic", "w_cam", "w_perm", "w_ai"):
            v.addWidget(label(k))
        row = QHBoxLayout()
        cb = QPushButton("Open chat")
        cb.clicked.connect(self.ctl.chat)
        row.addWidget(cb)
        row.addWidget(button("Doctor", "Doctor"))
        row.addStretch()
        v.addLayout(row)
        g.addWidget(f, 0, 0, 1, 2)

        f, v = self.card("Microphone", "Listens for your name; audio never leaves this PC.")
        v.addWidget(label("mic"))
        bar = H["mic_bar"] = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        v.addWidget(bar)
        self.mute = Toggle("Mute microphone")
        self.mute.toggled.connect(self.ctl.mute)
        v.addWidget(self.mute)
        g.addWidget(f, 0, 2)

        f, v = self.card("Hand & eye control")
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        v.addWidget(button("Hand & eyes", "Hand & eyes"))
        g.addWidget(f, 1, 0)

        f, v = self.card("AI")
        v.addWidget(label("ai"))
        v.addWidget(button("Voice & language", "Voice & language"))
        g.addWidget(f, 1, 1)

        f, v = self.card("Permissions")
        v.addWidget(label("perm"))
        v.addWidget(button("Permissions", "Permissions"))
        g.addWidget(f, 1, 2)

        f, v = self.card("Quick settings")
        for text, path in (("Esc cancels listening", ["esc_cancel"]), ("Greet me when Talos starts", ["greet"]),
                           ("Confirm before closing an app", ["confirm_risky"]), ("Full-screen HUD when I call Talos", ["hud", "enabled"]),
                           ("Say \"Yes?\" when I say just the name", ["wake_ack"])):
            v.addWidget(self.check(text, path))
        v.addWidget(button("All settings", "Voice & language"))
        g.addWidget(f, 2, 0, 1, 2)

        f, v = self.card("Recent actions")
        v.addWidget(label("act", rich=False))
        v.addWidget(button("Activity", "Activity"))
        g.addWidget(f, 2, 2)
        lay.addLayout(g)
        lay.addStretch()
        self.refresh_status()
        return w

    def refresh_home(self):
        """Once a second while the panel is open: the live state shown on the Home cards."""
        if not self.isVisible() or not self.h:
            return
        c, H = self.cfg(), self.h
        p, mic = c["permissions"], self.ctl.mic
        state = ("Off: allow it in Permissions", False) if not p["mic"] else ("Not started", False) if mic is None else \
            ("Muted", False) if mic.user_muted else ("Listening for your name", True)
        cam = ", ".join(n for n in ("hand", "eyes") if c[n]["enabled"])
        n_on = sum(bool(v) for v in p.values())
        H["who"].setText(c["user_name"] or getpass.getuser())
        H["w_mic"].setText(dot("Microphone: " + state[0], state[1]))
        H["w_cam"].setText(dot("Camera control: " + (cam or "off"), bool(cam)))
        H["w_perm"].setText(dot(f"{n_on} of {len(p)} permissions on", n_on > 0))
        H["w_ai"].setText(dot("Assistant name: " + c["name"], True))
        H["mic"].setText(dot(state[0], state[1]))
        H["mic_bar"].setValue(int(min(1.0, self.ctl.level * 4) * 100))
        H["ai"].setText(html.escape(f"Brain: {c['ollama_model']} (local)\nSpeech: whisper {c['whisper_model']}\nScreen: {c['screen_mode']}\n"
                                    f"Personality: {c['persona']}").replace("\n", "<br>"))
        H["perm"].setText(f"{n_on} of {len(p)} on.<br>Online voices: <b>{'ON, speech goes to Microsoft' if p['online_voice'] else 'off'}</b>")
        rows = audit.recent(3)
        H["act"].setText("\n".join(f"{r['t'][11:16]}  {r['action']}  ({r['route']})" for r in rows) or "Nothing yet.")

    def refresh_status(self, track=""):
        c = self.cfg()
        on = [n for n, k in (("hand control", "hand"), ("eye control", "eyes")) if c[k]["enabled"]]
        self.status.setText(f"Camera control: {', '.join(on) or 'off'}" + (f"\n{track}" if track else ""))

    def voice(self):
        w, lay = self.page("Voice & language")
        f = QFormLayout()
        f.addRow("Language", self.combo(["auto", "en", "hi", "te"], ["stt_language"]))
        f.addRow("Speech model", self.combo(["tiny", "base", "small", "medium"], ["whisper_model"]))
        sp = QSpinBox()
        sp.setRange(0, 30)
        sp.setValue(self.cfg()["follow_up_seconds"])
        sp.valueChanged.connect(lambda v: self.set(["follow_up_seconds"], v))
        f.addRow("Follow-up window (s)", sp)
        lay.addLayout(f)
        lay.addWidget(self.check("Tap Ctrl 3 times to open the typed chat", ["chat", "hotkey"]))
        lay.addWidget(self.check("Speak chat replies aloud (off = silent text)", ["chat", "speak"]))
        lay.addWidget(self.check("Say \"Yes?\" when I say just the name", ["wake_ack"]))
        lay.addWidget(self.check("Show the full-screen HUD when I call Talos (switch off if the screen ever turns black)", ["hud", "enabled"]))
        lay.addWidget(self.check("Ask me to confirm before closing an app or window", ["confirm_risky"]))
        lay.addWidget(self.check("Esc cancels listening (apps only lose Esc while Talos is listening, thinking or speaking)", ["esc_cancel"]))
        lay.addWidget(self.check("Greet me when Talos starts or the laptop wakes up", ["greet"]))
        ue = QLineEdit(self.cfg()["user_name"])
        ue.setPlaceholderText("Your name for greetings (empty = your Windows user name)")
        ue.editingFinished.connect(lambda: self.set(["user_name"], ue.text().strip()))
        lay.addWidget(ue)
        g = QGroupBox("Assistant name")
        gl = QVBoxLayout(g)
        self.name_edit = QLineEdit(self.cfg()["name"])
        gl.addWidget(self.name_edit)
        self.name_out = QLabel("Changing the name means saying it 5 times so Talos learns how you pronounce it.")
        self.name_out.setWordWrap(True)
        b1, b2 = QPushButton("Change name (record 5 times)"), QPushButton("Test name pronunciation")
        b1.clicked.connect(self.rename)
        b2.clicked.connect(lambda: self.run_check("name", self.name_out))
        gl.addWidget(b1)
        gl.addWidget(b2)
        gl.addWidget(self.name_out)
        lay.addWidget(g)
        m = QPushButton("Test microphone")
        self.mic_out = QLabel("")
        self.mic_out.setWordWrap(True)
        m.clicked.connect(lambda: self.run_check("mic", self.mic_out))
        lay.addWidget(m)
        lay.addWidget(self.mic_out)
        lay.addStretch()
        return w

    def rename(self):
        if self.need("mic"):
            name = self.name_edit.text().strip().lower()
            self.run_bg(self.name_out, lambda say: self.ctl.rename(name, say))

    def run_check(self, kind, label):
        need = {"hand": ("camera",), "eyes": ("camera",), "gaze": ("camera",), "name": ("mic",), "mic": ("mic",)}[kind]
        if self.need(*need):
            self.run_bg(label, lambda say: self.ctl.check(kind, say))

    def personas(self):
        w, lay = self.page("Personas", "Pick a personality, a male or female voice and a tone. Save it, then use it.")
        self.plist = QListWidget()
        self.plist.setMaximumHeight(120)
        lay.addWidget(self.plist)
        f = QFormLayout()
        self.p_name, self.p_pers = QLineEdit(), QComboBox()
        self.p_pers.addItems(list(profiles.PERSONALITIES) + ["custom"])
        self.p_gender, self.p_tone, self.p_voice = QComboBox(), QComboBox(), QComboBox()
        self.p_gender.addItems(["female", "male"])
        self.p_tone.addItems(list(profiles.TONES))
        self.p_style = QPlainTextEdit()
        self.p_style.setMaximumHeight(70)
        self.p_style.setPlaceholderText("Custom: describe how it should talk")
        for lbl, wd in (("Name", self.p_name), ("Personality", self.p_pers), ("Voice type", self.p_gender),
                        ("English voice", self.p_voice), ("Tone", self.p_tone), ("Your own style", self.p_style)):
            f.addRow(lbl, wd)
        lay.addLayout(f)
        self.p_gender.currentTextChanged.connect(self.fill_voices)
        self.fill_voices()
        row = QHBoxLayout()
        for lbl, fn in (("Preview voice", self.p_preview), ("Save", self.p_save), ("Use selected", self.p_use)):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.p_out = QLabel("")
        lay.addWidget(self.p_out)
        self.fill_personas()
        lay.addStretch()
        return w

    def fill_personas(self):
        self.plist.clear()
        cur = self.cfg()["persona"]
        for n in self.ctl.personas():
            self.plist.addItem(("* " if n == cur else "  ") + n)

    def fill_voices(self):
        self.p_voice.clear()
        for v, lbl in profiles.voices_for("en", self.p_gender.currentText(), self.ctl.voices_live()):
            self.p_voice.addItem(lbl, v)

    def p_build(self):
        custom = self.p_pers.currentText() == "custom"
        return profiles.build_persona(self.p_name.text().strip().lower(), None if custom else self.p_pers.currentText(),
                                      self.p_gender.currentText(), self.p_tone.currentText(), self.p_voice.currentData(),
                                      style=self.p_style.toPlainText().strip() if custom else None, live=self.ctl.voices_live())

    def p_preview(self):
        try:
            p = self.p_build() if self.p_name.text().strip() else {**core.load_persona(self.cfg()["persona"])}
        except ValueError as e:
            self.p_out.setText(str(e))
            return
        threading.Thread(target=self.ctl.preview_voice, args=(p,), daemon=True).start()

    def p_save(self):
        try:
            p = self.p_build()
            self.ctl.save_persona(p)
            self.p_out.setText(f"Saved '{p['name']}'.")
        except ValueError as e:
            self.p_out.setText(str(e))
        self.fill_personas()

    def p_use(self):
        it = self.plist.currentItem()
        if it:
            self.ctl.use_persona(it.text()[2:])
            self.fill_personas()
            self.refresh_status()

    def autos(self):
        w, lay = self.page("Automations", "All start OFF. Switch on what you want. Add your own as JSON files in the 'automations' folder of your Talos data.")
        for a in self.ctl.autos():
            row = QHBoxLayout()
            c = QCheckBox(a["name"])
            c.setToolTip(a["description"])
            c.setChecked(bool(self.cfg()["automations"].get(a["id"], {}).get("enabled")))
            c.toggled.connect(lambda v, i=a["id"]: self.set(["automations", i], {**self.cfg()["automations"].get(i, {"last_run": ""}), "enabled": v}))  # in place: the scheduler shares this dict
            d = QLabel(a["description"])
            d.setWordWrap(True)
            b = QPushButton("Run now")
            b.clicked.connect(lambda _=0, x=a: self.ctl.run_auto(x))
            col = QVBoxLayout()
            col.addWidget(c)
            col.addWidget(d)
            row.addLayout(col, 1)
            row.addWidget(b)
            lay.addLayout(row)
        g = QGroupBox("Mail report settings")
        f = QFormLayout(g)
        e1, e2 = QLineEdit(self.cfg()["mail"]["user"]), QLineEdit(self.cfg()["mail"]["host"])
        e1.setPlaceholderText("you@gmail.com")
        e1.editingFinished.connect(lambda: self.set(["mail", "user"], e1.text().strip()))
        e2.editingFinished.connect(lambda: self.set(["mail", "host"], e2.text().strip()))
        f.addRow("Email address", e1)
        f.addRow("IMAP server", e2)
        f.addRow(QLabel("Gmail needs 2-step verification and an app password (not your normal password). "
                        "Talos asks for it each time and never stores it."))
        lay.addWidget(g)
        lay.addStretch()
        return w

    def handeyes(self):
        w, lay = self.page("Hand & eyes")
        lay.addWidget(self.check("Hand control (cursor follows your pointing finger)", ["hand", "enabled"], self.after_track))
        lay.addWidget(self.check("Eye control (blink actions; choose what they do below)", ["eyes", "enabled"], self.after_track))
        lay.addWidget(self.check("Eye cursor (experimental): the cursor follows where my eyes look (calibrate below first)", ["eyes", "gaze"], self.after_track))
        h = QLabel(PINCH_HELP)
        h.setWordWrap(True)
        lay.addWidget(h)
        f = QFormLayout()
        f.addRow("Long blink does", self.combo(EYE_ACTIONS, ["eyes", "long"]))
        f.addRow("Double blink does", self.combo(EYE_ACTIONS, ["eyes", "double"]))
        for lbl, k in (("Swipe left (open hand)", "swipe_left"), ("Swipe right (open hand)", "swipe_right"), ("Swipe up (open hand)", "swipe_up"),
                       ("Swipe down (open hand)", "swipe_down"), ("Thumb + ring finger touch", "ring_pinch"), ("Thumb + little finger touch", "pinky_pinch")):
            f.addRow(lbl, self.combo(EYE_ACTIONS, ["custom", k]))
        for lbl, path, lo, hi in (("Cursor smoothing", ["hand", "smooth"], 0, 30), ("Scroll speed", ["hand", "scroll_speed"], 3, 30)):
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(int(getp(self.cfg(), path) * 10))
            s.valueChanged.connect(lambda v, p=path: self.set(p, v / 10))
            f.addRow(lbl, s)
        lay.addLayout(f)
        row = QHBoxLayout()
        self.he_out = QLabel("Run the tests: Talos watches you do each gesture, tells you if it works, and tunes itself to you.")
        self.he_out.setWordWrap(True)
        for lbl, kind in (("Test & calibrate hand", "hand"), ("Test & calibrate eyes", "eyes"), ("Calibrate eye cursor (9 dots)", "gaze")):
            b = QPushButton(lbl)
            b.clicked.connect(lambda _=0, k=kind: self.run_check(k, self.he_out))
            row.addWidget(b)
        lay.addLayout(row)
        lay.addWidget(self.he_out)
        lay.addStretch()
        return w

    def gestures_page(self):
        w, lay = self.page("Your gestures", "Teach Talos a hand pose and choose what it does. Hold the pose for half a second to use it (Hand control must be on).")
        self.glist = QListWidget()
        self.glist.setMaximumHeight(150)
        lay.addWidget(self.glist)
        f = QFormLayout()
        self.g_name = QLineEdit()
        self.g_name.setPlaceholderText("e.g. thumbs up")
        self.g_act = QComboBox()
        self.g_act.addItems([a for a in EYE_ACTIONS if a != "none"])
        f.addRow("Gesture name", self.g_name)
        f.addRow("Does", self.g_act)
        lay.addLayout(f)
        self.g_out = QLabel("Pick a pose that isn't pointing, two fingers, an open palm or a pinch (those are used for control): thumbs up, fist, rock sign, three fingers, shaka.")
        self.g_out.setWordWrap(True)
        row = QHBoxLayout()
        b1, b2 = QPushButton("Teach: record my pose (3 s)"), QPushButton("Delete selected")
        b1.clicked.connect(self.teach)
        b2.clicked.connect(self.del_gesture)
        row.addWidget(b1)
        row.addWidget(b2)
        lay.addLayout(row)
        lay.addWidget(self.g_out)
        lay.addStretch()
        self.fill_gestures()
        t = QTimer(w)  # the teach runs in the background: keep the list current
        t.timeout.connect(self.fill_gestures)
        t.start(1000)
        return w

    def fill_gestures(self):
        rows = [f'{x["name"]}  ->  {x["action"]}' for x in self.cfg()["gestures"]]
        if rows != [self.glist.item(i).text() for i in range(self.glist.count())]:
            self.glist.clear()
            self.glist.addItems(rows)

    def teach(self):
        name, act = self.g_name.text().strip().lower(), self.g_act.currentText()
        if self.need("camera"):
            self.run_bg(self.g_out, lambda say: self.ctl.teach_gesture(name, act, say))

    def del_gesture(self):
        if (it := self.glist.currentItem()):
            self.ctl.delete_gesture(it.text().split("  ->  ")[0])
            self.fill_gestures()

    def after_track(self):
        c = self.cfg()
        if (c["hand"]["enabled"] or c["eyes"]["enabled"]) and not (c["permissions"]["camera"] and c["permissions"]["control"]):
            self.need("camera", "control")
        self.refresh_status()

    def perms(self):
        w, lay = self.page("Permissions", "Everything starts OFF. Talos only does what you allow here; change it any time.")
        boxes = {}
        allb = QPushButton("Allow everything (mic, camera, mouse/keyboard, open apps, screen)")
        allb.clicked.connect(lambda: [c.setChecked(True) for k, c in boxes.items() if k not in ("mail", "online_voice")])
        lay.addWidget(allb)
        for k, (lbl, why) in PERMS.items():
            c = boxes[k] = self.check(lbl, ["permissions", k], self.refresh_status)
            d = QLabel("    " + why)
            d.setWordWrap(True)
            lay.addWidget(c)
            lay.addWidget(d)
        lay.addStretch()
        return w

    def privacy(self):
        w, lay = self.page("Privacy & data", "Your data lives in one folder (on the pendrive if you run from it). Nothing is uploaded by Talos itself.")
        t = QLabel("What leaves this PC:\n"
                   "  - ONLINE VOICES (only if you allow them): everything Talos SAYS goes to Microsoft's voice service. Switch them off for full privacy.\n"
                   "  - The AI brain (Ollama) runs locally: nothing is sent.\n"
                   "  - Speech recognition runs locally (the model is downloaded once by the setup).\n"
                   "  - Mail report (only if allowed): talks to your mail server to read headers; nothing is deleted.\n"
                   "  - Screen reading (only if allowed): the screenshot goes to the local AI on this PC and is not saved.\n"
                   "  - Web searches open in your browser, so that search goes to Google.\n"
                   "  - Talos watches key presses system-wide only to notice the dictation key and Ctrl x3. It does not record what you type.")
        t.setWordWrap(True)
        lay.addWidget(t)
        b1, b2 = QPushButton("Open my data folder"), QPushButton("Delete my voice (name) data")
        b1.clicked.connect(self.ctl.open_data)
        b2.clicked.connect(lambda: QMessageBox.question(self, "Delete", "Delete your saved name voice data? You'll need to enrol again.") == QMessageBox.Yes and self.ctl.delete_voice_data())
        lay.addWidget(b1)
        lay.addWidget(b2)
        lay.addStretch()
        return w

    def activity_page(self):
        w, lay = self.page("Activity", "What Talos may do right now, and what it did. The history is kept only in this Talos data folder (last 500 actions).")
        self.act_out = QTextBrowser()
        b, c = QPushButton("Refresh"), QPushButton("Clear history")
        b.clicked.connect(self.fill_activity)
        c.clicked.connect(lambda: (audit.clear(), self.fill_activity()))
        lay.addWidget(b)
        lay.addWidget(c)
        lay.addWidget(self.act_out, 1)
        return w

    def fill_activity(self):
        cfg, mic = self.cfg(), self.ctl.mic
        yes = lambda k: "ON " if cfg["permissions"].get(k) else "off"
        lines = ["PERMISSIONS ON THIS PC"] + [f"  [{yes(k)}] {PERMS[k][0]}" for k in PERMS]
        lines += ["", "LIVE STATE",
                  "  Microphone: " + ("not started" if mic is None else "muted" if mic.user_muted else "listening"),
                  "  Camera tracking: " + (", ".join(n for n in ("hand", "eyes") if cfg[n]["enabled"]) or "off"),
                  f"  AI model: {cfg['ollama_model']} (local)   Speech: whisper {cfg['whisper_model']}   Screen reading: {cfg['vision_model']} ({cfg['screen_mode']})",
                  "", "RECENT ACTIONS (newest last)"]
        rows = audit.recent(40)
        lines += [f"  {r['t']}  [{r['source']}] you: \"{r['heard']}\"  ->  {r['action']}  ({r['route']})  = {r['result']}" for r in rows] or ["  Nothing yet."]
        self.act_out.setPlainText("\n".join(lines))

    def doctor_page(self):
        w, lay = self.page("Doctor", "Checks the microphone, camera, AI, models, permissions and drive, and says exactly what to fix.")
        b = QPushButton("Run the check")
        self.doc_out = QTextBrowser()  # has setText, which run_bg uses
        b.clicked.connect(lambda: self.run_bg(self.doc_out, lambda say: self.ctl.doctor(say)))
        lay.addWidget(b)
        lay.addWidget(self.doc_out, 1)
        return w

    def about(self):
        w, lay = self.page("About Talos", "Talos: a local voice assistant, named for the bronze automaton of Greek myth that guarded Crete. "
                           "It is open about what it does: see Permissions and Privacy. Camera and voice recognition are not perfect; use the tests to tune them.")
        b = QPushButton("Copy the log (to send when something goes wrong)")
        b.clicked.connect(lambda: QApplication.clipboard().setText(logs.tail(300)))
        lay.addWidget(b)
        lay.addStretch()
        return w


class FirstRun(QDialog):
    """Shown once: what Talos can do, and which parts you allow."""

    def __init__(self, cfg):
        super().__init__()
        self.setWindowTitle("Welcome to Talos")
        self.setStyleSheet(DARK + PANEL_QSS)
        lay = QVBoxLayout(self)
        t = QLabel("This is a new PC for your Talos drive. Choose what Talos may do HERE. Everything is off until you allow it; each PC asks separately, "
                   "and you can change this later in the panel.")
        t.setWordWrap(True)
        lay.addWidget(t)
        self.boxes = {}
        for k, (lbl, why) in PERMS.items():
            c = QCheckBox(lbl)
            c.setToolTip(why)
            c.setChecked(False)  # never pre-ticked
            self.boxes[k] = c
            lay.addWidget(c)
            d = QLabel("    " + why)
            d.setWordWrap(True)
            lay.addWidget(d)
        allb = QPushButton("Allow everything (mic, camera, mouse/keyboard, open apps, screen)")  # your click = your consent; mail stays off
        allb.clicked.connect(lambda: [c.setChecked(True) for k, c in self.boxes.items() if k not in ("mail", "online_voice")])
        lay.addWidget(allb)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)

    def result_perms(self):
        return {k: c.isChecked() for k, c in self.boxes.items()}
