"""Микрофон мен дауысты тексеру: test_mic.bat арқылы іске қосылады.

1) микрофондар тізімі, 2) 5 секунд жазып, дыбыс деңгейі, 3) Whisper не естігені және «Джарвис» танылды ма,
4) Джарвистің дауысы шыға ма.
"""
from __future__ import annotations

import time

import numpy as np

from . import config
from .text import split_wake


def record(sd, device, seconds: float) -> np.ndarray:
    """16 кГц моно жазу (int16 — барлық драйверде дұрыс). Микрофон 16 кГц қолдамаса, өз жиілігінде жазып түрлендіреді."""
    try:
        rec = sd.rec(int(seconds * 16000), samplerate=16000, channels=1, dtype="int16", device=device)
        sd.wait()
        return rec[:, 0].astype(np.float32) / 32768.0
    except Exception:
        rate = int(sd.query_devices(device, "input")["default_samplerate"])
        rec = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="int16", device=device)
        sd.wait()
        x = rec[:, 0].astype(np.float32) / 32768.0
        return np.interp(np.linspace(0, len(x) - 1, int(seconds * 16000)), np.arange(len(x)), x).astype(np.float32)


def mme_inputs(sd) -> list[int]:
    """Windows-та әр микрофон бірнеше рет (MME, DirectSound, WASAPI, WDM-KS) көрінеді. MME — ең сенімдісі."""
    apis = sd.query_hostapis()
    out = [i for i, d in enumerate(sd.query_devices())
           if d["max_input_channels"] > 0 and apis[d["hostapi"]]["name"] == "MME"]
    return out or [i for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]


def scan_inputs(sd):
    """Әр микрофоннан 1.5 секунд жазып, ең қатты еститінін табу. (нөмір, аты, деңгей) немесе None."""
    seen, best = set(), None
    for i in mme_inputs(sd):
        d = sd.query_devices(i)
        name = d["name"].strip()
        if name[:28] in seen or any(w in name.lower() for w in ("stereo mix", "стерео микшер", "what u hear", "loopback")):
            continue
        seen.add(name[:28])
        try:
            peak = float(np.abs(np.nan_to_num(record(sd, i, 1.5))).max())
        except Exception:
            continue
        print(f"  [{i}] {name[:45]:45} деңгей {peak:.3f} {'#' * min(30, int(peak * 60))}")
        if best is None or peak > best[2]:
            best = (i, name, peak)
    return best if best and best[2] >= 0.02 else None


def save_mic(idx: int) -> None:
    import json
    f = config.ROOT / "config.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    data["mic_device"] = idx
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    import sounddevice as sd
    from . import __version__
    cfg = config.load()
    print(f"JARVIS нұсқасы {__version__}   ({config.ROOT})")
    print("=" * 60, "\n1) МИКРОФОНДАР\n")
    default_in = sd.default.device[0]
    for i, d in enumerate(sd.query_devices()):
        if i in mme_inputs(sd):
            mark = "  <== әдепкі" if i == default_in else ""
            print(f"  [{i}] {d['name']} ({sd.query_hostapis(d['hostapi'])['name']}){mark}")
    dev = cfg["mic_device"]
    print(f"\n  Қазір қолданылатыны: {dev if dev is not None else 'әдепкі'}")

    print("\n" + "=" * 60, "\n1б) ҚАЙ МИКРОФОН ЕСТИДІ? ENTER басқан соң «бір, екі, үш...» деп ҮЗДІКСІЗ санай беріңіз\n")
    input("  Дайын болсаңыз ENTER... ")
    best = scan_inputs(sd)
    if best is None:
        print("\n  ⚠ Ешбір микрофон дыбыс бермеді!")
        print("    Windows → Параметры → Конфиденциальность и защита → Микрофон:")
        print("      «Доступ к микрофону» = Вкл, «Разрешить классическим приложениям доступ к микрофону» = Вкл.")
        print("    Микрофон компьютерге қосулы ма, үстіндегі Mute батырмасы басылмаған ба — тексеріңіз.")
    else:
        idx, name, peak = best
        if dev != idx:
            save_mic(idx)
            dev = idx
            print(f"\n  ✓ Ең жақсы еститіні: [{idx}] {name} (деңгей {peak:.3f}). config.json-ға жазылды.")
        else:
            print(f"\n  ✓ Таңдалған микрофон жақсы естиді: [{idx}] {name} (деңгей {peak:.3f}).")

    print("\n" + "=" * 60, "\n2) ЖАЗУ: 3-2-1 деген соң «Джарвис, блокнотты аш» деп айтыңыз\n")
    for n in (3, 2, 1):
        print(f"  {n}…")
        time.sleep(0.7)
    print("  >>> СӨЙЛЕҢІЗ (5 секунд) <<<")
    audio = record(sd, dev, 5)
    peak = float(np.abs(audio).max())
    print(f"\n  Ең жоғары деңгей: {peak:.3f}")
    if peak < 0.01:
        print("  ⚠ Микрофон дыбыс бермей тұр! Windows → Параметрлер → Құпиялылық → Микрофон рұқсатын,")
        print("    дұрыс микрофон таңдалғанын (жоғарыдағы тізім) және микрофонның өшірулі емес екенін тексеріңіз.")
    elif peak < 0.05:
        print("  ⚠ Дыбыс өте әлсіз. Микрофонға жақынырақ сөйлеңіз немесе Windows-та микрофон деңгейін көтеріңіз.")
    else:
        print("  ✓ Микрофон жұмыс істеп тұр.")

    print("\n" + "=" * 60, f"\n3) WHISPER — алғашқы рет модель жүктеледі, күтіңіз…\n")
    from .stt import STT
    stt = STT(cfg)
    print(f"  Құрылғы: {'видеокарта (GPU) ✓' if stt.device == 'cuda' else 'процессор (CPU)'}")
    text, lang = stt.transcribe(audio)
    print(f"  Естігені ({lang}): «{text}»")
    ok, cmd = split_wake(text, cfg["wake_words"])
    print("  ✓ «Джарвис» танылды. Команда: «%s»" % cmd if ok else "  ✗ «Джарвис» танылмады. Анық, сәл баяу айтып көріңіз; осы мәтінді маған жіберіңіз.")

    print("\n" + "=" * 60, "\n4) ДАУЫС\n")
    from .tts import Speaker
    sp = Speaker(cfg)
    sp.say("Сәлеметсіз бе, сэр. Мені естіп тұрсыз ба?", "kk")
    time.sleep(0.5)
    sp.wait(30)
    print("  Дауыс естілсе — бәрі дұрыс. Естілмесе: динамик/құлаққап дыбысын және интернетті тексеріңіз.")
    print("\nДайын. Осы терезенің скриншотын жіберуге болады (онда кілт жоқ).")


if __name__ == "__main__":
    main()
