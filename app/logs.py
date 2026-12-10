"""One log file (data/talos.log) so a problem on a real PC can be read instead of guessed. Uncaught errors in any thread are written too."""
import logging
import logging.handlers
import os
import sys
import threading

log = logging.getLogger("talos")
_path = None


def setup(home):
    """Start logging to <home>/talos.log (1 MB x 2 files). Safe to call more than once."""
    global _path
    if _path:
        return _path
    os.makedirs(home, exist_ok=True)
    _path = os.path.join(home, "talos.log")
    h = logging.handlers.RotatingFileHandler(_path, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    sys.excepthook = lambda t, v, tb: log.error("Uncaught error", exc_info=(t, v, tb))
    threading.excepthook = lambda a: log.error("Error in thread %s", a.thread.name if a.thread else "?", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    log.info("Talos started (Python %s)", sys.version.split()[0])
    return _path


def tail(n=200):
    """Last n lines of the log, for the 'Copy log' button."""
    try:
        with open(_path, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except (OSError, TypeError):
        return "(no log yet)"
