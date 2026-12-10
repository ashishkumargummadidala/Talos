"""Turns measurements from the guided checks into settings plus plain advice. Pure logic (test_calib.py).
Every function returns {"ok": bool, "settings": {...config keys...}, "advice": [str]}; apply_result() writes it into a config."""
import statistics as st


def _pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))]


def _res(ok, settings, advice):
    return {"ok": ok, "settings": settings, "advice": advice}


def apply_result(cfg, res):
    """Merge res['settings'] into cfg (nested dicts are merged, not replaced). Only call when res['ok']."""
    for k, v in res["settings"].items():
        if isinstance(v, dict):
            cfg[k] = {**cfg.get(k, {}), **v}
        else:
            cfg[k] = v
    return cfg


def hand_check(detected, total, open_ratios, pinch_ratios):
    """detected/total: frames where a hand was found. *_ratios: pinch_ratio() while fingers apart / touching."""
    advice = []
    if total < 10 or detected / total < 0.7:
        pct = 0 if not total else round(100 * detected / total)
        return _res(False, {}, [f"I only saw your hand in {pct}% of frames. Add light in front of you (not behind), "
                                "keep the whole hand in view, and keep it about an arm's length from the camera."])
    if len(open_ratios) < 5 or len(pinch_ratios) < 5:
        return _res(False, {}, ["I didn't get enough frames of both poses. Try again and hold each pose steady."])
    open_min, pinch_max = _pct(open_ratios, 0.1), _pct(pinch_ratios, 0.9)
    if pinch_max >= 0.8 * open_min:
        return _res(False, {}, [f"I can't tell touching from apart (touching up to {pinch_max:.2f}, apart from {open_min:.2f}). "
                                "Touch the thumb tip and index fingertip firmly, face your palm toward the camera, and make the hand bigger in the frame."])
    gap = open_min - pinch_max
    on = min(0.45, max(0.12, pinch_max + 0.3 * gap))
    off = max(on + 0.08, pinch_max + 0.6 * gap)
    if detected / total < 0.9:
        advice.append("Tracking dropped some frames; better light will make clicks more reliable.")
    return _res(True, {"hand": {"pinch_on": round(on, 3), "pinch_off": round(off, 3)}}, advice)


def region_check(points):
    """points: index-fingertip (x, y) while you reach the four corners of the area you're comfortable using."""
    if len(points) < 20:
        return _res(False, {}, ["I didn't see enough movement. Move your fingertip to each corner of the area you'll use."])
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 - x0 < 0.2 or y1 - y0 < 0.15:
        return _res(False, {}, ["The area is very small, so a tiny hand movement would cross the whole screen. "
                                "Move further towards each corner (or move closer to the camera) and try again."])
    mx, my = 0.04 * (x1 - x0), 0.04 * (y1 - y0)
    c = lambda v: round(min(1.0, max(0.0, v)), 3)
    return _res(True, {"hand": {"region": [c(x0 + mx), c(y0 + my), c(x1 - mx), c(y1 - my)]}}, [])


def eye_check(open_ears, closed_ears, long_blinks):
    """EAR values with eyes open / closed, and durations (s) of the long blinks you did on request."""
    if len(open_ears) < 10 or len(closed_ears) < 5:
        return _res(False, {}, ["I couldn't see your eyes clearly. Face the camera, keep your face well lit, and remove glare from glasses if you can."])
    base, shut = st.median(open_ears), st.median(closed_ears)
    ratio = shut / base
    if ratio > 0.65:
        return _res(False, {}, [f"Open and closed eyes look too similar to me (closed is {ratio:.0%} of open). "
                                "Close your eyes fully and firmly, look straight at the camera, and avoid a very low camera angle."])
    if st.pstdev(open_ears) / base > 0.2:
        return _res(False, {}, ["Your open-eye reading jumps around. Hold still, look at the screen and keep light even on your face."])
    closed_ratio = min(0.8, max(0.45, (1 + ratio) / 2))
    s, adv = {"closed_ratio": round(closed_ratio, 3)}, []
    if len(long_blinks) >= 2:
        d = st.median(long_blinks)
        s["long_blink"] = round(min(0.6, max(0.25, 0.7 * d)), 2)
    else:
        adv.append("I didn't catch your long blinks, so I kept the default 0.3 s hold.")
    return _res(True, {"eyes": s}, adv)


def tune_wake(genuine, impostor, enrolled):
    """genuine: match distances when you said the name; impostor: distances for other phrases; enrolled: the stored threshold."""
    if len(genuine) < 3:
        return _res(False, {}, ["I need at least 3 clear tries of your name."])
    g, i = max(genuine), (min(impostor) if impostor else None)
    if g > 1.8 * enrolled:
        return _res(False, {}, ["Your name sounds quite different from how you enrolled it. Run enrolment again (say it the same way, in a quiet room)."])
    if i is None:
        thr = max(enrolled, g * 1.15)
        return _res(True, {"wake_threshold_scale": round(min(1.6, thr / enrolled), 2)},
                    ["I didn't test other phrases, so I only made sure your name is always caught."])
    if g * 1.05 < i:
        thr = (g * i) ** 0.5 if g > 0 else i * 0.8
        s = min(1.6, max(0.6, thr / enrolled))
        adv = []
        if s * enrolled >= i:
            adv.append("Other phrases are close to your name; if it triggers by mistake, run enrolment again.")
        return _res(True, {"wake_threshold_scale": round(s, 2)}, adv)
    return _res(False, {}, ["Your name and other phrases sound too alike for me (they overlap). Choose a longer name with 3+ syllables and enrol again."])


def mic_check(noise, speech):
    """noise/speech: lists of RMS levels (0..1) while silent / while you talk normally."""
    if not noise or not speech:
        return _res(False, {}, ["No audio came through. Check that the right microphone is selected and not muted."])
    n, s = _pct(noise, 0.9), _pct(speech, 0.9)
    if s < 0.01:
        return _res(False, {}, ["Your voice is very quiet. Move closer to the microphone or raise the input level in Windows sound settings."])
    if s < 3 * max(n, 1e-4):
        return _res(False, {}, ["The room is too noisy compared to your voice. Move closer to the mic, turn off fans/music, or use a headset."])
    return _res(True, {}, ["Clipping risk: lower the input level a bit."] if s > 0.7 else [])
