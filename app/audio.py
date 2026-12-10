"""Microphone, speech-to-text (faster-whisper) and text-to-speech (Edge-TTS). Needs real hardware."""
import asyncio
import os
import queue
import tempfile
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import sounddevice as sd

import core


class Mic:
    BLOCK = 512  # 32 ms at 16 kHz

    def __init__(self, level_cb=None):
        self.q = queue.Queue(maxsize=400)  # ~13 s; audio is dropped while the worker is busy
        self.muted = self.user_muted = self.capturing = self.closed = False
        self.cap, self.level_cb, self.gen = [], level_cb, 0
        self.seg = core.Segmenter()  # one instance, so the noise floor is learned once
        self.stream = sd.InputStream(
            samplerate=core.SR, channels=1, dtype="float32", blocksize=self.BLOCK, callback=self._cb)

    def start(self):
        self.stream.start()

    def close(self):
        self.closed = True
        self.stream.stop()
        self.stream.close()

    def _cb(self, indata, frames, t, status):
        blk = indata[:, 0].copy()
        if self.level_cb:
            self.level_cb(float(np.sqrt(np.mean(blk ** 2))))
        if self.capturing:  # push-to-talk dictation bypasses the wake-name pipeline
            self.cap.append(blk)
        elif not (self.muted or self.user_muted):  # muted while the assistant speaks so it can't hear itself
            try:
                self.q.put_nowait(blk)
            except queue.Full:
                pass

    def drain(self):
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break

    def interrupt(self):
        """Esc: make a waiting next_utterance return None now and forget audio heard so far."""
        self.gen += 1
        self.drain()

    def next_utterance(self, timeout=None):
        """Block until the user finishes a phrase. None on timeout (only when idle), on interrupt() or when closed."""
        seg, gen = self.seg, self.gen
        seg.reset()
        end = None if timeout is None else time.monotonic() + timeout
        while not self.closed and gen == self.gen:
            if end is not None and time.monotonic() > end and not seg.active:
                return None
            try:
                blk = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            out = seg.feed(blk)
            if out is not None:
                return out
        return None

    def start_capture(self):
        self.cap, self.capturing = [], True

    def stop_capture(self):
        self.capturing = False
        blks, self.cap = self.cap, []
        return np.concatenate(blks) if blks else np.zeros(0, np.float32)


class Stt:
    def __init__(self, size):
        from faster_whisper import WhisperModel  # first run downloads the model
        self.m = WhisperModel(size, device="cpu", compute_type="int8")
        self.lock = threading.Lock()

    def _run(self, audio, lang):
        segs, info = self.m.transcribe(
            audio.astype(np.float32), language=lang, beam_size=1, vad_filter=True,
            condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs).strip(), info.language

    def transcribe(self, audio, lang=None):
        """-> (text, language). lang=None: Whisper detects; a guess outside English/Hindi/Telugu is redone."""
        if len(audio) < 0.3 * core.SR:
            return "", None
        with self.lock:
            text, det = self._run(audio, lang)
            if lang is None and det not in core.STT_LANGS:
                det = core.STT_LANG_FIX.get(det, "en")
                text, _ = self._run(audio, det)
            return text, det


class Speaker:
    def __init__(self, mic=None, get_cfg=None):
        self.mic, self.get_cfg = mic, get_cfg  # get_cfg: live config, to honour the "online voice" permission
        self.halt, self.engine = threading.Event(), None

    def stop(self):
        """Esc: cut the speech off now."""
        self.halt.set()
        try:
            import pygame
            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
        except Exception:
            pass
        try:
            if self.engine:
                self.engine.stop()  # shortcut: best effort for the offline voice; the online voice stops reliably
        except Exception:
            pass

    def say(self, text, persona):
        self.halt.clear()
        voice, _ = core.pick_voice(persona, text)
        if self.mic:
            self.mic.muted = True
        path = os.path.join(tempfile.gettempdir(), f"talos_{os.getpid()}.mp3")
        try:
            try:
                if self.get_cfg and not self.get_cfg()["permissions"]["online_voice"]:
                    self._fallback(text)  # offline system voice only: nothing is sent to Microsoft's voice service
                else:
                    asyncio.run(self._edge(text, voice, persona["rate"], persona["pitch"], path))
                    if not self.halt.is_set():
                        self._play(path)
            except Exception as e:  # offline, service change, no audio device...
                print("Online voice failed, using the system voice:", e)
                self._fallback(text)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
            if self.mic:
                time.sleep(0.3)
                self.mic.drain()
                self.mic.muted = False

    @staticmethod
    async def _edge(text, voice, rate, pitch, path):
        import edge_tts
        await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(path)

    def _play(self, path):
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy() and not self.halt.is_set():
            time.sleep(0.05)
        pygame.mixer.music.stop()
        pygame.mixer.music.unload()

    def _fallback(self, text):
        if self.halt.is_set():
            return
        try:
            import pyttsx3
            e = self.engine = pyttsx3.init()
            e.say(text)
            e.runAndWait()
        except Exception as e:
            print("System voice failed too:", e)
