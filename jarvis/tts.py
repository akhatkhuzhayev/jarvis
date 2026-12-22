"""Дауыс: Microsoft Edge Neural (edge-tts). Интернет болмаса — Windows-тың кірістірілген дауысы.

Сөйлемдер кезекке түседі: келесі сөйлем алдын ала дайындалады, сондықтан арасында үзіліс аз.
"""
from __future__ import annotations

import asyncio
import logging
import queue
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from .text import detect_lang

log = logging.getLogger("jarvis.tts")


class Speaker:
    def __init__(self, cfg: dict, on_state: Callable[[bool], None] = lambda s: None):
        self.cfg = cfg
        self.on_state = on_state
        self.text_q: queue.Queue = queue.Queue()
        self.play_q: queue.Queue = queue.Queue()
        self.pending = 0
        self.lock = threading.Lock()
        self.idle = threading.Event()
        self.idle.set()
        self.stop_flag = threading.Event()
        self.dir = Path(tempfile.mkdtemp(prefix="jarvis_tts_"))
        import os
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        pygame.mixer.init(frequency=24000)
        self.pg = pygame
        threading.Thread(target=self._synth_loop, daemon=True).start()
        threading.Thread(target=self._play_loop, daemon=True).start()

    def say(self, text: str, lang: str | None = None) -> None:
        if not text.strip():
            return
        with self.lock:
            self.pending += 1
            self.idle.clear()
        self.stop_flag.clear()
        self.text_q.put((text, lang or detect_lang(text, self.cfg["default_language"])))

    def wait(self, timeout: float = 120) -> None:
        self.idle.wait(timeout)

    def stop(self) -> None:
        """Сөйлеуді бірден тоқтату (пернемен)."""
        self.stop_flag.set()
        for q in (self.text_q, self.play_q):
            while not q.empty():
                try:
                    q.get_nowait()
                    self._done()
                except queue.Empty:
                    break
        self.pg.mixer.music.stop()

    def _done(self) -> None:
        with self.lock:
            self.pending = max(0, self.pending - 1)
            if self.pending == 0:
                self.idle.set()

    def _synth_loop(self) -> None:
        n = 0
        while True:
            text, lang = self.text_q.get()
            n += 1
            path = self.dir / f"s{n % 50}.mp3"
            try:
                asyncio.run(self._edge(text, lang, path))
                self.play_q.put(("file", path))
            except Exception as e:
                log.warning("edge-tts failed (%s); using offline voice", e)
                self.play_q.put(("sapi", text))

    async def _edge(self, text: str, lang: str, path: Path) -> None:
        import edge_tts
        voice = self.cfg["voices"].get(lang, self.cfg["voices"]["en"])
        await edge_tts.Communicate(text, voice, rate=self.cfg["voice_rate"], pitch=self.cfg["voice_pitch"]).save(str(path))

    def _play_loop(self) -> None:
        while True:
            kind, item = self.play_q.get()
            if self.stop_flag.is_set():
                self._done()
                continue
            self.on_state(True)
            try:
                if kind == "file":
                    self.pg.mixer.music.load(str(item))
                    self.pg.mixer.music.play()
                    while self.pg.mixer.music.get_busy() and not self.stop_flag.is_set():
                        time.sleep(0.03)
                    self.pg.mixer.music.unload()
                else:
                    import pyttsx3
                    eng = pyttsx3.init()
                    eng.say(item)
                    eng.runAndWait()
            except Exception as e:
                log.error("playback failed: %s", e)
            finally:
                if self.play_q.empty() and self.text_q.empty():
                    self.on_state(False)
                self._done()
