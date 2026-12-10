"""What this PC can comfortably run: picks speech and AI model sizes from RAM. `python hw.py` prints it; `python hw.py --apply` saves it."""
import os
import sys


def ram_gb():
    try:
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong),
                            ("x", ctypes.c_ulonglong)]
            m = MS()
            m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 2 ** 30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (OSError, ValueError, AttributeError):
        return 8.0  # unknown: assume a normal laptop


def recommend(ram, cores=None):
    """-> {"whisper_model", "ollama_model", "why"}. Speech and AI models share RAM with Windows and your apps, so be conservative."""
    cores = cores or os.cpu_count() or 4
    # shortcut: two tiers only; bigger models are too slow on a laptop CPU to feel like an assistant, so there is no third tier
    r = ("base", "qwen2.5:1.5b") if ram < 6 else ("small", "qwen2.5:3b")
    return {"whisper_model": r[0], "ollama_model": r[1], "why": f"{ram:.0f} GB RAM, {cores} CPU threads"}


def apply(cfg, rec):
    """Only replaces the shipped defaults, never a model you chose yourself. -> True if anything changed."""
    import core
    changed = False
    for k in ("whisper_model", "ollama_model"):
        if cfg.get(k) == core.CONFIG_DEFAULTS[k] and rec[k] != cfg[k]:
            cfg[k], changed = rec[k], True
    return changed


if __name__ == "__main__":
    import core
    rec = recommend(ram_gb())
    if "--apply" in sys.argv:
        cfg = core.load_config()
        apply(cfg, rec)
        core.save_config(cfg)
        rec = {**rec, "whisper_model": cfg["whisper_model"], "ollama_model": cfg["ollama_model"]}
    print(f'{rec["whisper_model"]} {rec["ollama_model"]}')
