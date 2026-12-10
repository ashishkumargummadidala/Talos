"""Run: python test_profiles.py"""
import os
import tempfile

import core
import profiles as pr

core.HOME = tempfile.mkdtemp()
p = pr.build_persona("coach-f", "coach", "female", tone="energetic")
assert p["voices"]["en"] == "en-IN-NeerjaNeural" and p["voices"]["hi"] == "hi-IN-SwaraNeural" and p["voices"]["te"] == "te-IN-ShrutiNeural"
assert (p["rate"], p["pitch"]) == ("+16%", "+6Hz")
m = pr.build_persona("sage-m", "sage", "male", tone="deep", en_voice="en-GB-RyanNeural")
assert m["voices"] == {"en": "en-GB-RyanNeural", "hi": "hi-IN-MadhurNeural", "te": "te-IN-MohanNeural"} and m["pitch"] == "-8Hz"
# a voice missing from the installed Edge-TTS is skipped, not used
live = {"en-US-JennyNeural", "hi-IN-SwaraNeural", "te-IN-ShrutiNeural"}
assert pr.build_persona("x", "friend", "female", live=live)["voices"]["en"] == "en-US-JennyNeural"
assert pr.voices_for("en", "male", live) == []
for bad in (dict(name="Bad Name", personality="coach", gender="male"), dict(name="a", personality="nope", gender="male"),
            dict(name="a", personality="coach", gender="other"), dict(name="a", personality="coach", gender="male", tone="x"),
            dict(name="a", personality="coach", gender="male", en_voice="en-US-JennyNeural")):
    try:
        pr.build_persona(**bad)
        raise SystemExit(f"accepted {bad}")
    except ValueError:
        pass
own = pr.build_persona("mine", None, "male", style="Speaks like a pirate, but gives correct answers.")
assert "pirate" in own["style"]
made = pr.install_presets()
assert len(made) == 16 and "coach-f" in core.list_personas() and "minimalist-m" in core.list_personas()
core.save_persona({**core.load_persona("coach-f"), "style": "My edited coach text"})
assert pr.install_presets() == [] and core.load_persona("coach-f")["style"] == "My edited coach text"  # edits survive
for n in core.list_personas():
    core.load_persona(n)  # every preset validates
assert all(v in [x for xs in pr.VOICES.values() for x, _ in xs] for v in {p["voices"]["en"], m["voices"]["en"]})
print("all profile tests passed")
