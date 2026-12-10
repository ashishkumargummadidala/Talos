"""Audit trail: one JSON line per action Talos took (or refused), with what you said and why Talos chose it. Local file, never uploaded."""
import json
import os
import time

import core

KEEP = 500  # lines kept; older ones are dropped when the file grows past 2x this


def path():
    return os.path.join(core.HOME, "audit.jsonl")


def record(source, heard, route, action, result):
    """source: voice | typed | automation | tray. route: why this action (voice command / AI suggestion / confirmed / undo ...)."""
    row = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "source": source, "heard": (heard or "")[:200], "route": route,
           "action": f"{action['type']} {action.get('arg', '')}".strip()[:120] if action else "-", "result": (result or "")[:160]}
    try:
        os.makedirs(core.HOME, exist_ok=True)
        with open(path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if os.path.getsize(path()) > 200_000:
            lines = recent(KEEP)
            tmp = path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in lines)
            os.replace(tmp, path())
    except OSError:
        pass  # the audit must never break the action itself


def recent(n=50):
    try:
        with open(path(), encoding="utf-8") as f:
            rows = []
            for l in f.readlines()[-n:]:
                try:
                    rows.append(json.loads(l))
                except ValueError:
                    pass
            return rows
    except OSError:
        return []


def clear():
    try:
        os.remove(path())
    except OSError:
        pass
