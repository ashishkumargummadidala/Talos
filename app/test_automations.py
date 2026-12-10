"""Run: python test_automations.py"""
import datetime as dt
import json
import os
import tempfile

import automations as au
import core

core.HOME = tempfile.mkdtemp()
D = lambda s: dt.datetime.strptime(s, au.FMT)

autos, problems = au.load_all()
ids = [a["id"] for a in autos]
assert ids == ["mail-report", "ad-blocker-guide", "break-reminder", "water-reminder"] and problems == []
assert au.needs(autos[0]) == {"mail"} and au.needs(autos[1]) == {"open"} and au.needs(autos[2]) == set()

# ---- everything is OFF until switched on
state = {}
s = au.Scheduler(autos, state)
assert s.due(D("2026-12-01 08:05")) == [] and s.by_voice("check my mail") is None

# ---- daily time job: runs once, catches up after a late PC start, not after the window, not twice
state["mail-report"] = {"enabled": True, "last_run": ""}
s = au.Scheduler(autos, state)
assert s.due(D("2026-12-01 07:59")) == []
assert [a["id"] for a in s.due(D("2026-12-01 08:00"))] == ["mail-report"]
s.mark(autos[0], D("2026-12-01 08:00"))
assert s.due(D("2026-12-01 08:30")) == []
assert [a["id"] for a in s.due(D("2026-12-02 10:40"))] == ["mail-report"]  # PC started late next day: catch-up
s.mark(autos[0], D("2026-12-02 10:40"))
state["mail-report"]["last_run"] = "2026-12-02 08:00"
assert s.due(D("2026-12-03 11:30")) == []  # too late today, skipped (not run at 23:00 out of the blue)

# ---- interval: first reminder one interval after enabling, then every N minutes
state["break-reminder"] = {"enabled": True, "last_run": ""}
s = au.Scheduler(autos, state)
assert s.due(D("2026-12-01 10:00")) == [] and state["break-reminder"]["last_run"] == "2026-12-01 10:00"
assert s.due(D("2026-12-01 10:44")) == []
assert [a["id"] for a in s.due(D("2026-12-01 10:45"))] == ["break-reminder"]

# ---- startup runs once per app start
hello = au.validate({"id": "morning-hello", "name": "hello", "trigger": {"type": "startup"}, "steps": [{"do": "speak", "text": "Good {greeting}. It is {time}."}]})
autos = autos + [hello]
state["morning-hello"] = {"enabled": True, "last_run": ""}
s = au.Scheduler(autos, state)
assert [a["id"] for a in s.due(D("2026-12-01 09:00")) if a["id"] == "morning-hello"] == ["morning-hello"]
assert [a for a in s.due(D("2026-12-01 09:01")) if a["id"] == "morning-hello"] == []

# ---- voice phrases (whole phrase only), disabled ones ignored
state["ad-blocker-guide"] = {"enabled": True, "last_run": ""}
state["mail-report"]["enabled"] = True
s = au.Scheduler(autos, state)
assert s.by_voice("Please block ads!")["id"] == "ad-blocker-guide" and s.by_voice("check my mail")["id"] == "mail-report"
assert s.by_voice("what is the time") is None and s.by_voice("blockads") is None
state["ad-blocker-guide"]["enabled"] = False
assert s.by_voice("block ads") is None

# ---- running: order, permissions, a failing step doesn't stop the rest
log = []
ctx = {"act": lambda a: log.append(("act", a)) or None, "speak": lambda t: log.append(("say", t)), "mail": lambda: "3 new emails",
       "sleep": lambda sec: log.append(("sleep", sec))}
now = D("2026-12-01 09:00")
assert au.run(autos[0], ctx, now, granted=("mail",)) == [] and log == [("say", "3 new emails")]
assert "needs permission: mail" in au.run(autos[0], ctx, now, granted=())[0]
log.clear()
au.run(autos[1], ctx, now, granted=("open",))
assert log[0][0] == "say" and log[1] == ("act", {"type": "search", "arg": "uBlock Origin install for my browser"})
log.clear()
au.run(hello, ctx, now)
assert log == [("say", "Good morning. It is 9:00 AM.")] and "evening" in au.render("{greeting}", D("2026-12-01 20:00"))
ctx["act"] = lambda a: (_ for _ in ()).throw(RuntimeError("boom"))
bad = au.validate({"id": "t", "trigger": {"type": "startup"}, "steps": [{"do": "action", "type": "scroll", "arg": "down"}, {"do": "speak", "text": "after"}]})
log.clear()
pr = au.run(bad, {**ctx}, now, granted=("control",))
assert len(pr) == 1 and log == [("say", "after")]

# ---- validation: nothing outside the whitelist gets in
ok = {"id": "x1", "trigger": {"type": "time", "at": "21:30"}, "steps": [{"do": "action", "type": "volume", "arg": "down"}]}
assert au.validate(ok)["steps"][0] == {"do": "action", "type": "volume", "arg": "down"}
for broken in (
    {**ok, "id": "../evil"}, {**ok, "trigger": {"type": "time", "at": "25:00"}}, {**ok, "trigger": {"type": "interval", "minutes": 1}},
    {**ok, "trigger": {"type": "voice", "phrases": ["x"]}}, {**ok, "trigger": {"type": "cron"}}, {**ok, "steps": []},
    {**ok, "steps": [{"do": "shell", "cmd": "del *"}]}, {**ok, "steps": [{"do": "action", "type": "open", "arg": "cmd.exe"}]},
    {**ok, "steps": [{"do": "action", "type": "type", "arg": "hello"}]}, {**ok, "steps": [{"do": "wait", "seconds": 600}]},
    {**ok, "steps": [{"do": "speak", "text": ""}]}, {**ok, "steps": [{"do": "speak", "text": "a"}] * 13}, "nope",
):
    try:
        au.validate(broken)
        raise SystemExit(f"accepted {broken}")
    except ValueError:
        pass

# ---- user files: saved, loaded; broken ones are reported, not fatal; can't shadow a built-in
au.save_user(ok)
with open(os.path.join(core.HOME, "automations", "broken.json"), "w") as f:
    f.write("{not json")
with open(os.path.join(core.HOME, "automations", "dup.json"), "w") as f:
    json.dump({**ok, "id": "mail-report"}, f)
autos2, problems = au.load_all()
assert [a["id"] for a in autos2][-1] == "x1" and len(autos2) == 5 and len(problems) == 2
print("all automation tests passed")
