"""Run: python test_io.py   Tests brain.py (fake Ollama server), actions.py (stubbed PyAutoGUI) and the CLI."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer

import core

core.HOME = tempfile.mkdtemp()
import brain

# ---------------------------------------------------------------- fake Ollama
seen, mode = [], {"v": "ok"}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append((self.path, body))
        if mode["v"] == "404":
            self.send_response(404)
            self.end_headers()
            return
        if mode["v"] == "garbage":
            out = b"not json"
        else:
            reply = '{"say": "Opening YouTube.", "action": {"type": "open", "arg": "youtube"}}'
            if "format" not in body:  # dictation clean-up call
                reply = "Hello, how are you?"
            out = json.dumps({"message": {"role": "assistant", "content": reply}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
cfg = dict(core.CONFIG_DEFAULTS, ollama_host=f"http://127.0.0.1:{srv.server_port}", ollama_model="test-model")
persona = core.DEFAULT_PERSONAS["butler"]

b = brain.Brain(cfg)
say, action = b.chat("open youtube", persona, "talos", ["butler"])
assert say == "Opening YouTube." and action == {"type": "open", "arg": "youtube"}
path, body = seen[-1]
assert path == "/api/chat" and body["model"] == "test-model" and body["format"] == "json" and body["stream"] is False
assert body["messages"][0]["role"] == "system" and "talos" in body["messages"][0]["content"]
assert body["messages"][-1] == {"role": "user", "content": "open youtube"}
for i in range(10):
    b.chat(f"msg {i}", persona, "talos", [])
assert len(b.history) == 12                                     # history is capped
assert len(seen[-1][1]["messages"]) == 1 + 12 + 1               # system + 12 old + new
assert b.clean("hello um how are you") == "Hello, how are you?"
assert "format" not in seen[-1][1]

mode["v"] = "404"
try:
    b.chat("hi", persona, "talos", [])
    raise SystemExit("404 not reported")
except brain.BrainError as e:
    assert "ollama pull test-model" in str(e)
assert b.clean("keep me") == "keep me"                           # clean() never fails the dictation
mode["v"] = "garbage"
try:
    b.chat("hi", persona, "talos", [])
    raise SystemExit("garbage not reported")
except brain.BrainError:
    pass
srv.shutdown()
srv.server_close()
try:
    brain.Brain(cfg).chat("hi", persona, "talos", [])
    raise SystemExit("dead server not reported")
except brain.BrainError as e:
    assert "Ollama" in str(e)

# ---------------------------------------------------------------- actions with stubs
calls = []
pag = types.SimpleNamespace(
    scroll=lambda n: calls.append(("scroll", n)), press=lambda k: calls.append(("press", k)),
    hotkey=lambda *k: calls.append(("hotkey", k)), screenshot=lambda p: calls.append(("shot", os.path.basename(p))))
clip = {"v": "old clipboard"}
pyp = types.SimpleNamespace(paste=lambda: clip["v"], copy=lambda t: clip.update(v=t))
sys.modules["pyautogui"], sys.modules["pyperclip"] = pag, pyp
import actions
import webbrowser

webbrowser.open = lambda u: calls.append(("web", u))
os.startfile = lambda f: calls.append(("start", f))
os.path.expanduser = lambda p: core.HOME if p == "~" else p      # screenshots go to the temp dir
A = actions.Actions()
V = lambda t, arg="": core.validate_action({"type": t, "arg": arg}, ("butler",))

assert A.run(V("open", "youtube")) is None and calls[-1] == ("web", "https://www.youtube.com")
assert A.run(V("open", "calculator")) is None and calls[-1] == ("start", "calc.exe")
assert A.run(V("search", "చదువు & more")) is None and calls[-1][1].startswith("https://www.google.com/search?q=%E0%B0")
assert "&" not in calls[-1][1].split("q=")[1].replace("%26", "")  # query is URL-encoded
A.run(V("scroll", "down")); assert calls[-1] == ("scroll", -600)
A.run(V("scroll", "up")); assert calls[-1] == ("scroll", 600)
calls.clear(); A.run(V("volume", "up")); assert calls == [("press", "volumeup")] * 5
calls.clear(); A.run(V("volume", "mute")); assert calls == [("press", "volumemute")]
A.run(V("screenshot")); assert calls[-1][0] == "shot" and calls[-1][1].startswith("talos_")
calls.clear(); A.run(V("type", "నమస్కారం")); assert ("hotkey", ("ctrl", "v")) in calls and clip["v"] == "old clipboard"  # restored
del os.startfile                                                  # simulate non-Windows
assert "couldn't open" in A.run(V("open", "notepad"))
assert V("open", "cmd") is None and V("scroller", "weird") is None

got = []
A2 = actions.Actions(on_scroller=lambda arg: got.append(arg))
assert A2.run(V("scroller", "pinch")) is None and A2.run(V("scroller", "off")) is None and got == ["pinch", "off"]
assert "isn't available" in A.run(V("scroller", "blink"))

# permissions: everything is refused (with a spoken reason) until switched on, and nothing runs
cfg = core.load_config()
G = actions.Actions(lambda: cfg)
calls.clear()
for t_, arg in (("open", "youtube"), ("search", "x"), ("scroll", "down"), ("volume", "up"), ("screenshot", ""), ("type", "hi"), ("scroller", "pinch")):
    r = G.run(V(t_, arg))
    assert r and "Permissions" in r, t_
assert calls == []
cfg["permissions"]["open"] = True
assert G.run(V("open", "youtube")) is None and calls[-1] == ("web", "https://www.youtube.com")
assert "Permissions" in G.run(V("scroll", "down")) and calls[-1][0] == "web"

# ---------------------------------------------------------------- CLI persona commands (no extras needed)
env = dict(os.environ, HOME=tempfile.mkdtemp(), USERPROFILE=tempfile.mkdtemp())
run = lambda *a, inp=None: subprocess.run([sys.executable, "app.py", *a], env=env, input=inp, text=True, capture_output=True)
r = run("persona", "list"); assert r.returncode == 0 and "buddy" in r.stdout and "* butler" in r.stdout, r
r = run("persona", "use", "sunny"); assert "Now using sunny" in r.stdout
assert "* sunny" in run("persona", "list").stdout
assert run("persona", "use", "../x").returncode != 0
assert run("persona", "show").returncode != 0
r = run("persona", "new", inp="pirate\nTalks like a salty pirate\n\n\n\n+10%\n-3Hz\n")
assert r.returncode == 0 and "Saved" in r.stdout, r
assert json.loads(run("persona", "show", "pirate").stdout)["pitch"] == "-3Hz"
r = run("persona", "new", inp="bad name!\nstyle text here\n\n\n\n\n\n")
assert r.returncode != 0 and "Not saved" in (r.stderr + r.stdout)
assert run("--help").returncode == 0

print("all io tests passed")
