"""Run: python test_doctor.py   (probes are faked: no Ollama, mic or camera needed)"""
import os
import tempfile

import core
import doctor
import hw
import logs

cfg = core.load_config()
good = {"mic": lambda: ["Mic"], "wake": lambda: True, "ollama": lambda: [cfg["ollama_model"], cfg["vision_model"]], "camera": lambda: True, "ram": lambda: 16.0,
        "drive": lambda: True, "module": lambda n: True, "models": lambda: []}
cfg["permissions"] = {k: True for k in cfg["permissions"]}
r = doctor.run(cfg, good)
assert all(x["ok"] for x in r), [x for x in r if not x["ok"]]
assert doctor.format(r).startswith("Everything looks fine.")

# each failure names a fix
bad = {**good, "mic": lambda: [], "ollama": lambda: None, "camera": lambda: False, "module": lambda n: n != "pynput", "models": lambda: ["hand_landmarker.task"], "ram": lambda: 4.0,
       "drive": lambda: False}
cfg2 = {**cfg, "permissions": {**cfg["permissions"], "mic": False}, "whisper_model": "small"}
r = doctor.run(cfg2, bad)
failed = {x["name"] for x in r if not x["ok"]}
assert {"Permissions", "Microphone", "Ollama (AI brain)", "Camera", "Hand / face models", "F8/F9 keys and Ctrl x3", "Fit for this PC", "Talos drive"} <= failed, failed
assert all(x["fix"] for x in r if not x["ok"]) and "FIX" in doctor.format(r)
assert "Permissions: OFF: mic" in doctor.format(r)
# a model that is missing from Ollama's list is reported
r = doctor.run(cfg, {**good, "ollama": lambda: ["other:1b"]})
assert not [x for x in r if x["name"] == "AI model"][0]["ok"]

# hardware tiers; only shipped defaults are replaced, never a model you chose
assert hw.recommend(4)["ollama_model"] == "qwen2.5:1.5b" and hw.recommend(16)["whisper_model"] == "small" and hw.ram_gb() > 0
c = dict(core.CONFIG_DEFAULTS)
assert hw.apply(c, hw.recommend(4)) and c["whisper_model"] == "base" and c["ollama_model"] == "qwen2.5:1.5b"
c = {**core.CONFIG_DEFAULTS, "whisper_model": "medium"}
hw.apply(c, hw.recommend(4))
assert c["whisper_model"] == "medium"

# log file: written, tailed, uncaught thread errors recorded
d = tempfile.mkdtemp()
path = logs.setup(d)
logs.log.info("hello")
import threading
t = threading.Thread(target=lambda: 1 / 0, name="boom")
t.start()
t.join()
txt = logs.tail(50)
assert path.endswith("talos.log") and "hello" in txt and "ZeroDivisionError" in txt and "boom" in txt
print("all doctor tests passed")
