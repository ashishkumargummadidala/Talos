"""Guided checks: hand, eyes, name pronunciation, microphone. They measure, decide, give advice, and (when OK) apply the result.

Sources are plain callables so these run with the real camera/mic (tracker.py / audio.py) and with fakes in tests:
  frames()  -> (hands, ear, t)   one processed camera frame (hands = list of 21-point lists, ear = float or None)
  prompt(text)                   show/say an instruction to the user
"""
import time

import calib
import gestures as g


def _collect(frames, prompt, text, secs, clock=time.monotonic):
    prompt(text)
    out, end = [], clock() + secs
    while clock() < end:
        out.append(frames())
    return out


def run_hand(frames, prompt, cfg, secs=3.0, clock=time.monotonic):
    seen = _collect(frames, prompt, "Show your hand, fingers spread apart, pointing at the camera.", secs, clock)
    apart = [pr for h, _, _ in seen if h and (pr := g.pinch_ratio(h[0])) is not None]
    seen2 = _collect(frames, prompt, "Now touch your thumb tip to your index fingertip and hold it.", secs, clock)
    touch = [g.pinch_ratio(h[0]) for h, _, _ in seen2 if h]
    seen3 = _collect(frames, prompt, "Point with one finger and move it to the four corners of the area you'll use.", secs * 2, clock)
    pts = [h[0][g.INDEX] for h, _, _ in seen3 if h]
    allf = seen + seen2 + seen3
    det = sum(1 for h, _, _ in allf if h)
    r = calib.hand_check(det, len(allf), apart, touch)
    if r["ok"]:
        r2 = calib.region_check(pts)
        r["advice"] += r2["advice"]
        if r2["ok"]:
            r["settings"]["hand"].update(r2["settings"]["hand"])
        else:
            r["ok"] = False
    return r


def run_eyes(frames, prompt, cfg, secs=3.0, clock=time.monotonic):
    op = [e for _, e, _ in _collect(frames, prompt, "Look at the screen with your eyes open, relaxed.", secs, clock) if e is not None]
    cl = [e for _, e, _ in _collect(frames, prompt, "Now close your eyes firmly and hold them shut.", secs, clock) if e is not None]
    # long blinks: measure how long you keep your eyes shut each time, using the thresholds just found
    base = sorted(op)[int(len(op) * 0.8)] if op else 1.0
    prompt("Do three slow, deliberate blinks (about half a second each).")
    thr, durs, shut_at, end = 0.7, [], None, clock() + secs * 2
    while clock() < end:
        _, e, t = frames()
        if e is None:
            continue
        if e / base < thr and shut_at is None:
            shut_at = t
        elif e / base >= thr and shut_at is not None:
            durs.append(t - shut_at)
            shut_at = None
    return calib.eye_check(op, cl, [d for d in durs if d >= 0.2])


def run_name(listen, prompt, wake, name, others=("good morning", "open youtube", "what is the time")):
    """listen() -> one utterance (numpy) or None. Compares how your name scores against other phrases."""
    gen, imp = [], []
    for k in range(4):
        prompt(f'Say "{name}" ({k + 1}/4).')
        a = listen()
        if a is not None:
            gen.append(wake.match(a)[2])
    for ph in others:
        prompt(f'Now say: "{ph}".')
        a = listen()
        if a is not None:
            imp.append(wake.match(a)[2])
    r = calib.tune_wake(gen, imp, wake.threshold)
    r["measured"] = {"name": [round(x, 2) for x in gen], "others": [round(x, 2) for x in imp]}
    return r


def run_mic(level, prompt, secs=2.5, clock=time.monotonic):
    """level() -> current mic RMS."""
    def grab(text):
        prompt(text)
        v, end = [], clock() + secs
        while clock() < end:
            v.append(level())
            time.sleep(0.03)
        return v
    noise = grab("Stay quiet for a moment.")
    speech = grab("Now say a sentence in your normal voice, e.g. 'testing one two three'.")
    return calib.mic_check(noise, speech)


GAZE_POINTS = [(x, y) for y in (0.1, 0.5, 0.9) for x in (0.1, 0.5, 0.9)]


def run_gaze(frames, prompt, show, gaze, settle=0.8, look=1.0, clock=time.monotonic):
    """Look at 9 dots (show(x, y) puts one on screen). gaze() -> latest (gx, gy) from the tracker. Fits the map from eyes to screen."""
    samples = []
    prompt("Keep your head still and look at each dot until it moves.")
    for x, y in GAZE_POINTS:
        show(x, y)
        end = clock() + settle
        while clock() < end:
            frames()
        got, end = [], clock() + look
        while clock() < end:
            frames()
            if (v := gaze()) is not None:
                got.append(v)
        if len(got) < 8:
            show(-1, -1)
            return calib._res(False, {}, ["I couldn't see your eyes well enough. Face the camera, add light on your face (not behind you), take off glasses glare if any."])
        got.sort()
        mid = got[len(got) // 2]
        samples.append((mid[0], sorted(v[1] for v in got)[len(got) // 2], x, y))
    show(-1, -1)
    coef, err = g.fit_gaze(samples)
    pct = round(100 * err, 1)
    if err > 0.15:
        return calib._res(False, {}, [f"Too inaccurate (off by about {pct}% of the screen). Keep your head still, sit about an arm's length away, light on your face, then try again."])
    return calib._res(True, {"eyes": {"gaze_cal": coef, "gaze": True, "enabled": True}},
                      [f"Eye cursor on. Typical error about {pct}% of the screen width/height: good for big targets, scrolling and window corners; use your hand for small buttons. "
                       "Recalibrate whenever you change seat or screen."])


def run_teach(frames, prompt, existing, secs=3.0, clock=time.monotonic):
    """Hold one pose in front of the camera. -> {"ok", "advice", "tpl", "tol"}."""
    seen = _collect(frames, prompt, "Hold your pose steady in front of the camera, fully in view.", secs, clock)
    try:
        tpl, tol = g.teach([h[0] for h, _, _ in seen if h], existing)
    except ValueError as e:
        return {"ok": False, "advice": [str(e)], "settings": {}}
    return {"ok": True, "advice": [], "settings": {}, "tpl": tpl, "tol": tol}
