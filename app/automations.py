"""Automations: small step lists that run on a time, an interval, a voice phrase or at startup. Pure logic (test_automations.py).
Steps can only be: a whitelisted action (core.validate_action), speak, wait (<=30 s) or mail_report. No shell, no code.
Everything starts OFF. Add your own as JSON files in <data>/automations/ (same format as BUILTIN below)."""
import datetime
import json
import os
import re

import core

MAX_STEPS = 12
FMT = "%Y-%m-%d %H:%M"
CATCH_UP = datetime.timedelta(hours=3)  # PC was off at 08:00: still run the daily job if you start it before 11:00

BUILTIN = [
    {"id": "mail-report", "name": "Daily mail report (advanced: needs mail set up)",
     "description": "Reads your recent mail (read-only), filters out ads, and gives you a short report. Deletes nothing.",
     "trigger": {"type": "time", "at": "08:00"}, "voice": ["mail report", "check my mail", "daily report"],
     "steps": [{"do": "mail_report"}]},
    {"id": "ad-blocker-guide", "name": "Stop ads (advanced, guided)",
     "description": "Talos can't block ads itself (that needs a browser extension or admin DNS). Say 'block ads' and it opens the search for uBlock Origin and tells you what to install.",
     "trigger": {"type": "voice", "phrases": ["block ads", "stop ads", "ad blocker", "remove ads"]},
     "steps": [{"do": "speak", "text": "I can't block ads on my own, but the uBlock Origin extension does it well. Opening the search now. Install it from your browser's official store."},
               {"do": "action", "type": "search", "arg": "uBlock Origin install for my browser"}]},
    {"id": "break-reminder", "name": "Screen break reminder",
     "description": "Every 45 minutes: look away from the screen for 20 seconds and stretch.",
     "trigger": {"type": "interval", "minutes": 45},
     "steps": [{"do": "speak", "text": "Time for a short break. Look at something far away for twenty seconds and stretch."}]},
    {"id": "water-reminder", "name": "Water reminder",
     "description": "Every 2 hours: a reminder to drink water.", "trigger": {"type": "interval", "minutes": 120},
     "steps": [{"do": "speak", "text": "Have some water."}]},
]


def needs(a):
    """Permissions an automation uses (so it can be refused cleanly if one is off)."""
    out = set()
    for s in a["steps"]:
        if s["do"] == "mail_report":
            out.add("mail")
        elif s["do"] == "action":
            out.add("open" if s["type"] in ("open", "search") else "control")
    return out


def validate(a, personas=()):
    if not isinstance(a, dict):
        raise ValueError("automation must be an object")
    if not core.NAME_RE.match(str(a.get("id", ""))):
        raise ValueError("id must be 1-32 chars of a-z, 0-9, _ or -")
    tr = a.get("trigger") or {}
    t = tr.get("type")
    if t == "time":
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(tr.get("at", ""))):
            raise ValueError("time trigger needs 'at' like 08:00")
        clean_tr = {"type": "time", "at": tr["at"]}
    elif t == "interval":
        m = tr.get("minutes")
        if not isinstance(m, int) or not 5 <= m <= 1440:
            raise ValueError("interval minutes must be 5-1440")
        clean_tr = {"type": "interval", "minutes": m}
    elif t == "voice":
        clean_tr = {"type": "voice", "phrases": _phrases(tr.get("phrases"))}
    elif t == "startup":
        clean_tr = {"type": "startup"}
    else:
        raise ValueError("trigger type must be time, interval, voice or startup")
    steps = a.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError(f"steps must be a list of 1-{MAX_STEPS}")
    clean = []
    for s in steps:
        d = s.get("do") if isinstance(s, dict) else None
        if d == "action":
            act = core.validate_action({"type": s.get("type"), "arg": s.get("arg")}, tuple(personas))
            if not act or act["type"] in ("type",):  # typing text from a background job is too easy to abuse
                raise ValueError(f"action not allowed: {s}")
            clean.append({"do": "action", **act})
        elif d == "speak":
            txt = str(s.get("text", "")).strip()
            if not 1 <= len(txt) <= 300:
                raise ValueError("speak text must be 1-300 characters")
            clean.append({"do": "speak", "text": txt})
        elif d == "wait":
            sec = s.get("seconds")
            if not isinstance(sec, (int, float)) or not 0 < sec <= 30:
                raise ValueError("wait must be 1-30 seconds")
            clean.append({"do": "wait", "seconds": sec})
        elif d == "mail_report":
            clean.append({"do": "mail_report"})
        else:
            raise ValueError(f"unknown step {s!r}")
    out = {"id": a["id"], "name": str(a.get("name", a["id"]))[:60], "description": str(a.get("description", ""))[:300],
           "trigger": clean_tr, "steps": clean}
    voice = a.get("voice")
    if voice:
        out["voice"] = _phrases(voice)
    return out


def _phrases(v):
    if not isinstance(v, list) or not v or not all(isinstance(x, str) and 3 <= len(x.strip()) <= 40 for x in v):
        raise ValueError("voice phrases must be a list of 3-40 character strings")
    return [x.strip().lower() for x in v]


def load_all(personas=()):
    """-> (automations, problems). Built-ins first; a file with the same id as a built-in is ignored."""
    out = [validate(b, personas) for b in BUILTIN]
    problems = []
    d = os.path.join(core.HOME, "automations")
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                a = validate(json.load(f), personas)
            if any(x["id"] == a["id"] for x in out):
                raise ValueError("id already used")
            out.append(a)
        except (ValueError, OSError) as e:
            problems.append(f"{fn}: {e}")
    return out, problems


def save_user(a, personas=()):
    a = validate(a, personas)
    d = os.path.join(core.HOME, "automations")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, a["id"] + ".json"), "w", encoding="utf-8") as f:
        json.dump(a, f, indent=2, ensure_ascii=False)
    return a


class Scheduler:
    """state = cfg['automations'] ({id: {enabled, last_run}}), mutated in place; the caller saves the config."""

    def __init__(self, autos, state):
        self.autos, self.state, self.started = autos, state, False

    def _st(self, a):
        return self.state.setdefault(a["id"], {"enabled": False, "last_run": ""})

    def enabled(self, a):
        return bool(self._st(a).get("enabled"))

    def mark(self, a, now):
        self._st(a)["last_run"] = now.strftime(FMT)

    def _last(self, a):
        try:
            return datetime.datetime.strptime(self._st(a).get("last_run", ""), FMT)
        except ValueError:
            return None

    def due(self, now):
        """Automations that should run right now (call about once a minute)."""
        out = []
        for a in self.autos:
            if not self.enabled(a):
                continue
            tr, last = a["trigger"], self._last(a)
            if tr["type"] == "time":
                h, m = map(int, tr["at"].split(":"))
                at = now.replace(hour=h, minute=m, second=0, microsecond=0)
                if at <= now <= at + CATCH_UP and (last is None or last < at):
                    out.append(a)
            elif tr["type"] == "interval":
                if last is None:  # just switched on: first reminder comes one interval from now
                    self.mark(a, now)
                elif now - last >= datetime.timedelta(minutes=tr["minutes"]):
                    out.append(a)
            elif tr["type"] == "startup" and not self.started:
                out.append(a)
        self.started = True
        return out

    def by_voice(self, text):
        t = " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())
        for a in self.autos:
            phrases = a["trigger"].get("phrases") if a["trigger"]["type"] == "voice" else a.get("voice")
            if self.enabled(a) and phrases and any(re.search(rf"\b{re.escape(p)}\b", t) for p in phrases):
                return a
        return None


def render(text, now):
    g = "morning" if now.hour < 12 else "afternoon" if now.hour < 17 else "evening"
    return text.replace("{greeting}", g).replace("{time}", now.strftime("%I:%M %p").lstrip("0"))


def run(a, ctx, now=None, granted=()):
    """ctx: act(action)->None|str, speak(text), mail()->spoken str, sleep(sec). -> list of problems (empty = all fine)."""
    now = now or datetime.datetime.now()
    missing = needs(a) - set(granted)
    if missing:
        return [f"'{a['name']}' needs permission: {', '.join(sorted(missing))}"]
    problems = []
    for s in a["steps"]:
        try:
            if s["do"] == "speak":
                ctx["speak"](render(s["text"], now))
            elif s["do"] == "wait":
                ctx["sleep"](s["seconds"])
            elif s["do"] == "mail_report":
                ctx["speak"](ctx["mail"]())
            else:
                err = ctx["act"]({k: v for k, v in s.items() if k != "do"})
                if err:
                    problems.append(err)
        except Exception as e:  # one failing step must not stop the rest, nor kill the scheduler
            problems.append(f"{a['name']}: {e}")
    return problems
