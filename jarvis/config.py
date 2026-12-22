"""Баптаулар: әдепкі мәндер + жоба түбіріндегі config.json (пайдаланушы өзгерте алады)."""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("jarvis.config")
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
    "languages": ["kk", "ru"],  # ағылшынша керек болса: ["kk", "ru", "en"]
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


def lenient_json(text: str) -> dict:
    """Қолмен өзгертілген config.json-да жиі кездесетін қателерді кешіреді: жақшадан тыс қосылған жол,
    жетіспейтін не артық үтір, Python-ша True/False. Әр «"кілт": мән» жолын бөлек оқиды."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    out: dict = {}
    depth, buf = 0, ""
    for line in text.splitlines():
        stripped = line.strip().rstrip(",")
        if not buf and stripped.startswith("{"):  # сыртқы ашылатын жақша
            stripped = stripped[1:].strip()
        delta = stripped.count("{") + stripped.count("[") - stripped.count("}") - stripped.count("]")
        while depth + delta < 0 and stripped.endswith("}"):  # сыртқы жабылатын жақша
            stripped, delta = stripped[:-1].rstrip().rstrip(","), delta + 1
        if not buf and not stripped:
            continue
        buf = (buf + "\n" + stripped) if buf else stripped
        depth += delta
        if depth > 0:
            continue
        frag = buf.rstrip(",").replace(": True", ": true").replace(": False", ": false").replace(": None", ": null")
        buf, depth = "", 0
        try:
            out.update(json.loads("{" + frag + "}"))
        except json.JSONDecodeError:
            log.warning("config.json: skipped unreadable line: %s", frag[:80])
    return out


def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    f = ROOT / "config.json"
    if f.exists():
        text = f.read_text(encoding="utf-8-sig")
        try:
            user = json.loads(text)
        except json.JSONDecodeError as e:
            user = lenient_json(text)
            log.warning("config.json had a mistake (%s); repaired it, original saved as config.json.bak", e)
            try:
                (ROOT / "config.json.bak").write_text(text, encoding="utf-8")
                f.write_text(json.dumps(user, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        if user.get("whisper_model") in ("medium", "large-v3") and not user.get("model_migrated"):
            # Бұрын жүктеу қатып қалғанда уақытша қойылған: енді қазақшаны жақсырақ әрі жылдам танитын turbo
            user["whisper_model"], user["model_migrated"] = "auto", True
            try:
                f.write_text(json.dumps(user, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    DATA.mkdir(exist_ok=True)
    return cfg
