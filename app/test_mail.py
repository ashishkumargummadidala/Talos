"""Run: python test_mail.py  (fake IMAP server; nothing touches a real mailbox)"""
import datetime
import os
import tempfile

import core
import mailreport as mr

core.HOME = tempfile.mkdtemp()

# ---- classifier
C = lambda **k: mr.classify({"from": "", "subject": "", "body": "", **k})
assert C(**{"from": "Amazon Deals <deals@amazon.in>", "subject": "Flat 50% off today only", "list_unsub": "<mailto:u@x>"}) == "promotion"
assert C(**{"from": "Swiggy <offers@swiggy.in>", "subject": "₹100 cashback on your next order"}) == "promotion"
assert C(**{"from": "Coursera <newsletter@coursera.org>", "subject": "Weekly picks", "precedence": "bulk", "list_id": "x"}) == "promotion"
assert C(**{"from": "Rahul <rahul@gmail.com>", "subject": "notes for tomorrow"}) == "personal"
assert C(**{"from": "Mom <mom@gmail.com>", "subject": "Free tomorrow?"}) == "personal"           # one stray word isn't an ad
assert C(**{"from": "HDFC <alerts@hdfcbank.net>", "subject": "Your OTP is 482913"}) == "automated"
assert C(**{"from": "GitHub <noreply@github.com>", "subject": "New sign-in to your account", "list_unsub": "x"}) == "automated"
assert C(**{"from": "Prof <prof@college.edu>", "subject": "Exam schedule", "body": "see attached"}) == "personal"
assert mr.mask("OTP 482913 and 1234") == "OTP •••• and ••••" and mr.mask("room 42") == "room 42"

# ---- read-only wrapper blocks every write path
class Fake:
    """Minimal imaplib stand-in that records calls and serves 4 messages."""
    MAILS = [
        (b"From: Rahul <rahul@gmail.com>\r\nSubject: =?utf-8?q?Notes_for_tomorrow?=\r\nDate: Tue, 1 Dec 2026 08:00:00 +0530\r\n\r\n", b"hi"),
        (b"From: Shop <offers@shop.in>\r\nSubject: Mega SALE 70% off\r\nList-Unsubscribe: <mailto:x@y>\r\nPrecedence: bulk\r\n\r\n", b"click to unsubscribe"),
        (b"From: Bank <alerts@bank.in>\r\nSubject: Your OTP is 556677\r\n\r\n", b"do not share"),
        (b"From: Shop <offers@shop.in>\r\nSubject: Last chance deal\r\nList-Unsubscribe: <x>\r\n\r\n", b"unsubscribe"),
    ]

    def __init__(self):
        self.calls = []

    def login(self, u, p):
        self.calls.append(("login", u))
        return "OK", []

    def select(self, box, readonly=False):
        self.calls.append(("select", box, readonly))
        return "OK", [b"4"]

    def search(self, cs, *crit):
        self.calls.append(("search", crit))
        return "OK", [b"1 2 3 4"]

    def fetch(self, i, parts):
        self.calls.append(("fetch", parts))
        h, b = self.MAILS[int(i) - 1]
        return "OK", [(b"%s (BODY[HEADER.FIELDS] {1}" % i, h), (b" BODY[TEXT]<0> {1}", b), b")"]

    def logout(self):
        self.calls.append(("logout",))

    def store(self, *a):
        raise AssertionError("STORE reached the server")

    def expunge(self):
        raise AssertionError("EXPUNGE reached the server")


f = Fake()
ro = mr.ReadOnlyIMAP(f)
for name in ("store", "expunge", "copy", "delete", "append", "uid", "create", "rename"):
    try:
        getattr(ro, name)()
        raise SystemExit(f"{name} was allowed")
    except PermissionError:
        pass
for bad in ("(BODY[TEXT])", "(RFC822)", "(FLAGS)"):
    try:
        ro.fetch(b"1", bad)
        raise SystemExit(f"fetch {bad} was allowed")
    except PermissionError:
        pass
ro.select("INBOX", readonly=False)
assert f.calls[-1] == ("select", "INBOX", True), "select must always be read-only"

# ---- full report
spoken, path = mr.run_report({"mail": {"host": "x", "user": "me@gmail.com", "days": 1, "max": 60}}, "app-password", Fake(), datetime.date(2026, 12, 1))
assert os.path.basename(path) == "mail-2026-12-01.md"
txt = open(path, encoding="utf-8").read()
assert "4 new emails: 1 personal, 1 automated notices, 2 promotions" in txt
assert "Rahul: Notes for tomorrow" in txt and "Your OTP is ••••" in txt and "556677" not in txt and "app-password" not in txt
assert "Shop (2)" in txt and "Nothing was deleted" in txt
assert "4 new emails" in spoken and "556677" not in spoken and "Rahul" not in spoken  # spoken = counts only
fk = Fake()
mr.run_report({"mail": {"host": "x", "user": "me@gmail.com", "days": 1, "max": 2}}, "pw", fk, datetime.date(2026, 12, 1))
assert sum(c[0] == "fetch" for c in fk.calls) == 2 and fk.calls[-1] == ("logout",)  # honours the limit, always logs out
assert all("PEEK" in c[1] for c in fk.calls if c[0] == "fetch")
try:
    mr.run_report({"mail": {"host": "x", "user": "", "days": 1, "max": 5}}, "pw", Fake())
    raise SystemExit("empty user accepted")
except ValueError:
    pass
assert mr.build_report([], "d")[1] == "You have no new emails."
rep = "# r\n\n## Needs your attention\n- A: x\n- B: y\n\n## Promotions filtered out\n- Shop (3)\n"
assert mr.attention_count(rep) == 2 and mr.attention_count("## Needs your attention\n- Nothing.\n") == 0
print("all mail tests passed")
