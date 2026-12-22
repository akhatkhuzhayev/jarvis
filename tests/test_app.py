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

    def flush_tail(self):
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

        def ask(self, text, lang, ctx, on_sentence, on_status, cancel=None):
            asked.append((text, lang))
            on_sentence("Сағат он екі, сэр.")
            return "Сағат он екі, сэр."

    monkeypatch.setattr(app, "Brain", FakeBrain)
    monkeypatch.setattr(app, "warm_up", lambda: None)
    j = app.Jarvis({**DEFAULTS, "auto_update": False})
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


def make_jarvis(monkeypatch, texts):
    FakeSTT.texts = list(texts)
    monkeypatch.setitem(sys.modules, "jarvis.tts", types.SimpleNamespace(Speaker=FakeSpeaker))
    monkeypatch.setattr(app, "warm_up", lambda: None)

    class B:
        def __init__(self, *a):
            pass
    monkeypatch.setattr(app, "Brain", B)
    j = app.Jarvis({**DEFAULTS, "auto_update": False})
    j.stt = FakeSTT(None)
    j.speaker.stopped = 0
    j.speaker.stop = lambda: setattr(j.speaker, "stopped", j.speaker.stopped + 1)
    return j


def test_barge_in_stop_command_and_echo(monkeypatch):
    j = make_jarvis(monkeypatch, ["Ауа райы бүгін суық, сэр", "Джарвис, тоқта", "Джарвис, музыканы қос"])
    j.say("Ауа райы бүгін суық, сэр. Кешке қар жауады.")
    seg = np.zeros(1600, np.float32)
    j.check_interrupt(seg)  # өз дауысының жаңғырығы — елемейміз
    assert j.speaker.stopped == 0 and not j.cancel.is_set()
    j.check_interrupt(seg)  # «Джарвис, тоқта»
    assert j.speaker.stopped == 1 and j.cancel.is_set() and j.pending is None and j._awake()
    j.say("бұл айтылмауы керек")
    assert "бұл айтылмауы керек" not in j.speaker.said
    j.cancel.clear()
    j.check_interrupt(seg)  # «Джарвис, музыканы қос» — жаңа команда
    assert j.pending == ("музыканы қос", "kk")


def test_random_speech_does_not_interrupt(monkeypatch):
    j = make_jarvis(monkeypatch, ["кеше кинода болдым", "тоқта енді"])
    j.check_interrupt(np.zeros(1600, np.float32))
    assert j.speaker.stopped == 0
    j.check_interrupt(np.zeros(1600, np.float32))  # «тоқта» ояту сөзінсіз де жұмыс істейді
    assert j.speaker.stopped == 1


def test_own_voice_after_speech_is_not_a_command(monkeypatch):
    """Динамиктен шыққан өз сөзі (сөйлеп тұрғанда басталған бөлік) командаға айналмауы керек — әйтпесе цикл."""
    j = make_jarvis(monkeypatch, ["Of course, sir, here is more information"])
    echo = np.zeros(32000, np.float32)  # 2 секунд: Джарвис сөзі біткенше басталған

    class Mic:
        def __init__(self):
            self.items = [echo]

        def next_segment(self, timeout=None):
            if self.items:
                return self.items.pop(0)
            j.running = False
            return None
    j.mic = Mic()
    j.spoke_until = time.monotonic()  # Джарвис дәл қазір сөйлеп болды
    j.ears_loop()
    assert j.segments.empty()
    assert j.speaker.stopped == 0


def test_english_needs_clear_probability():
    from jarvis.stt import choose_language
    assert choose_language([("en", 0.5), ("kk", 0.1), ("ru", 0.2)], ["kk", "ru", "en"], 2.5, "kk") != "en"
    assert choose_language([("en", 0.9), ("kk", 0.02)], ["kk", "ru", "en"], 2.5, "kk") == "en"
