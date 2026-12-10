"""Run: python test_intents.py   (no extra packages)"""
import datetime

import intents

P = ("butler", "sunny")
M = lambda t: intents.match(t, P, now=datetime.datetime(2026, 1, 1, 19, 30))


def act(t):
    r = M(t)
    return r[1] if r else None


def say(t):
    r = M(t)
    return r[0] if r else None


# ---- open (the exact things that failed on your PC)
for t in ("open youtube", "Open YouTube.", "open you tube please", "can you open google", "launch gmail", "start whatsapp"):
    a = act(t)
    assert a and a["type"] == "open", t
assert act("open youtube") == {"type": "open", "arg": "youtube"}
assert act("open google") == {"type": "open", "arg": "google"}
assert say("open youtube") == "Opening YouTube."
assert act("youtube kholo") == {"type": "open", "arg": "youtube"}          # Hinglish
assert act("यूट्यूब खोलो") == {"type": "open", "arg": "youtube"}            # Hindi
assert act("गूगल ओपन करो") == {"type": "open", "arg": "google"}
assert act("గూగుల్ ఓపెన్ చేయి") == {"type": "open", "arg": "google"}       # Telugu
assert "खोला" in say("यूट्यूब खोलो") and "తెరుస్తున్నాను" in say("గూగుల్ ఓపెన్ చేయి")
assert act("open calculator") == {"type": "open", "arg": "calculator"}

# ---- search
assert act("search about today's current affairs") == {"type": "search", "arg": "today's current affairs"}
assert act("search for python decorators") == {"type": "search", "arg": "python decorators"}
assert act("look up weather in hyderabad") == {"type": "search", "arg": "weather in hyderabad"}
assert act("open google and search latest news") == {"type": "search", "arg": "latest news"}
assert act("current affairs search karo") == {"type": "search", "arg": "current affairs"}
assert act("आज के करंट अफेयर्स सर्च करो") == {"type": "search", "arg": "आज के करंट अफेयर्स"}
assert act("ఈ రోజు కరెంట్ అఫైర్స్ సెర్చ్ చేయి") == {"type": "search", "arg": "ఈ రోజు కరెంట్ అఫైర్స్"}
assert act("search") is None  # nothing to search for

# ---- scroll / volume / screenshot / scroller / persona / time
assert act("scroll down") == {"type": "scroll", "arg": "down"} and say("scroll down") is None
assert act("scroll up please") == {"type": "scroll", "arg": "up"}
assert act("नीचे स्क्रॉल करो")["arg"] == "down" and act("ऊपर स्क्रॉल करो")["arg"] == "up"
assert act("scroll neeche karo")["arg"] == "down"
assert act("volume up")["arg"] == "up" and act("turn the volume down")["arg"] == "down" and act("mute")["arg"] == "mute"
assert act("आवाज़ बढ़ाओ")["arg"] == "up"
assert act("take a screenshot")["type"] == "screenshot"
assert act("start hand scroll")["arg"] == "pinch" and act("blink mode")["arg"] == "blink"
assert act("stop scroller")["arg"] == "off"
assert act("switch to sunny") == {"type": "persona", "arg": "sunny"}
assert act("switch to ghost") is None
assert say("what time is it") == "It is 7:30 PM." and act("what time is it") is None

# ---- things that must NOT trigger a command (they go to the LLM)
for t in ("what is machine learning", "tell me about time travel", "tell me about google", "explain the volume of a cylinder",
          "open source software is great", "", "   ", "I like youtube videos"):
    assert M(t) is None, t
assert act("pause the music") == {"type": "key", "arg": "play pause"} and act("find my keys")["type"] == "find"


# ---- screen reading, pointing, HUD commands, voice keyboard shortcuts (English / Hinglish / Hindi / Telugu)
for t in ("what is on my screen", "What's on my screen?", "read my screen", "scan the screen", "explain the error on my screen",
          "screen pe kya hai", "meri screen dekho", "स्क्रीन पर क्या है", "स्क्रीन पढ़ो", "స్క్రీన్ మీద ఏముంది"):
    a = act(t)
    assert a and a["type"] == "screen" and a["arg"], t
assert act("what is on my screen")["arg"] == "what is on my screen" and say("what is on my screen") == "Looking at your screen."
for t in ("what is this", "What's that?", "explain this", "yeh kya hai", "ये क्या है", "ఇది ఏమిటి", "what am i pointing at"):
    assert act(t)["type"] == "point", t
assert act("take a screenshot")["type"] == "screenshot" and act("scroll the screen down")["type"] == "scroll"
assert M("what is this song about and who wrote it in the first place") is None, "long sentences are left to the LLM"
assert M("turn the screen brightness down please") is None or act("turn the screen brightness down please")["type"] != "screen"
for t, arg in (("dismiss", "hide"), ("read it aloud", "repeat"), ("repeat that", "repeat"), ("show log", "log"), ("clear session", "clear")):
    assert act(t) == {"type": "hud", "arg": arg}, t
for t, arg in (("copy", "copy"), ("paste it", "paste"), ("press enter", "enter"), ("go back", "back"), ("select all", "select all"),
               ("undo that", "undo"), ("new tab", "new tab"), ("please save", "save"), ("कॉपी", "copy")):
    assert act(t) == {"type": "key", "arg": arg}, t
for t in ("how do I copy a file", "I need to paste this into the report later", "tell me what to save", "go back to the beginning of the story"):
    assert M(t) is None, t

A = lambda s: (intents.match(s) or (None, None))[1]
assert A("open chrome") == {"type": "app", "arg": "chrome"} and A("open the Spotify app please") == {"type": "app", "arg": "spotify"}
assert A("chrome kholo") == {"type": "app", "arg": "chrome"} and A("open visual studio code") == {"type": "app", "arg": "visual studio code"}
assert A("open youtube") == {"type": "open", "arg": "youtube"} and A("open notepad") == {"type": "open", "arg": "notepad"}
assert A("open ../../windows/system32/cmd.exe") is None and A("tell me a story about open doors in the old city") is None
assert A("close chrome") == {"type": "close", "arg": "chrome"} and A("chrome band karo") == {"type": "close", "arg": "chrome"}
assert A("close youtube") == {"type": "close", "arg": "youtube"} and A("close tab") == {"type": "key", "arg": "close tab"}
assert A("close this window") == {"type": "key", "arg": "close window"} and A("please close this page") == {"type": "key", "arg": "close tab"}
assert A("set a timer for 5 minutes") == {"type": "timer", "arg": "300"} and A("remind me in 20 minutes to drink water") == {"type": "timer", "arg": "1200|drink water"}
assert A("timer for half an hour") == {"type": "timer", "arg": "1800"} and A("what is the timer on my oven") is None
assert A("take a note buy milk") == {"type": "note", "arg": "buy milk"} and A("read my notes") == {"type": "notes", "arg": "read"}
assert A("brightness up") == {"type": "brightness", "arg": "up"} and A("set brightness to 40") == {"type": "brightness", "arg": "40"}
assert A("find my resume") == {"type": "find", "arg": "resume"} and A("find cats videos")["type"] == "search"
assert A("pause") == {"type": "key", "arg": "play pause"} and A("next song") == {"type": "key", "arg": "next track"}
print("all intent tests passed")
