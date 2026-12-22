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

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=lambda: 1))
    from jarvis.stt import STT
    stt = STT(dict(DEFAULTS))
    assert stt.device == "cpu"
    assert made == [("medium", "cuda", "float16"), ("small", "cpu", "int8")]
    assert stt.transcribe(np.zeros(16000, np.float32)) == ("", "kk")
