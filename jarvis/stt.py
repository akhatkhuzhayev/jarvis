"""Сөйлеуді мәтінге айналдыру: faster-whisper (компьютерде, интернетсіз)."""
from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger("jarvis.stt")

# Whisper тыныштықта кейде ойдан мәтін «естиді»: мұндайлар елемейміз
HALLUCINATIONS = ("субтитр", "продолжение следует", "thank you for watching", "thanks for watching", "подписывайтесь",
                  "редактор субтитров", "dimatorzok", "amara.org", "спасибо за просмотр", "ставьте лайк", "♪")


class STT:
    def __init__(self, cfg: dict):
        from faster_whisper import WhisperModel
        self.cfg = cfg
        device = cfg["whisper_device"]
        if device == "auto":
            try:
                import ctranslate2
                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                device = "cpu"
        compute = "float16" if device == "cuda" else "int8"
        log.info("whisper %s on %s (%s)", cfg["whisper_model"], device, compute)
        self.model = WhisperModel(cfg["whisper_model"], device=device, compute_type=compute)

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> tuple[str, str]:
        """(мәтін, тіл). Тіл рұқсат етілгендердің бірі болмаса, әдепкі тілмен қайта танылады."""
        text, lang, bad = self._run(audio, language)
        if language is None and lang not in self.cfg["languages"]:
            text, lang, bad = self._run(audio, self.cfg["default_language"])
        if bad or any(h in text.lower() for h in HALLUCINATIONS):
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
