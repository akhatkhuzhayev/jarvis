"""Джарвистің толық циклі жалған микрофон/тану/дауыс/мимен: «Джарвис, ...» → ми → жауап дыбысталады."""
import sys
import threading
import time
import types

import numpy as np

import jarvis.app as app
from jarvis.config import DEFAULTS


class FakeSpeaker:
    def __init__(self, cfg, on_state=None):
        self.said = []
        self.idle = threading.Event()
        self.idle.set()

    def say(self, text, lang=None):
        self.said.append(text)

    def wait(self, timeout=0):
        pass

    def stop(self):
        pass


class FakeMic:
    def __init__(self, device=None, aggr=2):
        self.queue = [np.zeros(16000, np.float32), np.zeros(16000, np.float32)]
        self.name, self.level = "Fake mic", 0.0

    def start(self):
        pass

    def alive(self, wait=0):
        return True

    def stop(self):
        pass

    def flush(self):
        pass

    def mute(self, on):
        pass

    def next_segment(self, timeout=None):
        if self.queue:
            return self.queue.pop(0)
        time.sleep(0.05)
        return None


class FakeSTT:
    texts = ["кеше кино көрдім", "Джарвис, сағат қанша?"]

    def __init__(self, cfg, progress=None):
        self.name, self.device = "fake", "cpu"

    def transcribe(self, audio, language=None):
        return self.texts.pop(0), "kk"


def test_full_loop_wake_word_to_spoken_answer(monkeypatch):
    monkeypatch.setitem(sys.modules, "jarvis.tts", types.SimpleNamespace(Speaker=FakeSpeaker))
    monkeypatch.setitem(sys.modules, "jarvis.audio", types.SimpleNamespace(Mic=FakeMic))
    monkeypatch.setitem(sys.modules, "jarvis.stt", types.SimpleNamespace(STT=FakeSTT))
    asked = []

    class FakeBrain:
        def __init__(self, cfg, registry):
            pass

        def ask(self, text, lang, ctx, on_sentence, on_status):
            asked.append((text, lang))
            on_sentence("Сағат он екі, сэр.")
            return "Сағат он екі, сэр."

    monkeypatch.setattr(app, "Brain", FakeBrain)
    monkeypatch.setattr(app, "warm_up", lambda: None)
    j = app.Jarvis(dict(DEFAULTS))
    t = threading.Thread(target=j.listen_loop, daemon=True)
    t.start()
    for _ in range(100):
        if asked:
            break
        time.sleep(0.05)
    j.running = False
    assert asked == [("сағат қанша?", "kk")]  # бірінші сөйлем (ояту сөзісіз) елеусіз қалды
    assert j.speaker.said[0].startswith("Қайырлы")  # сәлемдесу
    assert "Сағат он екі, сэр." in j.speaker.said
