"""Voice / personality / tone choices for the persona editor. Pure logic (test_profiles.py).
Voice names are Edge-TTS voices as I know them; the app checks them against the live list (`python app.py voices`)
and hides any that your Edge-TTS version doesn't have, so a wrong name can't break speech."""
import core

VOICES = {  # (language, gender) -> [(voice, label)]
    ("en", "female"): [("en-IN-NeerjaNeural", "Neerja (India)"), ("en-GB-SoniaNeural", "Sonia (British)"),
                       ("en-US-JennyNeural", "Jenny (US)"), ("en-US-AriaNeural", "Aria (US)"),
                       ("en-AU-NatashaNeural", "Natasha (Australian)")],
    ("en", "male"): [("en-IN-PrabhatNeural", "Prabhat (India)"), ("en-GB-RyanNeural", "Ryan (British)"),
                     ("en-US-GuyNeural", "Guy (US)"), ("en-US-AndrewNeural", "Andrew (US)"),
                     ("en-AU-WilliamNeural", "William (Australian)")],
    ("hi", "female"): [("hi-IN-SwaraNeural", "Swara")], ("hi", "male"): [("hi-IN-MadhurNeural", "Madhur")],
    ("te", "female"): [("te-IN-ShrutiNeural", "Shruti")], ("te", "male"): [("te-IN-MohanNeural", "Mohan")],
}

TONES = {  # edge-tts prosody: rate / pitch
    "calm": ("-8%", "-2Hz"), "natural": ("+0%", "+0Hz"), "bright": ("+8%", "+4Hz"),
    "energetic": ("+16%", "+6Hz"), "deep": ("-4%", "-8Hz"),
}

PERSONALITIES = {
    "butler": "Calm, formal, dry-witted butler. Says 'sir' or 'ma'am' sparingly. Precise and brief.",
    "friend": "Warm, quick and friendly. Encouraging, light humour, casual wording.",
    "buddy": "Casual, jokey friend who talks like a college mate. Short, playful sentences.",
    "coach": "Motivating coach. Direct, positive and action-focused; pushes the user to finish what they started.",
    "study-buddy": "Patient tutor for a college student. Explains simply first, then gives the exam-ready answer.",
    "sage": "Thoughtful and unhurried, like a wise mentor. Gives perspective, speaks in short measured sentences.",
    "comedian": "Playful stand-up comic. Light, clean jokes, but always gives the real answer too.",
    "minimalist": "Extremely brief. Answers in as few words as possible. No small talk.",
}


def voices_for(lang, gender, live=None):
    """Catalog voices for a language and gender, limited to those the installed Edge-TTS really offers (live = set of names)."""
    return [(v, lbl) for v, lbl in VOICES.get((lang, gender), []) if live is None or v in live]


def build_persona(name, personality, gender, tone="natural", en_voice=None, style=None, live=None):
    """-> a validated persona dict. personality is a preset key; style overrides the text (your own description)."""
    if gender not in ("male", "female"):
        raise ValueError("gender must be male or female")
    if tone not in TONES:
        raise ValueError(f"tone must be one of {', '.join(TONES)}")
    if style is None:
        if personality not in PERSONALITIES:
            raise ValueError(f"personality must be one of {', '.join(PERSONALITIES)} (or give your own style text)")
        style = PERSONALITIES[personality]
    pick = lambda lang: (voices_for(lang, gender, live) or voices_for(lang, gender))[0][0]
    voices = {lang: pick(lang) for lang in core.LANGS}
    if en_voice:
        if en_voice not in [v for v, _ in voices_for("en", gender)]:
            raise ValueError(f"{en_voice} is not a known {gender} English voice")
        voices["en"] = en_voice
    rate, pitch = TONES[tone]
    return core.validate_persona({"name": name, "style": style, "voices": voices, "rate": rate, "pitch": pitch})


def install_presets():
    """Save one ready-made persona per personality (female and male variants), without overwriting ones you edited."""
    made = []
    for key in PERSONALITIES:
        for gender in ("female", "male"):
            n = f"{key}-{gender[0]}"
            if n not in core.list_personas():
                core.save_persona(build_persona(n, key, gender, tone="calm" if key in ("butler", "sage") else "natural"))
                made.append(n)
    return made
