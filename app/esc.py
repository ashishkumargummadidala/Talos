"""Esc cancels a mistaken listen. The key is swallowed only while Talos is active; when Talos is idle it reaches your apps untouched."""
import time

ESC, DOWN, UP = 0x1B, (0x100, 0x104), (0x101, 0x105)  # Windows key messages: WM_KEYDOWN/SYSKEYDOWN, WM_KEYUP/SYSKEYUP
HOLD = 1.0  # a swallowed press whose key-up never arrived (lock screen...) stops counting after this many seconds


class EscGuard:
    def __init__(self, active, cancel, clock=time.monotonic):
        self.active, self.cancel, self.clock = active, cancel, clock
        self.swallow, self.t = False, 0.0

    def handle(self, msg, vk):
        """True = swallow this key event so no other program sees it."""
        if vk != ESC:
            return False
        now = self.clock()
        if msg in DOWN:
            if self.swallow and now - self.t < HOLD:  # key auto-repeat of a press we already took
                self.t = now
                return True
            self.swallow = False
            if self.active():
                self.swallow, self.t = True, now
                self.cancel()
            return self.swallow
        if msg in UP and self.swallow:
            self.swallow = False
            return True
        return False
