"""Баптаулар: әдепкі мәндер + жоба түбіріндегі config.json (пайдаланушы өзгерте алады)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"  # жад, журнал, уақытша дыбыс файлдары

DEFAULTS: dict = {
    # Ми
    "model": "claude-opus-5-6",
    "effort": "medium",           # low — жылдамырақ, high — ойлырақ
    "web_search": True,           # жаңалық, ауа райы, бағам: интернеттен іздеу
    # Ояту сөзі: Whisper мәтінінде осылардың бірі болса, Джарвис тыңдайды
    "wake_words": ["джарвис", "жарвис", "джервис", "жарбис", "чарвис", "джарвіс", "jarvis", "jervis", "djarvis"],
    "follow_up_seconds": 8,       # жауаптан кейін ояту сөзінсіз тыңдайтын уақыт
    # Дауысты тану
    "whisper_model": "auto",      # auto: видеокарта болса large-v3 (қазақшаны ең жақсы таниды), әйтпесе small
    "stt_language": "auto",       # auto — тілді өзі анықтайды; "kk" — әрқашан қазақша тану (ең дәл, егер тек қазақша сөйлесеңіз)
    "kk_bias": 2.5,               # auto режимде қазақшаға басымдық (1 — басымдықсыз)
    "whisper_device": "auto",     # auto/cpu/cuda
    "languages": ["kk", "ru", "en"],
    "default_language": "kk",
    "mic_device": None,           # None — жүйенің әдепкі микрофоны
    "vad_aggressiveness": 2,      # 0..3: шулы бөлмеде 3
    # Дауыс (Microsoft Edge Neural). Нақты адамның дауысы көшірілмейді.
    "voices": {"kk": "kk-KZ-DauletNeural", "ru": "ru-RU-DmitryNeural", "en": "en-GB-RyanNeural"},
    "voice_rate": "+4%",
    "voice_pitch": "-4Hz",
    # Интерфейс
    "hud": True,
    "hud_corner": "bottom-right",  # top-left/top-right/bottom-left/bottom-right
    "hud_size": 150,
    "hotkey": "ctrl+alt+j",
    "show_heard": True,           # ояту сөзі танылмаса, не естігенін шеңбер астында көрсету       # ояту сөзінсіз тыңдауды бастау
    "conversation_reset_minutes": 10,
    "en_min_prob": 0.6,           # ағылшыншаға тек Whisper анық сенімді болса ауысады
    "barge_in": True,             # Джарвис сөйлеп тұрғанда «Джарвис, тоқта» / «Джарвис, <жаңа команда>» деп бөлуге болады
    "auto_update": True,          # жаңа нұсқа шықса, Джарвис өзі айтып, рұқсат сұрайды
    "update_repo": "akhatkhuzhayev/jarvis",
}


def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    f = ROOT / "config.json"
    if f.exists():
        user = json.loads(f.read_text(encoding="utf-8"))
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    DATA.mkdir(exist_ok=True)
    return cfg
