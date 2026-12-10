"""Instant command understanding with no LLM: English, Hinglish (Roman Hindi), Hindi and Telugu keywords.

Anything not recognised returns None and goes to the LLM instead. Results are (say, action) like Brain.chat,
and the action is checked by core.validate_action, so nothing outside the whitelist can come out of here.
"""
import datetime
import re

import core

_PUNCT = {ord(c): " " for c in ".,!?;:\"“”()[]{}<>|।॥"}  # keeps ' and combining marks (matras) intact

NAMES = {"youtube": "YouTube", "google": "Google", "gmail": "Gmail", "github": "GitHub", "whatsapp": "WhatsApp",
         "calculator": "Calculator", "notepad": "Notepad", "paint": "Paint", "explorer": "File Explorer"}
ALIASES = {
    "youtube": ["youtube", "you tube", "u tube", "यूट्यूब", "यू ट्यूब", "యూట్యూబ్"],
    "google": ["google", "गूगल", "गुगल", "గూగుల్"],
    "gmail": ["gmail", "g mail", "जीमेल", "జీమెయిల్", "జిమెయిల్"],
    "github": ["github", "git hub", "गिटहब", "గిట్‌హబ్"],
    "whatsapp": ["whatsapp", "whats app", "व्हाट्सएप", "वॉट्सऐप", "व्हाट्सऐप", "వాట్సాప్"],
    "calculator": ["calculator", "कैलकुलेटर", "కాలిక్యులేటర్"],
    "notepad": ["notepad", "note pad", "नोटपैड"],
    "paint": ["paint", "पेंट"],
    "explorer": ["file explorer", "explorer", "फाइल एक्सप्लोरर"],
}
OPEN = ["open", "launch", "start", "run", "go to", "kholo", "khol", "kholiye", "kholna", "chalu",
        "खोलो", "खोल", "खोलिए", "खोलना", "ओपन", "चालू", "తెరువు", "తెరవండి", "తెరవు", "ఓపెన్"]
SEARCH = ["search", "look up", "lookup", "find", "dhundo", "khojo", "सर्च", "खोजो", "खोज", "ढूंढो", "ढूँढो",
          "ढूंढ", "సెర్చ్", "వెతుకు", "వెతకండి", "వెతుకు"]
SKIP_PHRASES = ["के बारे में", "ke baare mein", "ke bare mein", "గురించి"]
SKIP_WORDS = {"for", "about", "on", "the", "please", "pls", "karo", "kar", "do", "kijiye", "ke", "baare", "mein",
              "करो", "करें", "कर", "दो", "कीजिए", "కీజిए", "చేయి", "చేయండి", "చేయు", "इंटरनेट", "पर", "google", "web", "online"}
APP_FILLER = {"go", "app", "application", "program", "software", "my", "a", "and", "to", "up", "me", "now", "ko", "ek", "mera"}
CLOSE = {"close", "quit", "exit"}
CLOSE_END = ("band karo", "band kar do", "band kijiye", "बंद करो", "बंद कर दो")
SENTENCE_WORDS = {"is", "are", "was", "were", "about", "that", "this", "what", "how", "why", "who", "when"}  # a sentence, not an app name
SCROLL = ["scroll", "स्क्रॉल", "స్క్రోల్", "page"]
DOWN = ["down", "neeche", "niche", "नीचे", "కిందకి", "కింద"]
UP = ["up", "upar", "ऊपर", "पైకి", "పైకి", "పైన"]
VOLUME = ["volume", "sound", "awaz", "awaaz", "आवाज़", "आवाज", "वॉल्यूम", "వాల్యూమ్", "సౌండ్"]
LOUDER = ["up", "increase", "raise", "louder", "badhao", "बढ़ाओ", "बढ़ा", "बढाओ", "పెంచు", "పెంచండి"]
QUIETER = ["down", "decrease", "lower", "reduce", "quieter", "kam", "घटाओ", "कम", "తగ్గించు", "తగ్గించండి"]
MUTE = ["mute", "म्यूट", "మ్యూట్", "silent"]
SHOT = ["screenshot", "screen shot", "स्क्रीनशॉट", "స్క్రీన్‌షాట్", "స్క్రీన్ షాట్"]
TIME = ["what time", "current time", "time kya", "समय क्या", "टाइम क्या", "టైమ్ ఎంత", "సమయం ఎంత"]

SCREEN_W = ["screen", "स्क्रीन", "స్క్రీన్"]
SCREEN_ASK = ["what", "whats", "what's", "read", "scan", "look", "explain", "describe", "see", "dekho", "dekh", "padho", "padh", "kya", "batao",
              "समझाओ", "पढ़ो", "पढ़", "देखो", "देख", "क्या", "बताओ", "చదువు", "చూడు", "ఏముంది", "ఏం", "ఏమి", "ఏంటి", "చెప్పు"]
POINT = ["what is this", "what's this", "what is that", "what's that", "what is here", "whats this", "whats that", "explain this", "describe this",
         "read this", "look here", "what am i pointing at", "tell me about this", "yeh kya hai", "ye kya hai", "yah kya hai", "ye kya", "isko samjhao",
         "isse samjhao", "ise samjhao", "इसे समझाओ", "यह क्या है", "ये क्या है", "ये क्या", "इसके बारे में बताओ", "ఇది ఏమిటి", "ఇది ఏంటి", "దీన్ని వివరించు", "ఇది చదువు"]
HUD = {"hide": ["dismiss", "hide hud", "hide overlay", "close overlay", "close hud", "go away", "hatao", "हटाओ", "తొలగించు"],
       "repeat": ["read it aloud", "read aloud", "read that aloud", "repeat that", "say that again", "repeat it", "dobara bolo", "phir se bolo", "दोबारा बोलो"],
       "log": ["show log", "show the log", "voice log", "open log", "show history"],
       "clear": ["clear session", "clear log", "clear history"]}
# Voice keyboard shortcuts: only when the whole utterance is the command, so ordinary sentences containing "copy" are left alone
KEY_SAY = {"copy": ["copy", "कॉपी"], "paste": ["paste", "पेस्ट"], "cut": ["cut"], "undo": ["undo", "अनडू"], "redo": ["redo"],
           "select all": ["select all"], "save": ["save", "save file", "save this"], "new tab": ["new tab"], "close tab": ["close tab", "close this tab", "close the tab", "close this page", "close page", "close current tab"],
           "back": ["go back", "back"], "close window": ["close window", "close this window", "close this", "close it", "close that", "close app", "close this app", "close the window", "band karo", "बंद करो"],
           "next tab": ["next tab"], "previous tab": ["previous tab", "last tab"], "reopen tab": ["reopen tab", "reopen closed tab"], "find": ["find", "find on page"], "full screen": ["full screen", "fullscreen"], "forward": ["go forward", "forward"], "enter": ["enter"], "escape": ["escape"],
           "refresh": ["refresh", "refresh page", "reload"], "switch window": ["switch window", "next window"],
           "show desktop": ["show desktop"], "play pause": ["pause", "play", "resume", "pause music", "play music", "resume music", "pause the music", "play pause"],
           "next track": ["next song", "next track", "skip", "skip song", "skip this song"], "previous track": ["previous song", "previous track", "last song"], "minimize": ["minimize", "minimize window"], "maximize": ["maximize", "maximize window"]}

NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30,
       "forty": 40, "sixty": 60, "a": 1, "an": 1, "half": 0.5}
UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}


def _timer(t):
    """'set a timer for 5 minutes', 'remind me in half an hour to stretch', '10 minute timer' -> 'seconds' or 'seconds|label', else None."""
    if not re.search(r"\b(timer|remind me|reminder|alarm)\b", t):
        return None
    if h := re.search(r"\bhalf an? (hour|minute)\b", t):
        secs = int(0.5 * UNITS[h.group(1)])
    elif m := re.search(r"\b(\d+(?:\.\d+)?|" + "|".join(NUM) + r")\s*(second|sec|minute|min|hour|hr)s?\b", t):
        secs = int((float(m.group(1)) if m.group(1)[0].isdigit() else NUM[m.group(1)]) * UNITS[m.group(2)])
    else:
        return None
    label = re.search(r"\bto ([\w ,.'-]{2,60})$", t)
    return f"{secs}|{label.group(1)}" if label and "remind" in t else str(secs)


SAY = {
    "timer": {"en": "Timer set.", "hi": "टाइमर सेट हो गया।", "te": "టైమర్ సెట్ అయింది."},
    "note": {"en": "Noted.", "hi": "नोट कर लिया।", "te": "నోట్ చేశాను."},
    "open": {"en": "Opening {}.", "hi": "{} खोला जा रहा है।", "te": "{} తెరుస్తున్నాను."},
    "close": {"en": "Closing {}.", "hi": "{} बंद किया जा रहा है।", "te": "{} మూసివేస్తున్నాను."},
    "search": {"en": "Searching for {}.", "hi": "{} खोजा जा रहा है।", "te": "{} కోసం వెతుకుతున్నాను."},
    "shot": {"en": "Screenshot saved.", "hi": "स्क्रीनशॉट सेव हो गया।", "te": "స్క్రీన్‌షాట్ సేవ్ అయింది."},
    "time": {"en": "It is {}.", "hi": "अभी समय {} है।", "te": "ఇప్పుడు సమయం {}."},
    "persona": {"en": "Switched to {}.", "hi": "{} पर बदल गया।", "te": "{} కి మారాను."},
    "screen": {"en": "Looking at your screen.", "hi": "स्क्रीन देख रहा हूँ।", "te": "స్క్రీన్ చూస్తున్నాను."},
    "point": {"en": "Point at it, or circle it with your mouse.", "hi": "माउस से उस पर इशारा करें या गोला बनाएँ।",
              "te": "మౌస్‌తో దాన్ని చూపించండి లేదా చుట్టూ తిప్పండి."},
}


def _norm(text):
    return " ".join(text.lower().translate(_PUNCT).split())


def _has(t, words):
    """Whole-word match for Latin words; substring match for Indic scripts (no spaces to rely on)."""
    pt = f" {t} "
    return any((f" {w} " in pt) if w.isascii() else (w in t) for w in words)


def _site(t):
    for key, names in ALIASES.items():
        if _has(t, names):
            return key
    return None


def _clean(q):
    for p in SKIP_PHRASES:
        q = q.replace(p, " ")
    return " ".join(w for w in q.split() if w not in SKIP_WORDS and not _has(w, SEARCH)).strip()


def _query(t):
    m = re.search(r"\b(?:search|look up|lookup|find)\b(?:\s+(?:on\s+)?(?:google|the web|online|internet))?"
                  r"(?:\s+(?:for|about|on))?\s+(.+)", t)
    # "current affairs search karo": nothing useful after the verb, so clean the whole sentence instead
    return (m and _clean(m.group(1))) or _clean(t)


def match(text, personas=(), now=None):
    """-> (say, action) or None. say may be None (silent action)."""
    t = _norm(text)
    if not t:
        return None
    lang = core.detect_lang(text)
    V = lambda a: core.validate_action(a, tuple(personas))
    out = lambda key, *a: SAY[key][lang].format(*a)

    if (tm := _timer(t)) and (a := V({"type": "timer", "arg": tm})):
        return out("timer"), a
    if m := re.match(r"^(?:please )?(?:take a note|note down|note that|note|remember that|remember)\s+(.{2,200})$", t):
        return out("note"), V({"type": "note", "arg": m.group(1)})
    if re.fullmatch(r"(?:read|show|what are|what's in) (?:my )?notes|my notes", t):
        return None, V({"type": "notes", "arg": "read"})
    if m := re.fullmatch(r"(?:set |change |turn )?(?:the )?(?:screen )?brightness(?: to)? ?(up|down|\d{1,3})?(?: percent|%)?|(increase|raise|decrease|lower|reduce) (?:the )?(?:screen )?brightness|brightness (increase|decrease)", t):
        w = m.group(1) or m.group(2) or m.group(3)
        arg = w if w and (w.isdigit() or w in ("up", "down")) else ("up" if w in ("increase", "raise") else "down" if w else None)
        if arg and (a := V({"type": "brightness", "arg": arg})):
            return None, a
    if m := re.match(r"^(?:please )?(?:find|locate|where is|where's) (?:my |the )?(.+?)(?: file| document| pdf)?(?: on my (?:pc|computer|laptop))?$", t):
        if re.search(r"\bmy\b|\bfile\b|\bdocument\b|\bpdf\b|on my (?:pc|computer|laptop)", t) and (a := V({"type": "find", "arg": m.group(1)})):
            return None, a
    if _has(t, SHOT):
        return out("shot"), V({"type": "screenshot"})
    if _has(t, TIME):
        return out("time", (now or datetime.datetime.now()).strftime("%I:%M %p").lstrip("0")), None

    for arg, words in HUD.items():
        if any(t == w or t == "please " + w for w in words):
            return None, V({"type": "hud", "arg": arg})
    for arg, words in KEY_SAY.items():
        if any(t in (w, "press " + w, "please " + w, w + " that", w + " it", w + " this") for w in words):
            return None, V({"type": "key", "arg": arg})
    if _has(t, SCREEN_W) and _has(t, SCREEN_ASK) and not _has(t, SHOT + ["scroll"]):
        return out("screen"), V({"type": "screen", "arg": text.strip()[:200]})
    if len(t.split()) <= 6 and _has(t, POINT):
        return out("point"), V({"type": "point", "arg": text.strip()[:200]})

    if _has(t, SCROLL) and _has(t, DOWN + UP):
        down = _has(t, DOWN)
        return None, V({"type": "scroll", "arg": "down" if down else "up"})
    if _has(t, VOLUME + MUTE):
        for words, arg in ((MUTE, "mute"), (LOUDER, "up"), (QUIETER, "down")):
            if _has(t, words):
                return None, V({"type": "volume", "arg": arg})

    if re.search(r"\b(?:stop|turn off|disable)\b.*\b(?:scroller|tracking|hand scroll)\b|\bscroller off\b", t):
        return None, V({"type": "scroller", "arg": "off"})
    if _has(t, ["blink mode", "blink scroll", "blink scrolling"]):
        return None, V({"type": "scroller", "arg": "blink"})
    if _has(t, ["pinch mode", "hand scroll", "pinch scroll", "start scroller", "scroller on"]):
        return None, V({"type": "scroller", "arg": "pinch"})

    m = re.search(r"\b(?:switch to|use|become|change to)\s+(\w+)", t)
    if m and (a := V({"type": "persona", "arg": m.group(1)})):
        return out("persona", m.group(1).title()), a

    if _has(t, SEARCH):  # explicit search wins, even in "open google and search X"
        q = _query(t)
        if q:
            return out("search", q), V({"type": "search", "arg": q})
    site = _site(t)
    if site and _has(t, OPEN):
        return out("open", NAMES[site]), V({"type": "open", "arg": site})
    ws = t.split()
    tail = " ".join(ws[-3:])
    if ws and (ws[0] in CLOSE or tail.endswith(CLOSE_END)):  # "close chrome", "chrome band karo"
        name = " ".join(w for w in ws if w not in SKIP_WORDS | APP_FILLER | CLOSE | {"karo", "kar", "do", "kijiye", "band", "बंद"})
        if name and name.isascii() and len(name.split()) <= 3 and not set(name.split()) & SENTENCE_WORDS:
            return out("close", name.title()), V({"type": "close", "arg": _site(name) or name})
    if ws and (ws[0] in OPEN or ws[-1] in OPEN):  # "open chrome", "chrome kholo": any other app, looked up by name in the Start Menu
        name = " ".join(w for w in ws if w not in SKIP_WORDS | APP_FILLER and w not in OPEN)
        if name and name.isascii() and len(name.split()) <= 3 and not set(name.split()) & SENTENCE_WORDS:
            return out("open", name.title()), V({"type": "app", "arg": name})
    return None
