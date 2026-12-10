"""Run: python test_drive.py"""
import os
import tempfile
import threading

import drive

root = tempfile.mkdtemp()
home = os.path.join(root, "data")
os.makedirs(home)
assert drive.drive_root(home) == root

# not a Talos drive (no marker): nothing starts and nothing fires
fired = threading.Event()
w = drive.DriveWatch(home, fired.set, interval=0.02)
assert not drive.on_talos_drive(home) and w.start() is False and not fired.wait(0.15)

# a Talos drive: stays quiet while the marker is there, fires exactly once when it goes
open(os.path.join(root, drive.MARKER), "w").close()
n = []
w = drive.DriveWatch(home, lambda: n.append(1), interval=0.02)
assert drive.on_talos_drive(home) and w.start() is True
threading.Event().wait(0.2)
assert n == [], "must not fire while the drive is present"
os.remove(os.path.join(root, drive.MARKER))
threading.Event().wait(0.3)
assert n == [1], f"drive removal must fire once, got {n}"

# one failed check (flaky hub) is tolerated
open(os.path.join(root, drive.MARKER), "w").close()
n2 = []
w = drive.DriveWatch(home, lambda: n2.append(1), interval=0.05, misses=2)
w.start()
os.remove(os.path.join(root, drive.MARKER))
threading.Event().wait(0.06)
open(os.path.join(root, drive.MARKER), "w").close()
threading.Event().wait(0.3)
w.stop.set()
assert n2 == [], "a single missed check must not shut Talos down"

# machine id: stable, short, hex
assert drive.machine_id() == drive.machine_id() and len(drive.machine_id()) == 12
int(drive.machine_id(), 16)

# a PC's own Ollama is only stopped when the launcher says it started it
calls = []
drive.subprocess.run = lambda *a, **k: calls.append(a)
os.environ.pop("TALOS_OLLAMA_OURS", None)
drive.stop_our_ollama()
assert not calls
os.environ["TALOS_OLLAMA_OURS"] = "1"
drive.stop_our_ollama()
assert calls and "ollama.exe" in calls[0][0]
print("all drive tests passed")
