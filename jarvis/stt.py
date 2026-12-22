"""Сөйлеуді мәтінге айналдыру: faster-whisper (компьютерде, интернетсіз)."""
from __future__ import annotations

import logging
import threading
from typing import Callable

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
    if m == "kazakh":  # kazakh_model.bat орнатқан қазақша модель
        from .config import DATA
        path = DATA / "models" / "whisper-kk"
        if (path / "model.bin").exists():
            return str(path)
        log.warning("kazakh model not installed (run kazakh_model.bat); using the standard model")
        m = "auto"
    if m == "auto":  # видеокарта болса — қазақшаны әлдеқайда жақсы танитын үлкен модель
        return "large-v3" if device == "cuda" else "small"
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


def _warmup(model, timeout: float = 90) -> None:
    """Видеокарта кітапханалары алғашқы тануда жүктеледі. Қатып қалса не қате берсе — RuntimeError."""
    box: dict = {}

    def run() -> None:
        try:
            list(model.transcribe(np.zeros(16000, np.float32), language="kk")[0])
            box["ok"] = True
        except Exception as e:  # noqa: BLE001
            box["err"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if "err" in box:
        raise RuntimeError(str(box["err"]))
    if not box.get("ok"):
        raise RuntimeError(f"warm-up did not finish in {timeout:.0f}s")


class STT:
    def __init__(self, cfg: dict, progress: Callable[[str], None] = lambda s: None):
        quiet_hf()
        add_cuda_dlls()
        from faster_whisper import WhisperModel

        from .models import ensure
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
                path = ensure(name, progress)
                log.info("whisper %s on cuda (float16)", name)
                progress("Видеокартаға жүктелуде…")
                self.model = WhisperModel(path, device="cuda", compute_type="float16")
                _warmup(self.model)
                self.device, self.name = "cuda", name
            except Exception as e:
                log.warning("GPU unavailable (%s); using CPU", e)
                self.model = None
        if self.model is None:
            name = pick_model(cfg, "cpu")
            path = ensure(name, progress)
            log.info("whisper %s on cpu (int8)", name)
            self.model = WhisperModel(path, device="cpu", compute_type="int8")
            self.device, self.name = "cpu", name
        log.info("speech recognition ready: %s on %s", self.name, self.device)

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> tuple[str, str]:
        """(мәтін, тіл). Тіл тек рұқсат етілгендердің (kk/ru/en) ішінен таңдалады, қазақшаға басымдық беріледі."""
        audio = np.clip(np.nan_to_num(audio.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0), -1.0, 1.0)
        forced = self.cfg.get("stt_language", "auto")
        if language is None and forced in self.cfg["languages"]:
            language = forced
        if language is None:
            try:
                _, _, probs = self.model.detect_language(audio)
                language = choose_language(probs, self.cfg["languages"], self.cfg.get("kk_bias", 2.5),
                                           self.cfg["default_language"], self.cfg.get("en_min_prob", 0.6))
            except Exception as e:
                log.warning("language detection failed: %s", e)
                language = self.cfg["default_language"]
        text, bad = self._run(audio, language)
        log.info("recognized (%s): %r", language, text)
        if bad or not any(ch.isalpha() for ch in text) or any(h in text.lower() for h in HALLUCINATIONS):
            log.info("ignored (silence/noise): %r", text)
            return "", language
        return text, language

    def _run(self, audio, language):
        segs, info = self.model.transcribe(
            audio, language=language, beam_size=5, vad_filter=False, condition_on_previous_text=False,
            initial_prompt=PROMPTS.get(language, PROMPTS["en"]), temperature=(0.0, 0.2, 0.4),
            hotwords="Джарвис",
        )
        segs = list(segs)
        text = " ".join(s.text.strip() for s in segs).strip()
        bad = not segs or all(s.no_speech_prob > 0.85 for s in segs)
        return text, bad


# Whisper-ге «қандай сөздер күтілетінін» көрсететін мысалдар: дұрыс жазылу мен қазақ әріптерін (қ, ә, ұ, ң…) жақсартады
PROMPTS = {
    "kk": "Джарвис, блокнотты аш. Хромды аш. Телеграмды жап. Дыбысты қос, музыканы тоқтат. "
          "Сағат қанша? Ауа райы қандай? Жүктеулер қалтасын аш. Компьютерді өшір. Иә, сэр. Рақмет.",
    "ru": "Джарвис, открой блокнот. Включи музыку. Сколько времени? Какая погода? Выключи компьютер. Да, сэр.",
    "en": "Jarvis, open Notepad. Play some music. What time is it? What's the weather? Shut down the computer. Yes, sir.",
}


def choose_language(probs: list[tuple[str, float]], allowed: list[str], kk_bias: float, default: str,
                    en_min: float = 0.6) -> str:
    """Whisper қазақшаны жиі орыс/татар/өзбек деп қателеседі: тек рұқсат етілген тілдерді салыстырып,
    қазақшаның ықтималдығын kk_bias есе күшейтеміз. Мысалы kk=0.2, ru=0.45 → 0.2×2.5=0.5 > 0.45 → kk.
    Татар, башқұрт, өзбек, қырғыз ықтималдығы да қазақшаға қосылады (дыбысы ұқсас)."""
    p = dict(probs)
    turkic = sum(p.get(x, 0.0) for x in ("tt", "ba", "uz", "ky", "tk", "az"))
    score = {lang: p.get(lang, 0.0) for lang in allowed}
    if "kk" in score:
        score["kk"] = (score["kk"] + turkic) * kk_bias
    if "en" in score and p.get("en", 0.0) < en_min:
        score["en"] = 0.0  # Whisper шуды, жаңғырықты, анық емес сөзді жиі «ағылшынша» дейді: тек анық болса ғана
    best = max(score, key=score.get)
    return best if score[best] > 0 else default
