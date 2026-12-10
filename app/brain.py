"""Talks to a local Ollama server. Nothing leaves your machine."""
import datetime
import json
import urllib.error
import urllib.request

import core


class BrainError(Exception):
    """Message is safe to speak to the user."""


class Brain:
    def __init__(self, cfg):
        self.model, self.host = cfg["ollama_model"], cfg["ollama_host"].rstrip("/")
        self.history = []  # shortcut: in memory only, forgotten on restart

    def _post(self, payload, timeout=180):
        req = urllib.request.Request(
            self.host + "/api/chat", json.dumps(payload).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)["message"]["content"]
        except urllib.error.HTTPError as e:  # Ollama answers 404 when the model isn't pulled
            raise BrainError(f"Ollama returned error {e.code}. Try: ollama pull {self.model}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise BrainError("I can't reach Ollama. Is it running?") from e
        except (KeyError, ValueError, TypeError) as e:
            raise BrainError("Ollama sent a reply I couldn't read.") from e

    def chat(self, text, persona, name, personas):
        """-> (say, action). action is already validated against the whitelist."""
        now = datetime.datetime.now().strftime("%A %d %B %Y, %I:%M %p")
        msgs = [{"role": "system", "content": core.system_prompt(persona, name, now)}]
        msgs += self.history + [{"role": "user", "content": text}]
        raw = self._post({
            "model": self.model, "messages": msgs, "stream": False, "format": "json", "keep_alive": "1h",
            "options": {"temperature": 0.6, "num_predict": 220, "num_ctx": 2048},
        })
        self.history = (self.history + [{"role": "user", "content": text}, {"role": "assistant", "content": raw}])[-12:]
        return core.parse_reply(raw, personas)

    def warm(self):
        """Load the model into RAM now so the first real question isn't the slow one."""
        try:
            self._post({"model": self.model, "messages": [{"role": "user", "content": "hi"}], "stream": False,
                        "keep_alive": "1h", "options": {"num_predict": 1, "num_ctx": 2048}}, timeout=300)
        except BrainError:
            pass

    def clean(self, text):
        """Dictation tidy-up: punctuation and filler words only. Falls back to the raw text."""
        try:
            out = self._post({
                "model": self.model, "stream": False, "options": {"temperature": 0, "num_predict": 400},
                "messages": [
                    {"role": "system", "content": "Fix dictated text: add punctuation and capitals, remove filler "
                     "words (um, uh, like). Keep the same language and meaning. Do not translate or add anything. "
                     "Output only the corrected text."},
                    {"role": "user", "content": text}],
            })
        except BrainError:
            return text
        return out.strip() or text
