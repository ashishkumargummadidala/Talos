"""Run: python test_stt.py   Checks the language-guard in audio.Stt with a fake Whisper model (no mic/model needed)."""
import sys
import threading
import types

import numpy as np

sys.modules["sounddevice"] = types.SimpleNamespace(InputStream=object)  # audio.py imports it at the top
import audio

calls = []


class FakeModel:
    def __init__(self, first_lang):
        self.first = first_lang

    def transcribe(self, a, language=None, **kw):
        calls.append(language)
        lang = language or self.first
        return [types.SimpleNamespace(text=f" text-in-{lang} ")], types.SimpleNamespace(language=lang)


def stt(first):
    s = audio.Stt.__new__(audio.Stt)
    s.m, s.lock = FakeModel(first), threading.Lock()
    return s


x = np.zeros(16000, np.float32)
assert stt("hi").transcribe(x) == ("text-in-hi", "hi") and calls == [None]; calls.clear()      # fine: one pass
assert stt("ur").transcribe(x) == ("text-in-hi", "hi") and calls == [None, "hi"]; calls.clear()  # Urdu -> Hindi, redone
assert stt("kn").transcribe(x) == ("text-in-te", "te") and calls == [None, "te"]; calls.clear()  # Kannada -> Telugu
assert stt("cy").transcribe(x) == ("text-in-en", "en") and calls == [None, "en"]; calls.clear()  # nonsense -> English
assert stt("ur").transcribe(x, lang="en") == ("text-in-en", "en") and calls == ["en"]; calls.clear()  # pinned: no redo
assert stt("en").transcribe(np.zeros(100, np.float32)) == ("", None) and calls == []            # too short: skipped
print("all stt tests passed")
