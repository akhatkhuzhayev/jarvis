"""Микрофон: үздіксіз тыңдап, сөйлеу бөліктерін (VAD) бөліп береді. Дыбыс дискіге жазылмайды."""
from __future__ import annotations

import collections
import queue
import threading
import time

import numpy as np

RATE = 16000
FRAME_MS = 30
FRAME = RATE * FRAME_MS // 1000  # 480 үлгі


class Segmenter:
    """webrtcvad фреймдерінен сөйлеу бөлігін құрастыру (тек логика: микрофонсыз тестілеуге болады)."""

    def __init__(self, is_speech, pre_ms=300, end_silence_ms=800, min_ms=350, max_ms=20000):
        self.is_speech = is_speech
        self.pre = collections.deque(maxlen=pre_ms // FRAME_MS)
        self.end_n = end_silence_ms // FRAME_MS
        self.min_n = min_ms // FRAME_MS
        self.max_n = max_ms // FRAME_MS
        self.active: list[bytes] = []
        self.voiced = 0
        self.silence = 0

    def push(self, frame: bytes) -> bytes | None:
        speech = self.is_speech(frame)
        if not self.active:
            self.pre.append(frame)
            # бөлік үш дауысты фреймнен басталады (шертпе дыбыс оятпайды)
            if speech and sum(1 for f in list(self.pre)[-3:] if self.is_speech(f)) >= 3:
                self.active = list(self.pre)
                self.pre.clear()
                self.voiced, self.silence = 3, 0
            return None
        self.active.append(frame)
        if speech:
            self.voiced += 1
            self.silence = 0
        else:
            self.silence += 1
        if self.silence >= self.end_n or len(self.active) >= self.max_n:
            seg, voiced = b"".join(self.active), self.voiced
            self.active, self.voiced, self.silence = [], 0, 0
            return seg if voiced >= self.min_n else None
        return None

    def reset(self) -> None:
        self.active, self.voiced, self.silence = [], 0, 0
        self.pre.clear()


class Mic:
    def __init__(self, device=None, aggressiveness=2):
        import webrtcvad
        self.vad = webrtcvad.Vad(aggressiveness)
        self.device = device
        self.q: queue.Queue[bytes] = queue.Queue(maxsize=2000)
        self.muted = threading.Event()  # Джарвис сөйлеп тұрғанда өз дауысын естімеуі үшін
        self.level = 0.0                 # HUD үшін дыбыс деңгейі
        self.segmenter = Segmenter(lambda f: self.vad.is_speech(f, RATE))
        self._stream = None
        self.src_rate = RATE
        self.frames = 0
        self.name = "?"

    def _cb(self, indata, frames, t, status):
        self.frames += 1
        b = bytes(indata)
        if self.src_rate != RATE:  # микрофон 16 кГц қолдамаса: 48/44.1 кГц → 16 кГц
            x = np.frombuffer(b, np.int16).astype(np.float32)
            b = np.interp(np.linspace(0, len(x) - 1, FRAME), np.arange(len(x)), x).astype(np.int16).tobytes()
        self.level = float(np.abs(np.frombuffer(b, np.int16)).mean() / 3000)
        if not self.muted.is_set():
            try:
                self.q.put_nowait(b)
            except queue.Full:
                pass

    def start(self) -> None:
        import sounddevice as sd
        try:
            self._stream = sd.RawInputStream(samplerate=RATE, blocksize=FRAME, dtype="int16", channels=1,
                                             device=self.device, callback=self._cb)
        except Exception:
            # кейбір микрофондар (WASAPI) тек өз жиілігінде ашылады
            self.src_rate = int(sd.query_devices(self.device, "input")["default_samplerate"])
            self._stream = sd.RawInputStream(samplerate=self.src_rate, blocksize=self.src_rate * FRAME_MS // 1000,
                                             dtype="int16", channels=1, device=self.device, callback=self._cb)
        self._stream.start()
        try:
            self.name = sd.query_devices(self.device if self.device is not None else sd.default.device[0])["name"]
        except Exception:
            pass

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def alive(self, wait: float = 2.5) -> bool:
        """Микрофоннан шынымен дыбыс келе ме (callback шақырылды ма)."""
        n = self.frames
        time.sleep(wait)
        return self.frames > n

    def mute(self, on: bool) -> None:
        if on:
            self.muted.set()
        else:
            # динамиктегі соңғы жаңғырық өтуі үшін сәл күтеміз, сосын жиналған дыбысты тастаймыз
            time.sleep(0.25)
            self.flush()
            self.muted.clear()

    def flush_tail(self) -> None:
        """Джарвис сөйлеп болғанда: жартылай жиналған бөлікті (жаңғырық) тастау."""
        self.segmenter.reset()

    def flush(self) -> None:
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.segmenter.reset()

    def next_segment(self, timeout: float | None = None) -> np.ndarray | None:
        """Келесі сөйлеу бөлігі (float32, 16 кГц). timeout өтсе — None."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            left = None if deadline is None else deadline - time.monotonic()
            if left is not None and left <= 0 and not self.segmenter.active:
                return None
            try:
                frame = self.q.get(timeout=0.1 if left is None else max(0.05, min(0.1, left)))
            except queue.Empty:
                continue
            seg = self.segmenter.push(frame)
            if seg is not None:
                return np.frombuffer(seg, np.int16).astype(np.float32) / 32768.0
