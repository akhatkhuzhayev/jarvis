"""Сөйлеуді мәтінге айналдыру: faster-whisper (компьютерде, интернетсіз)."""
from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger("jarvis.stt")

# Whisper тыныштықта кейде ойдан мәтін «естиді»: мұндайлар елемейміз
HALLUCINATIONS = ("субтитр", "продолжение следует", "thank you for watching", "thanks for watching", "подписывайтесь",
                  "редактор субтитров", "dimatorzok", "amara.org", "спасибо за просмотр", "ставьте лайк", "♪")


def add_cuda_dlls() -> None:
    """pip арқылы орнатылған NVIDIA кітапханаларын (cuBLAS, cuDNN) Windows-қа көрсету."""
    import os
    import sys
    if sys.platform != "win32":
        return
    import site
    roots = site.getsitepackages() + [site.getusersitepackages()]
    for root in roots:
        for lib in ("cublas", "cudnn", "cuda_nvrtc"):
            d = os.path.join(root, "nvidia", lib, "bin")
            if os.path.isdir(d):
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
                try:
                    os.add_dll_directory(d)
                except OSError:
                    pass


def pick_model(cfg: dict, device: str) -> str:
    m = cfg["whisper_model"]
    if m == "auto":  # видеокарта болса — қазақшаны әлдеқайда жақсы танитын үлкен модель
        return "medium" if device == "cuda" else "small"
    return m


def quiet_hf() -> None:
    """Hugging Face жүктеу ескертулерін (symlink, HF_TOKEN) жасыру: олар зиянсыз, тек мазаны алады."""
    import os
    import warnings
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    warnings.filterwarnings("ignore", module="huggingface_hub")
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)


class STT:
    def __init__(self, cfg: dict):
        quiet_hf()
        add_cuda_dlls()
        from faster_whisper import WhisperModel
        self.cfg = cfg
        device = cfg["whisper_device"]
        if device == "auto":
            try:
                import ctranslate2
                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                device = "cpu"
        self.model = None
        if device == "cuda":
            try:
                name = pick_model(cfg, "cuda")
                log.info("whisper %s on cuda (float16)", name)
                self.model = WhisperModel(name, device="cuda", compute_type="float16")
                # Видеокарта кітапханалары (cublas64_12.dll т.б.) тек алғашқы тануда жүктеледі: қазір тексереміз
                list(self.model.transcribe(np.zeros(16000, np.float32), language="kk")[0])
                self.device = "cuda"
            except Exception as e:
                log.warning("GPU unavailable (%s); using CPU", e)
                self.model = None
        if self.model is None:
            name = pick_model(cfg, "cpu")
            log.info("whisper %s on cpu (int8)", name)
            self.model = WhisperModel(name, device="cpu", compute_type="int8")
            self.device = "cpu"

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> tuple[str, str]:
        """(мәтін, тіл). Тіл рұқсат етілгендердің бірі болмаса, әдепкі тілмен қайта танылады."""
        audio = np.clip(np.nan_to_num(audio.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0), -1.0, 1.0)
        text, lang, bad = self._run(audio, language)
        if language is None and lang not in self.cfg["languages"]:
            text, lang, bad = self._run(audio, self.cfg["default_language"])
        if bad or not any(ch.isalpha() for ch in text) or any(h in text.lower() for h in HALLUCINATIONS):
            log.info("ignored (silence/noise): %r", text)
            return "", lang
        return text, lang

    def _run(self, audio, language):
        segs, info = self.model.transcribe(
            audio, language=language, beam_size=5, vad_filter=False, condition_on_previous_text=False,
            initial_prompt="Джарвис, Jarvis.", temperature=0.0,
        )
        segs = list(segs)
        text = " ".join(s.text.strip() for s in segs).strip()
        bad = not segs or all(s.no_speech_prob > 0.85 for s in segs)
        return text, (language or info.language), bad
