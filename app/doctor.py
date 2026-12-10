"""'Doctor': checks everything Talos needs and says plainly what is wrong and how to fix it. Probes are injectable so it is unit tested."""
import importlib.util
import os

import core
import hw


def _try(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def real_probes(cfg):
    import urllib.request, json

    def ollama():
        with urllib.request.urlopen(cfg["ollama_host"].rstrip("/") + "/api/tags", timeout=3) as r:
            return [m["name"] for m in json.load(r)["models"]]

    def mic():
        import sounddevice as sd
        return [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]

    def camera():
        import cv2
        c = cv2.VideoCapture(0)
        ok = c.isOpened()
        c.release()
        return ok

    return {
        "ollama": lambda: _try(ollama), "mic": lambda: _try(mic, []), "camera": lambda: _try(camera, False),
        "ram": hw.ram_gb, "wake": lambda: core.Wake.load() is not None,
        "drive": lambda: os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(core.HOME)), "talos.drive")),
        "module": lambda n: importlib.util.find_spec(n) is not None,
        "models": lambda: [n for n in ("hand_landmarker.task", "face_landmarker.task") if not os.path.exists(os.path.join(core.HOME, "models", n))],
    }


def run(cfg, p=None):
    """-> [{"name", "ok", "detail", "fix"}]"""
    p = p or real_probes(cfg)
    out = []
    add = lambda name, ok, detail, fix="": out.append({"name": name, "ok": bool(ok), "detail": detail, "fix": "" if ok else fix})
    perm = cfg["permissions"]
    off = [k for k in ("mic", "camera", "control", "open") if not perm.get(k)]
    add("Permissions", not off, "all basic permissions are on" if not off else "OFF: " + ", ".join(off) + ". Talos cannot use what is off",
        "Tray icon > Open Talos panel > Permissions > Allow everything")
    mics = p["mic"]()
    add("Microphone", bool(mics), f"found: {mics[0]}" if mics else "no input device found",
        "Plug in or enable a microphone (Windows Settings > Privacy > Microphone must allow desktop apps)")
    add("Wake name", p["wake"](), f'"{cfg["name"]}" is enrolled' if p["wake"]() else "no name yet (you can still hold F8 and speak)",
        "Panel > Voice & language > Change name")
    tags = p["ollama"]()
    add("Ollama (AI brain)", tags is not None, "running" if tags is not None else "not reachable",
        "Start Talos with 'Start Talos.bat' (it starts Ollama), or run Setup again")
    if tags is not None:
        add("AI model", any(t.split(":")[0] == cfg["ollama_model"].split(":")[0] and (":" not in cfg["ollama_model"] or t == cfg["ollama_model"]) for t in tags),
            cfg["ollama_model"] + " is installed" if tags else "no models installed", f"Run Setup again, or: ollama pull {cfg['ollama_model']}")
        if perm.get("screen"):
            add("Screen-reading model", cfg["vision_model"] in tags, cfg["vision_model"] + (" is installed" if cfg["vision_model"] in tags else " is missing"),
                f"Run Setup and answer Y to screen reading, or: ollama pull {cfg['vision_model']}")
    add("Screen text reader (OCR)", p["module"]("rapidocr_onnxruntime"), "installed: fast screen reading" if p["module"]("rapidocr_onnxruntime") else "not installed: screen reading uses the slow picture model",
        "pip install rapidocr-onnxruntime (needs internet), or run Setup again")
    if perm.get("camera") or cfg["hand"]["enabled"] or cfg["eyes"]["enabled"]:
        add("Camera", p["camera"](), "opens fine" if p["camera"]() else "cannot be opened",
            "Close other apps using the camera; Windows Settings > Privacy > Camera must allow desktop apps")
        missing = p["models"]()
        add("Hand / face models", not missing, "present" if not missing else "missing: " + ", ".join(missing), "Run Setup again")
    for mod, what in (("pyautogui", "mouse and keyboard control"), ("pynput", "F8/F9 keys and Ctrl x3"), ("faster_whisper", "speech recognition")):
        add(what, p["module"](mod), "installed" if p["module"](mod) else mod + " is missing", "Run Setup again")
    rec, ram = hw.recommend(p["ram"]()), p["ram"]()
    heavy = ram < 6 and (cfg["whisper_model"] in ("small", "medium") or cfg["ollama_model"] != rec["ollama_model"])
    add("Fit for this PC", not heavy, f'{rec["why"]}: models are suitable' if not heavy else f'{rec["why"]}: too little RAM for "{cfg["whisper_model"]}" + "{cfg["ollama_model"]}"',
        f'Use whisper "{rec["whisper_model"]}" (panel > Voice & language) and: ollama pull {rec["ollama_model"]}, then set it as the model')
    add("Talos drive", p["drive"](), "marker found: Talos stops if the drive is removed" if p["drive"]() else "not running from a Talos drive (no removal protection)",
        "Run Setup from the pendrive so it writes talos.drive")
    return out


def format(results):
    bad = [r for r in results if not r["ok"]]
    lines = [f'{"OK " if r["ok"] else "FIX"}  {r["name"]}: {r["detail"]}' + (f'\n       -> {r["fix"]}' if r["fix"] else "") for r in results]
    head = "Everything looks fine." if not bad else f"{len(bad)} thing(s) need attention (marked FIX):"
    return head + "\n\n" + "\n".join(lines)
