"""Pendrive awareness: Talos only runs while its drive is plugged in, and treats every PC as new.

The drive carries a marker file (talos.drive, written by Setup). While Talos runs from such a drive, DriveWatch polls for it;
when it disappears (drive pulled, or the marker deleted) Talos shuts itself down. Pure stdlib, unit tested (test_drive.py).
"""
import getpass
import hashlib
import os
import platform
import subprocess
import threading

MARKER = "talos.drive"


def drive_root(home):
    """TALOS_HOME is <drive>\\data, so the drive root is its parent."""
    return os.path.dirname(os.path.abspath(home))


def on_talos_drive(home):
    return os.path.isfile(os.path.join(drive_root(home), MARKER))


def machine_id():
    """Stable id for this PC + Windows user, so permissions granted on one PC never carry over to another."""
    return hashlib.sha256(f"{platform.node()}|{getpass.getuser()}".encode()).hexdigest()[:12]


class DriveWatch:
    def __init__(self, home, on_lost, interval=0.5, misses=2):
        self.path = os.path.join(drive_root(home), MARKER)
        self.on_lost, self.interval, self.misses = on_lost, interval, misses  # misses: ignore one failed check (flaky USB hub)
        self.stop = threading.Event()

    def start(self):
        """False (and nothing runs) when not started from a Talos drive, e.g. while developing."""
        if not os.path.isfile(self.path):
            return False
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        bad = 0
        while not self.stop.wait(self.interval):
            bad = 0 if os.path.isfile(self.path) else bad + 1
            if bad >= self.misses:
                self.on_lost()
                return


def stop_our_ollama():
    """The launcher sets TALOS_OLLAMA_OURS=1 only when it started Ollama itself; a PC's own Ollama is never touched.
    Done from here because after a yanked drive the launcher script is gone and cannot clean up."""
    if os.environ.get("TALOS_OLLAMA_OURS") == "1":
        try:
            subprocess.run(["taskkill", "/im", "ollama.exe", "/f"], capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass
