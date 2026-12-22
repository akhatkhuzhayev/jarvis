"""Микрофон мен дауысты тексеру: test_mic.bat арқылы іске қосылады.

1) микрофондар тізімі, 2) 5 секунд жазып, дыбыс деңгейі, 3) Whisper не естігені және «Джарвис» танылды ма,
4) Джарвистің дауысы шыға ма.
"""
from __future__ import annotations

import time

import numpy as np

from . import config
from .text import split_wake


def main() -> None:
    import sounddevice as sd
    cfg = config.load()
    print("=" * 60, "\n1) МИКРОФОНДАР\n")
    default_in = sd.default.device[0]
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            mark = "  <== әдепкі" if i == default_in else ""
            print(f"  [{i}] {d['name']} ({sd.query_hostapis(d['hostapi'])['name']}){mark}")
    dev = cfg["mic_device"]
    print(f"\n  Қолданылатыны: {dev if dev is not None else 'әдепкі'}  (config.json → \"mic_device\": нөмір)")

    print("\n" + "=" * 60, "\n2) ЖАЗУ: 3-2-1 деген соң «Джарвис, блокнотты аш» деп айтыңыз\n")
    for n in (3, 2, 1):
        print(f"  {n}…")
        time.sleep(0.7)
    print("  >>> СӨЙЛЕҢІЗ (5 секунд) <<<")
    try:
        rec = sd.rec(int(5 * 16000), samplerate=16000, channels=1, dtype="float32", device=dev)
        sd.wait()
    except Exception:
        rate = int(sd.query_devices(dev, "input")["default_samplerate"])
        rec = sd.rec(int(5 * rate), samplerate=rate, channels=1, dtype="float32", device=dev)
        sd.wait()
        x = rec[:, 0]
        rec = np.interp(np.linspace(0, len(x) - 1, 5 * 16000), np.arange(len(x)), x)[:, None]
    audio = rec[:, 0].astype(np.float32)
    peak = float(np.abs(audio).max())
    print(f"\n  Ең жоғары деңгей: {peak:.3f}")
    if peak < 0.01:
        print("  ⚠ Микрофон дыбыс бермей тұр! Windows → Параметрлер → Құпиялылық → Микрофон рұқсатын,")
        print("    дұрыс микрофон таңдалғанын (жоғарыдағы тізім) және микрофонның өшірулі емес екенін тексеріңіз.")
    elif peak < 0.05:
        print("  ⚠ Дыбыс өте әлсіз. Микрофонға жақынырақ сөйлеңіз немесе Windows-та микрофон деңгейін көтеріңіз.")
    else:
        print("  ✓ Микрофон жұмыс істеп тұр.")

    print("\n" + "=" * 60, f"\n3) WHISPER ({cfg['whisper_model']}) — алғашқы рет модель жүктеледі, күтіңіз…\n")
    from .stt import STT
    stt = STT(cfg)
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
