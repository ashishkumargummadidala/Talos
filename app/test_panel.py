"""Run: python test_panel.py   Builds the whole panel against a do-nothing Qt (no PySide6 needed) so typos and wrong names in the panel code fail here, not on your PC.
It checks the Home page logic; how it LOOKS can only be judged on a real screen."""
import sys
import tempfile
import types
from unittest.mock import MagicMock


class D:
    def __init__(self, *a, **k):
        self.a = a

    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return D()

    def __call__(self, *a, **k):
        return D()

    def __or__(self, o):
        return D()

    def __iter__(self):
        return iter(())

    def __int__(self):
        return 0

    __index__ = __int__

    def __bool__(self):
        return True

    def __lt__(self, o):
        return False


class Meta(type):
    def __getattr__(c, n):  # Qt.PlainText, QFrame.NoFrame ... any class attribute
        if n.startswith("__"):
            raise AttributeError(n)
        return D()


class Mod(types.ModuleType):
    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        c = Meta(n, (D,), {})
        setattr(self, n, c)
        return c


for m in ("PySide6", "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets"):
    sys.modules[m] = Mod(m)
import core

core.HOME = tempfile.mkdtemp()
core.ensure_defaults()
import panel

created = []
orig = panel.QLabel


class L(orig):
    def __init__(self, text="", *a):
        super().__init__()
        self.t = text
        created.append(self)

    def setText(self, t):
        self.t = t


panel.QLabel = L
cfg = core.load_config()
ctl = MagicMock()
ctl.cfg.return_value = cfg
ctl.mic.user_muted = False
ctl.level = 0.1
ctl.personas.return_value = []
p = panel.Panel(ctl)
p.isVisible = lambda: True
p.refresh_home()
H = p.h
assert "Microphone: Off" in H["w_mic"].t and "0 of" in H["w_perm"].t
cfg["permissions"]["mic"] = True
cfg["hand"]["enabled"] = True
cfg["user_name"] = "<b>x</b>"
p.refresh_home()
assert "Listening" in H["mic"].t and "hand" in H["w_cam"].t and H["who"].t == "<b>x</b>"
cfg["name"] = "<img src=x>"
p.refresh_home()
assert "<img" not in H["ai"].t and "&lt;" in H["w_ai"].t
assert "<img" not in H["w_ai"].t, "user text is escaped in rich-text labels"
assert "Online voices" in H["perm"].t and "off" in H["perm"].t
assert panel.dot("x", False).count("e5484d") == 1 and "x" in panel.dot("x", False)
print("panel smoke test passed")
