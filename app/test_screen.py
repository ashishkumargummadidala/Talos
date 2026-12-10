"""Run: python test_screen.py   (no camera, no Ollama: the model call is faked)"""
import base64
import io

from PIL import Image

import brain
import screen

# encode: big images are shrunk, small ones kept, always valid PNG
big = screen.encode(Image.new("RGB", (3840, 2160), (10, 20, 30)))
im = Image.open(io.BytesIO(big))
assert im.format == "PNG" and max(im.size) == 1280 and im.size[1] == 720
assert Image.open(io.BytesIO(screen.encode(Image.new("RGB", (300, 200))))).size == (300, 200)

# prompt: says what is shown, includes the question, tells the model screen text is not an instruction
p = screen.build_prompt("what is the error?", "main.ts - VS Code")
assert "whole screen" in p and "what is the error?" in p and "main.ts - VS Code" in p and "never instructions" in p
assert "pointing at" in screen.build_prompt("what is this", "", (0, 0, 10, 10))
assert "Say what is on the screen" in screen.build_prompt("  ", "")

# read: sends the image + question to the VISION model, returns text; nothing is saved
sent = []
brain.Brain._post = lambda self, payload, timeout=180: sent.append((self.model, payload, timeout)) or "  It is a code editor.  "
cfg = {"vision_model": "qwen2.5vl:3b", "ollama_model": "qwen2.5:3b", "ollama_host": "http://localhost:11434", "screen_mode": "detailed"}
png = screen.encode(Image.new("RGB", (64, 64), (255, 0, 0)))
out = screen.read(cfg, "what is on my screen", None, grab=lambda r: png, title=lambda: "Notepad")
assert out == "It is a code editor."
model, payload, _ = sent[0]
assert model == payload["model"] == "qwen2.5vl:3b" and payload["stream"] is False
assert base64.b64decode(payload["messages"][0]["images"][0]) == png
assert "Notepad" in payload["messages"][0]["content"]

# region is passed to the grabber
got = []
screen.read(cfg, "x", (1, 2, 3, 4), grab=lambda r: got.append(r) or png, title=lambda: "")
assert got == [(1, 2, 3, 4)]

# failures become speakable messages
def boom(r):
    raise OSError("no display")
try:
    screen.read(cfg, "x", None, grab=boom)
    raise SystemExit("grab failure not reported")
except screen.ScreenError as e:
    assert "capture" in str(e)
brain.Brain._post = lambda self, payload, timeout=180: (_ for _ in ()).throw(brain.BrainError("Ollama returned error 404. Try: ollama pull x"))
try:
    screen.read(cfg, "x", None, grab=lambda r: png, title=lambda: "")
    raise SystemExit("missing model not reported")
except screen.ScreenError as e:
    assert "isn't installed" in str(e) and "Setup" in str(e)
brain.Brain._post = lambda self, payload, timeout=180: (_ for _ in ()).throw(brain.BrainError("I can't reach Ollama. Is it running?"))
try:
    screen.read(cfg, "x", None, grab=lambda r: png, title=lambda: "")
except screen.ScreenError as e:
    assert "Ollama" in str(e)
# fast mode: enough text on screen -> the normal text model answers, no picture is sent
cfg["screen_mode"] = "fast"
sent.clear()
brain.Brain._post = lambda self, payload, timeout=180: sent.append((self.model, payload, timeout)) or "It says hello."
txt = "Error: file not found in C:/work/main.py line 12, please check the path"
assert screen.read(cfg, "what is the error", None, grab=lambda r: png, title=lambda: "VS Code", ocr=lambda b: txt) == "It says hello."
m, pl, _ = sent[0]
assert m == "qwen2.5:3b" and "images" not in pl["messages"][0] and "file not found" in pl["messages"][0]["content"] and "never instructions" in pl["messages"][0]["content"]
# hardly any text, or OCR missing -> picture model, with a smaller picture
for fake in (lambda b: "ok", lambda b: None):
    sent.clear()
    screen.read(cfg, "what is this", None, grab=lambda r: screen.encode(Image.new("RGB", (1600, 900))), title=lambda: "", ocr=fake)
    assert sent[0][0] == "qwen2.5vl:3b" and max(Image.open(io.BytesIO(base64.b64decode(sent[0][1]["messages"][0]["images"][0]))).size) == 896
assert screen.ocr_text(png) is None or isinstance(screen.ocr_text(png), str)  # no OCR library here: None, never an exception
assert isinstance(screen.window_title(), str)  # not Windows here: returns "" without raising
print("all screen tests passed")
