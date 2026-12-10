#!/usr/bin/env python3
"""Talos: a voice assistant for Windows. Local brain (Ollama), your own wake name, savable personalities.

  python app.py enroll            name it, then say the name 5 times
  python app.py                   run (same as: python app.py run)
  python app.py persona list|show NAME|use NAME|new
  python app.py voices [--lang hi]   list Edge-TTS voices (checks the names in your personas)
  python app.py say "text"        hear the current persona's voice
  python app.py check hand|eyes|name|mic|all   guided tests that tune Talos to you
  python app.py doctor            checks everything Talos needs and says how to fix what is wrong
  python app.py persona presets   install the ready-made male/female personalities

Hold F9 anywhere to dictate: release and the text is typed into the focused app.
Tap Ctrl three times to open the typed chat. Everything else (settings, automations, tests) is in the tray panel.
"""
import argparse
import asyncio
import datetime
import json
import math
import getpass
import os
import re
import sys
import threading
import time

import core
import selftest
import gestures
import audit
import doctor
import drive
import esc
import logs
import intents
import mousewatch
import screen


def cmd_enroll(a):
    import audio
    cfg = core.load_config()
    name = (a.name or input("Name for your assistant: ")).strip().lower()
    if not re.fullmatch(r"[\w ]{2,20}", name):
        sys.exit("Name must be 2-20 letters, digits or spaces.")
    mic = audio.Mic()
    mic.start()
    print(f'Say "{name}" five times, one at a time, in your normal voice, with a short pause between.')
    samples = []
    while len(samples) < 5:
        print(f"  {len(samples) + 1}/5 - say it now ...", flush=True)
        u = mic.next_utterance(timeout=15)
        if u is None:
            sys.exit("I didn't hear anything. Check your microphone and run enroll again.")
        samples.append(u)
    mic.close()
    try:
        wake = core.Wake.enroll(name, samples)
    except ValueError as e:
        sys.exit(f"{e}. Run enroll again, in a quiet room, saying it the same way each time.")
    wake.save()
    cfg["name"] = name
    core.save_config(cfg)
    print(f'Saved. I will answer to "{name}". Only your voice samples\' features are stored, not the audio.')


def cmd_persona(a):
    core.ensure_defaults()
    cfg = core.load_config()
    if a.action == "list":
        for n in core.list_personas():
            print(("* " if n == cfg["persona"] else "  ") + n)
    elif a.action == "show":
        print(json.dumps(core.load_persona(a.name), indent=2, ensure_ascii=False))
    elif a.action == "use":
        cfg["persona"] = core.load_persona(a.name)["name"]
        core.save_config(cfg)
        print("Now using", cfg["persona"])
    elif a.action == "presets":
        import profiles
        made = profiles.install_presets()
        print(f"Installed {len(made)} personas." if made else "Presets already installed.")
    elif a.action == "new":
        base = core.DEFAULT_PERSONAS["butler"]
        ask = lambda q, d="": input(f"{q}{f' [{d}]' if d else ''}: ").strip() or d
        p = {"name": ask("Persona name (a-z, 0-9, - _)").lower(),
             "style": ask("Describe the personality and how it talks"),
             "voices": {k: ask(f"{k} voice", base["voices"][k]) for k in core.LANGS},
             "rate": ask("Speaking rate", "+0%"), "pitch": ask("Pitch", "+0Hz")}
        try:
            core.save_persona(p)
        except ValueError as e:
            sys.exit(f"Not saved: {e}")
        print(f"Saved. Activate it with: python app.py persona use {p['name']}")


def cmd_voices(a):
    import edge_tts
    for v in asyncio.run(edge_tts.list_voices()):
        if not a.lang or v["Locale"].lower().startswith(a.lang.lower()):
            print(v["ShortName"], v["Gender"])


def cmd_say(a):
    import audio
    core.ensure_defaults()
    audio.Speaker().say(a.text, core.load_persona(core.load_config()["persona"]))


ACK = {"en": "Yes?", "hi": "जी?", "te": "చెప్పండి?"}  # spoken when you say just the name, so you know it heard you


class Ctl:
    """Everything the panel, tray and workers share. One live config dict; every change is saved at once."""

    def __init__(self, a, qt, bus):
        import actions
        import brain
        import tracker
        import automations
        self.a, self.qt, self.bus = a, qt, bus
        self.cfg_ = core.load_config()
        self.persona = core.load_persona(self.cfg_["persona"])
        self.wake, self.wake_base = core.Wake.load(), None
        if self.wake:
            self.wake_base = self.wake.threshold
            self.tune_threshold()
        self.mic = self.stt = self.speaker = None
        self.mic_lock, self.level = threading.Lock(), 0.0
        self.stop, self.mail_pw = threading.Event(), None  # mail password: this session only, never written anywhere
        self.br = brain.Brain(self.cfg_)
        self.tracker = tracker.Tracker(self.cfg, lambda s: bus.status.emit(s))
        self.act = actions.Actions(self.cfg, self.on_scroller, self.on_app)
        self.auto_list, self.auto_problems = automations.load_all(core.list_personas())
        self.sched = automations.Scheduler(self.auto_list, self.cfg_["automations"])
        self.panel = self.chatbox = self.hud = self.logscr = None
        self.workers = False
        self._live = None
        self.say_lock = threading.Lock()  # one voice at a time: an answer waits for the acknowledgement before it
        self.log, self.last_say, self.last_lang = [], "", None  # voice-log turns (YOU / TALOS) and the last reply, for "repeat that"
        self.scanning, self.pending_q, self.mail_count, self._lvl_t, self.reply_speak = False, "", 0, 0.0, True
        self.pending, self.last_undo = None, None  # a risky action waiting for "yes"; the action that undoes the last one
        self.epoch, self.state, self.state_t = 0, "idle", 0.0  # epoch: Esc bumps it, so work started before Esc never runs its action
        self.held, self.cheld = threading.Event(), threading.Event()  # F9 dictation / F8 command key currently held

    # ------------------------------------------------------------ config
    def cfg(self):
        return self.cfg_

    def save(self):
        core.save_config(self.cfg_)

    def perm(self, k):
        return self.cfg_["permissions"][k]

    def set_perm(self, k, v):
        self.cfg_["permissions"][k] = bool(v)
        self.save()
        self.apply()

    def st(self, s):
        """Announce a state to the HUD. While a screen scan is running, the conversation loop must not flip the HUD back to idle."""
        self.state, self.state_t = s, time.monotonic()
        if not (self.scanning and s in ("listening", "thinking", "idle")):
            self.bus.state.emit(s)

    ACTIVE = ("wake", "listening", "thinking", "speaking", "dictating")

    def esc_active(self):
        """True while Esc belongs to Talos. Idle: Esc goes to your apps as normal. The 90 s limit means a stuck state can never swallow Esc for long."""
        return bool(self.cfg_.get("esc_cancel", True)) and self.state in self.ACTIVE and time.monotonic() - self.state_t < 90

    def cancel(self):
        """Esc: stop listening, thinking and speaking. Runs nothing, closes nothing; an action already started cannot be undone by it."""
        self.epoch += 1
        self.pending = None
        if self.speaker:
            self.speaker.stop()
        if self.mic:
            self.mic.interrupt()
            if self.held.is_set() or self.cheld.is_set():
                self.held.clear()
                self.cheld.clear()
                self.mic.stop_capture()  # the recording is thrown away
        self.state = "idle"
        self.bus.state.emit("idle")
        self.bus.caption.emit("Cancelled.")
        logs.log.info("Cancelled with Esc")

    def apply(self):
        """Called after any setting changes: start or stop what the permissions and toggles say."""
        self.bus.hud.emit({"screen_on": self.perm("screen")})
        self.tracker.sync()
        if self.perm("mic") and self.mic is None:
            self.start_audio()

    # ------------------------------------------------------------ speaking
    def get_speaker(self):
        if self.speaker is None:
            try:
                import audio
                self.speaker = audio.Speaker(self.mic, self.cfg)
            except Exception as e:  # no audio libraries/device: stay silent, text still shows
                print("Speech output unavailable:", e)
                return None
        return self.speaker

    def add_log(self, who, text, tag):
        logs.log.info("%s [%s] %s", who, tag, text)
        self.log = (self.log + [(who, time.strftime("%H:%M:%S"), text, tag)])[-8:]
        self.bus.hud.emit({"log": self.log})

    def say(self, text, speak=True, log=True):
        self.bus.caption.emit(text)
        self.last_say = text
        if log:
            self.add_log("TALOS", text, "SPOKEN" if speak else "TEXT")
        with self.say_lock:
            sp = self.get_speaker() if speak else None
            if sp:
                self.st("speaking")
                sp.say(text, self.persona)
                self.st("scanning" if self.scanning else "idle")

    def do(self, action, why, heard="", source="voice"):
        """Run one action and write it to the audit trail (what was said, why Talos chose it, what happened)."""
        res = self.act.run(action)
        audit.record(source, heard, why, action, res or "done")
        return res

    def respond(self, text, speak=True):
        """One request, from voice or from the chat box. Instant commands first, the LLM only for the rest."""
        import brain
        t0, ep, src = time.monotonic(), self.epoch, "voice" if speak else "typed"
        self.reply_speak = speak  # a screen answer arrives later, from another thread, and must speak (or not) like this request
        self.add_log("YOU", text, (self.last_lang or "TEXT").upper() if speak else "TEXT")
        self.st("thinking")
        a = self.sched.by_voice(text)
        if a:
            self.run_auto(a)
            self.st("idle")
            return f"Running {a['name']}."
        norm = re.sub(r"[^\w\s']", "", text.lower()).strip()
        if self.pending and time.monotonic() < self.pending[1] and norm in core.YES | core.NO:  # answer to "Close chrome? Say yes"
            todo, self.pending = self.pending[0], None
            say = (self.do(todo, "confirmed by you", text, src) or "Done.") if norm in core.YES else "Okay, cancelled."
            self.st("idle")
            self.say(say, speak)
            return say
        self.pending = None
        if norm in core.UNDO_PHRASES:
            todo, self.last_undo = self.last_undo, None
            say = (self.do(todo, "undo", text, src) or "Undone.") if todo else "There is nothing I can undo."
            self.st("idle")
            self.say(say, speak)
            return say
        personas = core.list_personas()
        hit = intents.match(text, personas)
        if self.a.debug:
            print(f"heard: {text!r} -> {'command ' + str(hit[1]) if hit else 'sent to the LLM'}")
        try:
            say, action = hit or self.br.chat(text, self.persona, self.wake.name if self.wake else self.cfg_["name"], personas)
            if ep != self.epoch:  # Esc was pressed meanwhile: drop the answer, run nothing
                return ""
            if action and action["type"] == "persona":
                self.use_persona(action["arg"])
            elif action and self.cfg_["confirm_risky"] and core.is_risky(action):
                self.pending = (action, time.monotonic() + 20)
                audit.record(src, text, "asked you to confirm", action, "waiting for yes")
                say = f"Close {action['arg'] if action['type'] == 'close' else 'this window'}? Say yes to confirm."
            elif action:
                say = self.do(action, "voice command" if hit else "AI suggestion", text, src) or say
                self.last_undo = core.inverse(action) or self.last_undo
        except brain.BrainError as e:
            say, action = str(e), None
        except Exception as e:  # e.g. pyautogui fail-safe; never kill the loop
            print("Action failed:", e)
            say, action = "That didn't work.", None
        say = say or ("" if action and action["type"] in ("hud", "key") else "Done." if action else "")
        self.st("idle")
        self.bus.hud.emit({"lat": "%.1f S" % (time.monotonic() - t0)})
        if say:
            self.say(say, speak)
        return say

    def chat(self):
        self.bus.chat_toggle.emit()

    def on_chat(self, text):
        def work():
            say = self.respond(text, speak=self.cfg_["chat"]["speak"])
            self.bus.chat_line.emit("Talos", say or "(done)")
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ audio
    def start_audio(self):
        import audio
        try:
            self.mic = audio.Mic(level_cb=self._level)
            self.mic.start()
            if self.speaker:
                self.speaker.mic = self.mic
        except Exception as e:
            self.mic = None
            self.bus.caption.emit(f"Microphone problem: {e}")
            return
        if self.stt is None:  # not again after a restart (waking from sleep): loading the speech model is slow
            threading.Thread(target=self._load_stt, daemon=True).start()
        if not self.workers:
            self.workers = True
            threading.Thread(target=self.loop, daemon=True).start()

    def _level(self, v):
        self.level = v
        self.bus.level.emit(v)
        now = time.monotonic()
        if now - self._lvl_t > 0.4:  # the voice-log header shows the real input level, a few times a second
            self._lvl_t = now
            db = "%d" % max(-90, round(20 * math.log10(max(v, 1e-5))))
            self.bus.hud.emit({"inp": db + " dBFS", "audio": f"16 KHZ | MIC {db} DBFS | LANGUAGE {(self.last_lang or '--').upper()} | LLM {self.cfg_['ollama_model'].upper()}"})

    def _load_stt(self):
        import audio
        self.stt = audio.Stt(self.cfg_["whisper_model"])

    def mute(self, m):
        if self.mic:
            self.mic.user_muted = m
        self.bus.hud.emit({"mic_on": not m})

    def transcribe(self, audio_):
        if self.stt is None:
            self.bus.caption.emit("Speech model is still loading...")
            return ""
        lang = None if self.cfg_["stt_language"] == "auto" else self.cfg_["stt_language"]
        text, self.last_lang = self.stt.transcribe(audio_, lang=lang)
        return text

    def tune_threshold(self):
        """Judge by the enrolled threshold x your scale, pulled below any distance that falsely woke Talos before (never below 0.8 x enrolled)."""
        t = self.wake_base * self.cfg_["wake_threshold_scale"]
        if f := self.cfg_.get("wake_false"):
            t = max(min(t, 0.95 * min(f)), 0.8 * self.wake_base)
        self.wake.threshold = t

    def greet(self):
        if not self.cfg_["greet"]:
            return
        name = (self.cfg_["user_name"] or getpass.getuser()).replace(".", " ").replace("_", " ").title()
        lang = self.cfg_["stt_language"] if self.cfg_["stt_language"] in ("hi", "te") else "en"
        self.say(core.greeting(name, datetime.datetime.now(), lang, self.mail_count))

    def watch_resume(self):
        """Hello at start and after the laptop wakes. A frozen process (sleep) shows as a long gap between ticks; the microphone and
        camera streams often die in sleep, so they are restarted too."""
        time.sleep(4)
        self.greet()
        prev = time.time()
        while not self.stop.is_set():
            time.sleep(5)
            now = time.time()
            woke, prev = now - prev > 45, now
            if woke:
                time.sleep(4)  # Wi-Fi, audio and camera come back a moment after the lid opens
                old, self.mic = self.mic, None
                if old is not None:
                    try:
                        old.close()
                    except Exception:
                        pass
                    self.start_audio()
                self.tracker.stop()
                self.tracker.sync()
                self.greet()

    def false_trigger(self, d):
        self.cfg_["wake_false"] = (self.cfg_.get("wake_false", []) + [round(float(d), 3)])[-8:]
        self.tune_threshold()
        self.save()

    def loop(self):
        while not self.stop.is_set():
            if self.mic is None or self.wake is None:
                time.sleep(0.5)
                continue
            with self.mic_lock:  # guided tests take this lock to have the mic to themselves
                utt = self.mic.next_utterance(timeout=1)
                if utt is None:
                    continue
                hit, end, d = self.wake.match(utt)
                if self.a.debug:
                    print(f"distance {d:.2f} / threshold {self.wake.threshold:.2f}")
                if not hit:
                    continue
                self.converse(utt, end, d)

    def converse(self, utt, end, d=0.0):
        bus, mic, ep = self.bus, self.mic, self.epoch
        name_alone = core.voiced_seconds(utt[end:], core._frame_rms(utt).max()) < 0.3
        if name_alone and d > 0.9 * self.wake.threshold:  # a bare name must be a clear match; an unclear one is probably other speech
            return
        self.st("wake")
        time.sleep(0.3)  # let the activation burst play
        self.st("listening")
        rest = utt[end:]
        if name_alone:  # answer, then wait for the command
            if self.cfg_["wake_ack"]:
                self.say(ACK.get(self.last_lang, ACK["en"]), log=False)
                mic.drain()
            self.st("listening")
            rest = mic.next_utterance(timeout=6)
            if ep != self.epoch:  # Esc while waiting for the command
                return
            self.st("thinking")
            pre = self.transcribe(rest) if rest is not None else ""
            if len(pre) < 2:  # nobody followed up: it was not you calling
                self.false_trigger(d)
                self.st("idle")
                mic.drain()
                return
        else:
            pre = None
            rest = utt[max(0, end - core.SR // 10):]  # the name-end estimate can clip the first sound of the command
        while rest is not None and not self.stop.is_set() and ep == self.epoch:
            self.st("thinking")
            text, pre = (pre if pre is not None else self.transcribe(rest)), None
            if len(text) < 2 or ep != self.epoch:
                break
            bus.caption.emit(f"\u201c{text}\u201d")
            self.respond(text)
            if ep != self.epoch:
                return
            mic.drain()
            self.st("listening")
            rest = mic.next_utterance(timeout=self.cfg_["follow_up_seconds"])  # follow-up without the name
        if ep != self.epoch:
            return
        self.st("idle")
        bus.caption.emit("")
        mic.drain()

    # ------------------------------------------------------------ keys: F9 dictation and Ctrl x3
    def start_keys(self):
        from pynput import keyboard
        K = keyboard.Key
        dkey = getattr(K, str(self.cfg_["dictation_key"]), None)
        if dkey is None:
            print(f"dictation_key {self.cfg_['dictation_key']!r} isn't a key pynput knows (try f8, f9, f10, scroll_lock).")
        ckey = getattr(K, str(self.cfg_["command_key"]), None)
        taps, held, cheld = core.TapCounter(self.cfg_["chat"]["taps"]), self.held, self.cheld
        is_ctrl = lambda k: k in (K.ctrl, K.ctrl_l, K.ctrl_r)

        def press(k):
            taps.press(is_ctrl(k), time.monotonic())
            if k == ckey and not cheld.is_set():  # hold, speak a command, let go: no name needed
                if not (self.perm("mic") and self.mic):
                    self.bus.caption.emit("Allow the microphone in Permissions first (Allow everything).")
                    return
                cheld.set()
                self.st("listening")
                self.mic.start_capture()
            if k == dkey and not held.is_set():
                if not (self.perm("mic") and self.perm("control") and self.mic):
                    self.bus.caption.emit("Allow microphone and keyboard control in Permissions to dictate.")
                    return
                held.set()
                self.st("dictating")  # not "listening": dictating must not throw the full-screen HUD over your work
                self.mic.start_capture()

        def release(k):
            if self.cfg_["chat"]["hotkey"] and taps.release(is_ctrl(k), time.monotonic()):
                self.bus.chat_toggle.emit()
            if k == ckey and cheld.is_set():
                cheld.clear()
                threading.Thread(target=self.command, args=(self.mic.stop_capture(),), daemon=True).start()
            if k == dkey and held.is_set():
                held.clear()
                threading.Thread(target=self.dictate, args=(self.mic.stop_capture(),), daemon=True).start()

        guard = esc.EscGuard(self.esc_active, lambda: threading.Thread(target=self.cancel, daemon=True).start())
        box = []

        def esc_filter(msg, data):  # Windows only: runs before any program sees the key; suppress_event() hides it from them
            if guard.handle(msg, data.vkCode):
                box[0].suppress_event()

        box.append(keyboard.Listener(on_press=press, on_release=release, win32_event_filter=esc_filter))
        box[0].start()

    def command(self, audio_):
        ep = self.epoch
        self.st("thinking")
        text = self.transcribe(audio_)
        if ep != self.epoch:
            return
        if len(text) < 2:
            self.bus.caption.emit("I didn't catch that. Hold the key, speak, then let go.")
            self.st("idle")
            return
        self.bus.caption.emit(f"\u201c{text}\u201d")
        self.respond(text)

    def dictate(self, audio_):
        import actions
        ep = self.epoch
        self.st("dictating")
        try:
            text = self.transcribe(audio_)
            if text and ep == self.epoch:
                text = self.br.clean(text) if self.cfg_["dictation_cleanup"] else text
                actions.paste(text + " ")
                self.bus.hud.emit({"dictation": '"' + text[:160] + '"'})
        except Exception as e:
            print("Dictation failed:", e)
        finally:
            if ep == self.epoch:
                self.st("idle")

    # ------------------------------------------------------------ personas
    def personas(self):
        return core.list_personas()

    def fetch_voices(self):
        if not self.perm("online_voice"):  # asking Microsoft for its voice list is network traffic too: only with the permission
            self._live = set()
            return
        try:
            import edge_tts
            self._live = {v["ShortName"] for v in asyncio.run(edge_tts.list_voices())}
        except Exception:
            self._live = set()  # offline: no filtering (the catalog is used as is)

    def voices_live(self):
        return self._live or None  # filled in the background at start so the panel never waits on the network

    def save_persona(self, p):
        core.save_persona(p)

    def use_persona(self, name):
        self.persona = core.load_persona(name)
        self.cfg_["persona"] = self.persona["name"]
        self.save()

    def preview_voice(self, p):
        import audio
        sp = audio.Speaker(None, None)
        sp.say(f"Hello, I am {self.cfg_['name']}. This is how I sound.", p)

    # ------------------------------------------------------------ screen reading, pointing, HUD commands
    def on_app(self, t, arg):
        """Called by Actions (permission already checked). Returns a sentence to speak, or None."""
        if t == "hud":
            return self.hud_cmd(arg)
        if t == "screen":
            threading.Thread(target=self.read_screen, args=(arg, None), daemon=True).start()
        elif t == "point":
            self.pending_q = arg
            self.bus.point.emit()
        elif t == "timer":
            secs, _, label = arg.partition("|")
            threading.Timer(int(secs), lambda: self.say(f"Time's up. {label}".strip())).start()  # shortcut: lost if Talos closes, no persistence
        return None

    def screen_geo(self):
        try:
            sc = self.qt.primaryScreen()
            g = sc.geometry()
            return g.width(), g.height(), sc.devicePixelRatio()
        except Exception:
            return 1920, 1080, 1.0

    def on_pointed(self, ev):
        """The HUD saw a circle or a hover (or nothing, ev=None). Read just that part of the screen."""
        if ev is None:
            threading.Thread(target=self.say, args=("I didn't see you point at anything.",), daemon=True).start()
            return
        w, h, k = self.screen_geo()
        threading.Thread(target=self.read_screen, args=(self.pending_q, mousewatch.region_for(ev, w, h, k)), daemon=True).start()

    def read_screen(self, question, region):
        self.scanning = True
        self.bus.state.emit("scanning")
        try:
            title = screen.window_title()
            ans = screen.read(self.cfg_, question, region)
            self.bus.hud.emit({"summary": ans, "window": ("WINDOW: " + title.upper()) if title else "SCREEN"})
        except screen.ScreenError as e:
            ans = str(e)
            self.bus.hud.emit({"clear": True})
        except Exception as e:  # never kill the loop
            print("Screen read failed:", e)
            ans = "That didn't work."
            self.bus.hud.emit({"clear": True})
        finally:
            self.scanning = False
        self.say(ans, self.reply_speak)
        return ans

    def hud_cmd(self, arg):
        if arg == "hide":
            self.bus.hud.emit({"clear": True})
        elif arg == "repeat":
            if self.last_say:
                self.say(self.last_say, True, log=False)
            return "Nothing to repeat yet." if not self.last_say else None
        elif arg == "log":
            self.bus.log_toggle.emit()
        elif arg == "clear":
            self.log = []
            self.bus.hud.emit({"log": []})
        return None

    def screen_now(self):
        msg = self.do({"type": "screen", "arg": ""}, "tray menu", source="tray")
        if msg:
            self.bus.caption.emit(msg)

    def on_log_action(self, act):
        if act in ("clear", "repeat"):
            self.hud_cmd(act)
        elif act == "mic":
            self.mute(bool(self.mic and not self.mic.user_muted))
        elif act == "screen":
            self.screen_now()
        elif act == "mail":
            a = next((x for x in self.auto_list if x["id"] == "mail-report"), None)
            if a:
                self.run_auto(a)

    # ------------------------------------------------------------ pendrive
    def shutdown(self):
        """Release the mic, camera and Ollama. Also called when the drive is pulled, so it must not touch the drive."""
        self.stop.set()
        for fn in (self.tracker.stop, lambda: self.mic and self.mic.close(), drive.stop_our_ollama):
            try:
                fn()
            except Exception:
                pass

    def on_drive_lost(self):
        print("The Talos drive was removed: stopping.")
        self.shutdown()
        self.bus.quit.emit()
        t = threading.Timer(3, os._exit, args=(0,))  # if Qt can't finish (its files are gone), end the process anyway
        t.daemon = True
        t.start()

    # ------------------------------------------------------------ camera / tracking
    def on_scroller(self, arg):
        c = self.cfg_
        if not self.perm("control"):
            return "Allow 'control the mouse and keyboard' in Permissions first."
        c["hand"]["enabled"] = arg == "pinch"
        c["eyes"]["enabled"] = arg == "blink"
        self.save()
        self.tracker.sync()
        return {"pinch": "Hand control on.", "blink": "Eye control on.", "off": "Camera control off."}[arg]

    def set_track(self, kind, on):
        self.cfg_[kind]["enabled"] = on
        self.save()
        if on and not (self.perm("camera") and self.perm("control")):
            self.bus.caption.emit("Allow camera and mouse control in Permissions first.")
        self.tracker.sync()

    # ------------------------------------------------------------ guided checks
    @staticmethod
    def _fmt(title, r):
        head = f"{title}: works. Settings saved." if r["ok"] else f"{title}: needs attention."
        lines = [head] + r["advice"]
        if r.get("measured"):
            lines.append(f"(your name scored {r['measured']['name']}, other phrases {r['measured']['others']}; lower is a closer match)")
        return "\n".join(lines)

    def check(self, kind, say):
        import calib
        import selftest
        r = None
        if kind == "gaze":  # a dimmed screen with 9 dots; no mirror window (it would cover dots)
            def tell(s):
                say(s)
                self.bus.caption.emit(s)
            try:
                r = self.tracker.run_check(selftest.run_gaze, tell, lambda x, y: self.bus.gaze_target.emit(x, y), lambda: self.tracker.gaze)
            finally:
                self.bus.gaze_target.emit(-1, -1)
                self.bus.caption.emit("")
            title = "Eye cursor"
        elif kind in ("hand", "eyes"):
            fn = selftest.run_hand if kind == "hand" else selftest.run_eyes
            self.bus.mirror_show.emit(True)  # live mirror of the camera, with your hand / eyes drawn on it
            def tell(s):
                say(s)
                self.bus.mirror_text.emit(s)
            try:
                r = self.tracker.run_check(fn, tell, self.cfg_, on_frame=self.bus.mirror_frame.emit)
            finally:
                self.bus.mirror_show.emit(False)
            title = "Hand tracking" if kind == "hand" else "Eye tracking"
        else:
            if self.mic is None:
                return "Microphone isn't on. Allow it in Permissions."
            with self.mic_lock:
                if kind == "name":
                    if self.wake is None:
                        return "No name enrolled yet. Use 'Change name' first."
                    self.wake.threshold = self.wake_base  # judge against the original threshold, not the tuned one
                    try:
                        r = selftest.run_name(lambda: self.mic.next_utterance(timeout=8), say, self.wake, self.wake.name)
                    finally:
                        self.tune_threshold()
                    title = "Name pronunciation"
                else:
                    r = selftest.run_mic(lambda: self.level, say)
                    title = "Microphone"
        if r["ok"]:
            if kind == "gaze" and not self.cfg_["permissions"]["control"]:
                r["advice"] = r["advice"] + ["It needs 'Control the mouse and keyboard' in Permissions to move the cursor."]
            calib.apply_result(self.cfg_, r)
            if kind == "name":
                self.cfg_["wake_false"] = []  # the test just measured your voice properly: forget the guesses
                self.tune_threshold()
            self.save()
            if kind == "gaze":
                self.apply()  # starts the camera tracker if it wasn't running
        return self._fmt(title, r)

    def doctor(self, say=None):
        say and say("Checking...")
        return doctor.format(doctor.run(self.cfg_))

    def teach_gesture(self, name, action, say):
        """Record the pose you hold now as a gesture called `name` that does `action`."""
        if not re.fullmatch(r"[\w ]{2,20}", name):
            return "The gesture name must be 2-20 letters, digits or spaces."
        if action not in gestures.EYE_ACTIONS:
            return "Pick an action first."
        others = [x for x in self.cfg_["gestures"] if x["name"] != name]
        def tell(s):
            say(s)
            self.bus.mirror_text.emit(s)
        self.bus.mirror_show.emit(True)
        try:
            r = self.tracker.run_check(selftest.run_teach, tell, others, on_frame=self.bus.mirror_frame.emit)
        finally:
            self.bus.mirror_show.emit(False)
        if not r["ok"]:
            return "Not saved. " + " ".join(r["advice"])
        self.cfg_["gestures"] = others + [{"name": name, "action": action, "tpl": r["tpl"], "tol": r["tol"]}]
        self.save()
        on = "" if self.cfg_["hand"]["enabled"] else " Turn on Hand control (Hand & eyes) so it works."
        return f'Saved: "{name}" does {action}. Make the pose and hold it half a second.{on}'

    def delete_gesture(self, name):
        self.cfg_["gestures"] = [x for x in self.cfg_["gestures"] if x["name"] != name]
        self.save()

    def rename(self, name, say):
        if not re.fullmatch(r"[\w ]{2,20}", name):
            return "The name must be 2-20 letters, digits or spaces."
        if self.mic is None:
            return "Microphone isn't on. Allow it in Permissions."
        with self.mic_lock:
            samples = []
            while len(samples) < 5:
                say(f'Say "{name}" ({len(samples) + 1}/5) ...')
                u = self.mic.next_utterance(timeout=15)
                if u is None:
                    return "I didn't hear anything. Check your microphone and try again."
                samples.append(u)
            try:
                wake = core.Wake.enroll(name, samples)
            except ValueError as e:
                return f"{e}. Try again in a quiet room, saying it the same way each time."
            wake.save()
            self.wake, self.wake_base = wake, wake.threshold
            self.cfg_["name"], self.cfg_["wake_threshold_scale"] = name, 1.0
            self.save()
        return f'Saved. I will answer to "{name}".'

    # ------------------------------------------------------------ automations
    def autos(self):
        return self.auto_list

    def mail_spoken(self):
        import mailreport
        if not self.mail_pw:
            raise RuntimeError("Run the mail report once from the panel to unlock it for this session.")
        spoken, path = mailreport.run_report(self.cfg_, self.mail_pw)
        with open(path, encoding="utf-8") as f:
            self.mail_count = mailreport.attention_count(f.read())
        self.bus.hud.emit({"mail": self.mail_count})
        self.bus.chat_line.emit("Talos", f"{spoken}\nReport saved: {path}")
        return spoken

    def run_auto(self, a):
        import automations
        if "mail" in automations.needs(a) and not self.mail_pw:
            if threading.current_thread() is threading.main_thread() and self.perm("mail"):  # only the GUI thread can show the dialog
                from PySide6.QtWidgets import QInputDialog, QLineEdit
                pw, ok = QInputDialog.getText(None, "Mail report", "App password (kept only until you quit Talos):", QLineEdit.Password)
                self.mail_pw = pw if ok and pw else None
        ctx = {"act": lambda act, n=a["name"]: self.do(act, "automation: " + n, source="automation"), "speak": lambda t: self.say(t, True),  # reminders are meant to be heard
               "mail": self.mail_spoken, "sleep": time.sleep}
        granted = [k for k, v in self.cfg_["permissions"].items() if v]

        def work():
            for p in automations.run(a, ctx, granted=granted):
                self.bus.chat_line.emit("Talos", p)
                self.bus.caption.emit(p)
        self.sched.mark(a, datetime.datetime.now())
        self.save()
        threading.Thread(target=work, daemon=True).start()

    def scheduler_loop(self):
        while not self.stop.wait(30):
            try:
                for a in self.sched.due(datetime.datetime.now()):
                    self.run_auto(a)
            except Exception as e:
                print("Scheduler error:", e)

    # ------------------------------------------------------------ data
    def open_data(self):
        try:
            os.startfile(core.HOME)
        except (AttributeError, OSError):
            print("Data folder:", core.HOME)

    def delete_voice_data(self):
        try:
            os.remove(os.path.join(core.HOME, "wake.npz"))
        except FileNotFoundError:
            pass
        self.wake = self.wake_base = None


PORT = 47831  # the one-Talos lock; also how "Start Talos" re-opens the panel and "Stop Talos" quits it


def tell_running(cmd, port=PORT):
    """Send 'show' or 'quit' to the Talos that is already running. False if none answers."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as c:
            c.sendall(cmd.encode())
        return True
    except OSError:
        return False


def serve_lock(lock, on_cmd):
    """Answer 'show' / 'quit' from a second launch or Stop Talos. Local connections only (the lock is bound to 127.0.0.1)."""
    lock.listen(2)
    while True:
        try:
            c, _ = lock.accept()
        except OSError:
            return
        with c:
            try:
                c.settimeout(1)
                on_cmd(c.recv(16).strip().lower())
            except OSError:
                pass


def background_setup():
    """Talos runs without a console window. Give print() somewhere to go, and keep tools it starts (PowerShell, taskkill) from flashing windows."""
    for n in ("stdout", "stderr"):
        if getattr(sys, n) is None:
            setattr(sys, n, open(os.devnull, "w"))
    if os.name == "nt":
        import subprocess
        orig = subprocess.Popen.__init__

        def init(self, *a, **k):
            k["creationflags"] = k.get("creationflags", 0) | 0x08000000  # CREATE_NO_WINDOW; windowed programs are unaffected
            orig(self, *a, **k)
        subprocess.Popen.__init__ = init


def cmd_run(a):
    import profiles
    import ui
    import panel
    from PySide6.QtWidgets import QApplication

    core.ensure_defaults()
    import socket
    lock = socket.socket()  # one Talos at a time: two would fight over the microphone
    try:
        lock.bind(("127.0.0.1", 47831))
    except OSError:
        tell_running("show")  # already running (in the background): open its panel instead of starting a second one
        return print("Talos is already running in the background; I opened its panel.")
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    bus = ui.Bus()
    ctl = Ctl(a, qt, bus)
    cfg = ctl.cfg()
    if not cfg["setup_done"]:
        profiles.install_presets()
        dlg = panel.FirstRun(cfg)
        dlg.exec()
        cfg["permissions"].update(dlg.result_perms())
        cfg["setup_done"] = True
        ctl.save()
    threading.Thread(target=ctl.fetch_voices, daemon=True).start()
    for p in ctl.auto_problems:
        print("Automation file problem:", p)
    ui.load_fonts(os.path.join(core.HOME, "fonts"))
    ctl.hud = ui.HudOverlay(bus, ctl.cfg)
    ctl.hud.pointed.connect(ctl.on_pointed)
    bus.point.connect(ctl.hud.start_point)
    ctl.logscr = ui.LogScreen(bus)
    ctl.logscr.action.connect(ctl.on_log_action)
    bus.log_toggle.connect(ctl.logscr.toggle)
    ctl.mirror = ui.Mirror(bus)
    ctl.gaze_target = ui.GazeTarget(bus)
    ctl.chatbox = ui.ChatBox(bus)
    ctl.chatbox.submitted.connect(ctl.on_chat)
    ctl.panel = panel.Panel(ctl)
    bus.status.connect(lambda s: (logs.log.info("tracker: %s", s), ctl.panel.refresh_status(s)))
    bus.quit.connect(qt.quit)
    show_panel = lambda: (ctl.panel.show(), ctl.panel.raise_(), ctl.panel.activateWindow())
    bus.show_panel.connect(show_panel)
    on_lock = lambda m: {b"show": bus.show_panel, b"quit": bus.quit}[m].emit() if m in (b"show", b"quit") else None
    threading.Thread(target=serve_lock, args=(lock, on_lock), daemon=True).start()
    tray = ui.Tray({"panel": show_panel, "chat": ctl.chat, "log": ctl.logscr.toggle, "readscreen": ctl.screen_now, "mute": ctl.mute,
                    "hand": lambda v: ctl.set_track("hand", v), "eyes": lambda v: ctl.set_track("eyes", v),
                    "screen": lambda v: ctl.set_perm("screen", v), "quit": bus.quit.emit},
                   cfg["hand"]["enabled"], cfg["eyes"]["enabled"], cfg["permissions"]["screen"])
    if drive.DriveWatch(core.HOME, ctl.on_drive_lost).start():
        print("Running from a Talos drive: Talos stops by itself if the drive is removed.")
    threading.Thread(target=ctl.br.warm, daemon=True).start()  # load the model now so the first question isn't the slow one
    ctl.start_keys()
    threading.Thread(target=ctl.scheduler_loop, daemon=True).start()
    threading.Thread(target=ctl.watch_resume, daemon=True).start()
    ctl.apply()
    tray.showMessage("Talos is running", "It keeps running in the background, even with no window open. "
                     "Esc cancels listening. Quit: tray icon (^ near the clock) > Quit, or 'Stop Talos.bat'.")
    if ctl.wake is None:
        show_panel()
        ctl.panel.nav.setCurrentRow(1)
        bus.caption.emit("Choose a name for me in Voice & language.")
    print(f"Ready. {'Say \"' + ctl.wake.name + '\", ' if ctl.wake else ''}hold {cfg['command_key'].upper()} and speak a command, hold {cfg['dictation_key'].upper()} to dictate, "
          "tap Ctrl 3 times to chat. Settings: tray icon > Open Talos panel.")
    try:
        qt.exec()
    finally:
        ctl.shutdown()


KEEP_ON_ERASE = {"hf", "ollama-models", "fonts", "models", "setup-done.txt"}  # the downloaded programs' models: erasing your data must not force a re-download


def erase_data(home):
    """Delete everything personal in the data folder (settings, your voice name, notes, personas, logs, audit trail, per-PC permissions). -> names removed."""
    import shutil
    gone = []
    for n in sorted(os.listdir(home)) if os.path.isdir(home) else []:
        if n in KEEP_ON_ERASE:
            continue
        p = os.path.join(home, n)
        shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        gone.append(n)
    return gone


def cmd_erase(a):
    if tell_running("ping"):
        return print("Talos is running. Double-click 'Stop Talos.bat' first, then try again.")
    print("Erased:", ", ".join(erase_data(core.HOME)) or "nothing (no data found)")


def cmd_check(a):
    """Guided tests from the terminal (the panel has the same tests as buttons)."""
    import calib
    import selftest
    import audio
    import tracker
    cfg = core.load_config()
    show = lambda t: print("  >", t, flush=True)
    kinds = ["hand", "eyes", "name", "mic"] if a.what == "all" else [a.what]
    for k in kinds:
        print(f"\n== {k} ==")
        if k in ("hand", "eyes"):
            tk = tracker.Tracker(lambda: cfg)
            r = tk.run_check(selftest.run_hand if k == "hand" else selftest.run_eyes, show, cfg)
        else:
            mic = audio.Mic(level_cb=lambda v: None)
            mic.start()
            lv = {"v": 0.0}
            mic.level_cb = lambda v: lv.update(v=v)
            try:
                if k == "mic":
                    r = selftest.run_mic(lambda: lv["v"], show)
                else:
                    wake = core.Wake.load()
                    if wake is None:
                        sys.exit("No name enrolled yet. Run: python app.py enroll")
                    r = selftest.run_name(lambda: mic.next_utterance(timeout=8), show, wake, wake.name)
            finally:
                mic.close()
        print(Ctl._fmt(k, r))
        if r["ok"]:
            calib.apply_result(cfg, r)
            core.save_config(cfg)


def main():
    ap = argparse.ArgumentParser(description="Talos voice assistant")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("run").add_argument("--debug", action="store_true", help="print wake-name distances")
    sub.add_parser("enroll").add_argument("--name")
    pp = sub.add_parser("persona")
    pp.add_argument("action", choices=["list", "show", "use", "new", "presets"])
    pp.add_argument("name", nargs="?")
    sub.add_parser("voices").add_argument("--lang")
    sub.add_parser("say").add_argument("text")
    sub.add_parser("doctor")
    sub.add_parser("erase")
    sub.add_parser("check").add_argument("what", choices=["hand", "eyes", "name", "mic", "all"])
    a = ap.parse_args()
    background_setup()
    logs.setup(core.HOME)
    if a.cmd == "erase":
        return cmd_erase(a)
    if a.cmd == "doctor":
        return print(doctor.format(doctor.run(core.load_config())))
    if a.cmd in (None, "run"):
        a.debug = getattr(a, "debug", False)
        return cmd_run(a)
    if a.cmd == "persona" and a.action in ("show", "use") and not a.name:
        ap.error(f"persona {a.action} needs a NAME")
    {"enroll": cmd_enroll, "persona": cmd_persona, "voices": cmd_voices, "say": cmd_say, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    main()
