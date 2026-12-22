import sys
import types

import numpy as np

from jarvis.config import DEFAULTS


def test_gpu_without_cublas_falls_back_to_cpu(monkeypatch):
    made = []

    class FakeModel:
        def __init__(self, name, device, compute_type):
            self.device = device
            made.append((name, device, compute_type))

        def transcribe(self, audio, **kw):
            if self.device == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
            return iter([]), types.SimpleNamespace(language="kk")

        def detect_language(self, audio):
            return "ru", 0.5, [("ru", 0.5), ("kk", 0.3)]

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=lambda: 1))
    monkeypatch.setattr("jarvis.models.ensure", lambda name, progress=None: name)
    from jarvis.stt import STT
    stt = STT(dict(DEFAULTS))
    assert stt.device == "cpu"
    assert made == [("large-v3-turbo", "cuda", "float16"), ("small", "cpu", "int8")]
    assert stt.transcribe(np.zeros(16000, np.float32)) == ("", "kk")


def test_garbage_audio_is_sanitized(monkeypatch):
    seen = {}

    class M:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, audio, **kw):
            seen["ok"] = bool(np.isfinite(audio).all() and np.abs(audio).max() <= 1.0)
            return iter([types.SimpleNamespace(text="!!!!!!", no_speech_prob=0.1)]), types.SimpleNamespace(language="en")

        def detect_language(self, audio):
            return "en", 0.9, [("en", 0.9)]

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=M))
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=lambda: 0))
    monkeypatch.setattr("jarvis.models.ensure", lambda name, progress=None: name)
    from jarvis.stt import STT
    stt = STT(dict(DEFAULTS))
    bad = np.array([np.nan, 1e30, -np.inf, 0.5], np.float32)
    assert stt.transcribe(bad)[0] == "" and seen["ok"]


def test_language_choice_prefers_kazakh_and_ignores_other_languages():
    from jarvis.stt import choose_language
    allowed = ["kk", "ru", "en"]
    assert choose_language([("ru", 0.45), ("kk", 0.2)], allowed, 2.5, "kk") == "kk"
    assert choose_language([("ru", 0.9), ("kk", 0.05)], allowed, 2.5, "kk") == "ru"
    assert choose_language([("tt", 0.4), ("uz", 0.2), ("ru", 0.3)], allowed, 2.5, "kk") == "kk"
    assert choose_language([("en", 0.95)], allowed, 2.5, "kk") == "en"
    assert choose_language([("ja", 0.9)], allowed, 2.5, "kk") == "kk"
