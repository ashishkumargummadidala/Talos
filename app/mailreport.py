"""Daily mail report. READ-ONLY by construction: the IMAP wrapper only allows login / select(readonly) / search /
fetch with BODY.PEEK / logout. It can't delete, move, flag or mark mail as read, because those calls raise PermissionError.
Nothing is sent anywhere except to your own mail server; the report is a local markdown file. Pure parts: test_mail.py."""
import datetime
import email
import imaplib
import os
import re
from collections import Counter
from email.header import decode_header, make_header

import core

HEADERS = "FROM SUBJECT DATE LIST-UNSUBSCRIBE PRECEDENCE LIST-ID AUTO-SUBMITTED"
PROMO_SENDERS = ("newsletter", "offers", "offer", "deals", "marketing", "promo", "promotions", "news", "updates", "hello", "info", "campaign", "mailer")
AUTO_SENDERS = ("noreply", "no-reply", "donotreply", "do-not-reply", "notification", "notifications", "alerts", "alert", "mailer-daemon", "billing", "security", "support")
PROMO_WORDS = ("sale", "% off", "discount", "deal", "limited time", "cashback", "coupon", "offer", "free", "webinar", "exclusive",
               "flat ", "₹", " rs.", " rs ", "hurry", "last chance", "unsubscribe", "newsletter")
ATTN_WORDS = ("otp", "verification", "verify", "payment", "bill", "due", "invoice", "security alert", "password", "sign-in", "login", "exam", "interview", "deadline")


class ReadOnlyIMAP:
    """Wraps an imaplib connection. Anything but the five safe calls raises PermissionError."""

    def __init__(self, conn):
        self._c = conn

    def login(self, user, password):
        return self._c.login(user, password)

    def select(self, mailbox="INBOX", readonly=True):
        return self._c.select(mailbox, readonly=True)  # EXAMINE: even fetching cannot set \Seen

    def search(self, charset, *criteria):
        return self._c.search(charset, *criteria)

    def fetch(self, ids, parts):
        if "BODY.PEEK" not in parts or "BODY[" in parts.replace("BODY.PEEK[", ""):
            raise PermissionError("only BODY.PEEK fetches are allowed (they never mark mail as read)")
        return self._c.fetch(ids, parts)

    def logout(self):
        return self._c.logout()

    def __getattr__(self, name):  # store, copy, expunge, delete, append, uid, ... all blocked
        raise PermissionError(f"mail report is read-only: {name}() is not allowed")


def _h(msg, k):
    v = msg.get(k)
    if v is None:
        return ""
    try:
        return str(make_header(decode_header(v)))
    except Exception:
        return str(v)


def mask(s):
    """Hide OTP-like digit runs, so a code never lands in a report file or gets spoken."""
    return re.sub(r"\d{4,}", "••••", s)


def classify(m):
    """m: {from, subject, list_unsub, precedence, list_id, auto, body} -> 'promotion' | 'automated' | 'personal'."""
    frm, subj = m.get("from", "").lower(), m.get("subject", "").lower()
    local = (re.search(r"<?([^<>@\s]+)@", frm) or [None, ""])[1]
    text = subj + " " + m.get("body", "").lower()[:2000]
    score = 2 * bool(m.get("list_unsub")) + 2 * (m.get("precedence", "").lower() in ("bulk", "list", "junk")) + bool(m.get("list_id"))
    score += 2 * any(local.startswith(p) for p in PROMO_SENDERS)
    score += sum(w in subj for w in PROMO_WORDS) + ("unsubscribe" in text)
    if any(w in subj for w in ATTN_WORDS) and not m.get("list_unsub"):
        score -= 2  # looks like a real notice (bill, OTP) rather than marketing
    if score >= 3:
        return "promotion"
    if m.get("auto", "").lower() not in ("", "no") or any(local.startswith(p) for p in AUTO_SENDERS):
        return "automated"
    return "personal"


def needs_attention(m, kind):
    return kind == "personal" or (kind == "automated" and any(w in m.get("subject", "").lower() for w in ATTN_WORDS))


def parse_fetch(data):
    """imaplib fetch result for (HEADER.FIELDS, TEXT<0.2000>) -> dict."""
    blobs = [d[1] for d in data if isinstance(d, tuple)]
    msg = email.message_from_bytes(blobs[0] if blobs else b"")
    body = (blobs[1] if len(blobs) > 1 else b"").decode("utf-8", "ignore")
    return {"from": _h(msg, "From"), "subject": _h(msg, "Subject"), "date": _h(msg, "Date"),
            "list_unsub": _h(msg, "List-Unsubscribe"), "precedence": _h(msg, "Precedence"),
            "list_id": _h(msg, "List-Id"), "auto": _h(msg, "Auto-Submitted"), "body": body}


def fetch_recent(conn, user, password, days=1, limit=60, today=None):
    c = ReadOnlyIMAP(conn)
    c.login(user, password)
    try:
        c.select("INBOX")
        since = ((today or datetime.date.today()) - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
        typ, ids = c.search(None, "SINCE", since)
        out = []
        for i in ids[0].split()[-limit:]:
            typ, data = c.fetch(i, f"(BODY.PEEK[HEADER.FIELDS ({HEADERS})] BODY.PEEK[TEXT]<0.2000>)")
            if typ == "OK":
                out.append(parse_fetch(data))
        return out
    finally:
        try:
            c.logout()
        except Exception:
            pass


def build_report(mails, day):
    kinds = [(m, classify(m)) for m in mails]
    n = Counter(k for _, k in kinds)
    short = lambda s: s.split("<")[0].strip().strip('"') or s
    lines = [f"# Mail report: {day}", "",
             f"{len(mails)} new emails: {n['personal']} personal, {n['automated']} automated notices, {n['promotion']} promotions (ads).",
             "Nothing was deleted, moved or marked as read.", ""]
    attn = [(m, k) for m, k in kinds if needs_attention(m, k)]
    lines += ["## Needs your attention"] + ([f"- {short(m['from'])}: {mask(m['subject'])}" for m, _ in attn] or ["- Nothing."]) + [""]
    promo = Counter(short(m["from"]) for m, k in kinds if k == "promotion")
    lines += ["## Promotions filtered out"] + ([f"- {s} ({c})" for s, c in promo.most_common(8)] or ["- None."]) + [""]
    auto = Counter(short(m["from"]) for m, k in kinds if k == "automated")
    lines += ["## Automated notices"] + ([f"- {s} ({c})" for s, c in auto.most_common(8)] or ["- None."]) + [""]
    lines += ["_Ads are detected by heuristics (unsubscribe headers, bulk sender, sale words). Some mail may be misfiled._"]
    spoken = (f"You have {len(mails)} new emails. {n['personal']} look personal, {n['automated']} are automated notices "
              f"and {n['promotion']} are promotions." if mails else "You have no new emails.")
    if attn:
        spoken += f" {len(attn)} may need your attention."
    return "\n".join(lines), spoken


def run_report(cfg, password, conn=None, today=None):
    """-> (spoken_summary, report_path). password is used once and never stored."""
    mc = cfg["mail"]
    if not mc["user"]:
        raise ValueError("Set your email address in the panel (Automations > Mail report) first.")
    conn = conn or imaplib.IMAP4_SSL(mc["host"])
    mails = fetch_recent(conn, mc["user"], password, mc["days"], mc["max"], today)
    day = (today or datetime.date.today()).isoformat()
    text, spoken = build_report(mails, day)
    d = os.path.join(core.HOME, "reports")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"mail-{day}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return spoken, path


def attention_count(report_text):
    """How many items the report lists under "Needs your attention" (for the HUD's priority-mail badge)."""
    n, on = 0, False
    for ln in report_text.splitlines():
        if ln.startswith("## "):
            on = ln.startswith("## Needs your attention")
        elif on and ln.startswith("- ") and ln != "- Nothing.":
            n += 1
    return n
