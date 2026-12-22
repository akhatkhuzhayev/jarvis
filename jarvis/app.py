"""Джарвистің жүрегі: тыңдау → тану → ояту сөзі → ми → дауыс. Барлық бөлікті біріктіреді."""
from __future__ import annotations

import logging
import random
import socket
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

from . import config
from .brain import Brain
from .text import detect_lang, parse_confirmation, split_wake
from .tools import Context
from .tools.system import build, warm_up

log = logging.getLogger("jarvis")

ACK = {"kk": ["Иә, сэр?", "Тыңдап тұрмын, сэр.", "Қызметіңіздемін, сэр."], "ru": ["Да, сэр?", "Слушаю, сэр.", "К вашим услугам, сэр."],
       "en": ["Yes, sir?", "At your service, sir.", "Listening, sir."]}
AGAIN = {"kk": "Кешіріңіз, сэр, иә ма, жоқ па?", "ru": "Простите, сэр, да или нет?", "en": "Sorry, sir, yes or no?"}


def greeting(lang: str) -> str:
    h = time.localtime().tm_hour
    part = 0 if 5 <= h < 12 else 1 if 12 <= h < 18 else 2
    return {
        "kk": ["Қайырлы таң, сэр.", "Қайырлы күн, сэр.", "Қайырлы кеш, сэр."][part] + " Барлық жүйелер дайын.",
        "ru": ["Доброе утро, сэр.", "Добрый день, сэр.", "Добрый вечер, сэр."][part] + " Все системы в норме.",
        "en": ["Good morning, sir.", "Good afternoon, sir.", "Good evening, sir."][part] + " All systems are online.",
    }[lang]


class Jarvis:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.running = True
        self.sleeping = False
        self.follow_until = 0.0
        self.trigger = threading.Event()
        self.mic = self.stt = self.hud = None
        self.lang = cfg["default_language"]
        self.registry = build()
        warm_up()
        self.brain = Brain(cfg, self.registry)
        self.ctx = Context(confirm=self.confirm, announce=self.announce, control=self.control, lang=self.lang)
        from .tts import Speaker
        self.speaker = Speaker(cfg, on_state=self._speaking)

    # ---------------------------------------------------------------- күй
    def status(self, s: str) -> None:
        if self.hud:
            self.hud.set_state(s)

    def caption(self, text: str) -> None:
        log.info("» %s", text)
        if self.hud:
            self.hud.show(text)

    def _speaking(self, on: bool) -> None:
        if self.mic:
            self.mic.mute(on)
        self.status("speaking" if on else ("sleeping" if self.sleeping else "listening" if self._awake() else "idle"))

    def _awake(self) -> bool:
        return time.monotonic() < self.follow_until

    def say(self, text: str, lang: str | None = None) -> None:
        self.speaker.say(text, detect_lang(text, lang or self.lang))

    # ---------------------------------------------------------------- құралдарға арналған мүмкіндіктер
    def confirm(self, question: str) -> bool:
        """Сұрақты дауыстап қойып, «иә/жоқ» жауабын күту. Түсініксіз немесе үнсіз болса — жоқ."""
        self.caption(question)
        self.say(question)
        self.speaker.wait()
        for attempt in range(2):
            self.status("listening")
            seg = self.mic.next_segment(timeout=7)
            if seg is None:
                return False
            text, _ = self.stt.transcribe(seg)
            log.info("confirm answer: %s", text)
            ans = parse_confirmation(text)
            if ans is not None:
                self.status("working")
                return ans
            if attempt == 0:
                self.say(AGAIN[self.ctx.lang])
                self.speaker.wait()
        return False

    def announce(self, text: str) -> None:
        self.caption(text)
        self.say(text)

    def control(self, action: str) -> None:
        if action == "sleep":
            self.sleeping = True
            self.follow_until = 0
            self.status("sleeping")
        elif action == "exit":
            threading.Thread(target=self._exit_later, daemon=True).start()

    def _exit_later(self) -> None:
        time.sleep(0.5)
        self.speaker.wait(15)
        self.stop()

    def stop(self) -> None:
        self.running = False
        if self.hud:
            self.hud.quit()

    # ---------------------------------------------------------------- іске қосу
    def on_hotkey(self) -> None:
        """Перне немесе HUD-ты шерту: сөйлеп тұрса — тоқтатады, әйтпесе ояту сөзінсіз тыңдайды."""
        if not self.speaker.idle.is_set():
            self.speaker.stop()
            return
        self.sleeping = False
        self.trigger.set()

    def toggle_sleep(self) -> None:
        self.sleeping = not self.sleeping
        self.follow_until = 0
        self.status("sleeping" if self.sleeping else "idle")

    def progress(self, msg: str) -> None:
        if self.hud:
            self.hud.show(msg, 900)

    def load_ears(self) -> None:
        from .audio import Mic
        from .stt import STT
        self.status("thinking")
        self.progress("Дайындалып жатырмын…")
        log.info("1/3 loading speech recognition…")
        self.stt = STT(self.cfg, progress=self.progress)
        log.info("2/3 opening microphone…")
        self.mic = self.open_mic(Mic)
        log.info("3/3 ready: say «Джарвис» (mic: %s, model: %s on %s)", self.mic.name, self.stt.name, self.stt.device)
        if self.hud:
            self.hud.show("Дайынмын. «Джарвис» деп шақырыңыз.", 8)
        self.status("idle")
        self.say(greeting(self.lang), self.lang)

    def open_mic(self, Mic):
        """Таңдалған микрофонды ашу; дыбыс келмесе — Windows-тың әдепкі микрофонына ауысу."""
        for device in dict.fromkeys([self.cfg["mic_device"], None]):
            try:
                mic = Mic(device, self.cfg["vad_aggressiveness"])
                mic.start()
            except Exception as e:
                log.warning("microphone %s failed to open: %s", device, e)
                continue
            if mic.alive():
                return mic
            log.warning("microphone %s gives no audio", device)
            mic.stop()
        raise RuntimeError("Микрофон дыбыс бермей тұр: test_mic.bat іске қосыңыз")

    def listen_loop(self) -> None:
        try:
            self.load_ears()
        except Exception as e:
            log.exception("audio init failed")
            self.status("error")
            log.error("startup failed: %s", e)
            if self.hud:
                self.hud.show(f"Қате: {e}", 3600)
            return
        while self.running:
            if self.trigger.is_set():
                self.trigger.clear()
                self.mic.flush()
                self.follow_until = time.monotonic() + self.cfg["follow_up_seconds"]
                self.status("listening")
            seg = self.mic.next_segment(timeout=0.5)
            if seg is None:
                if self.follow_until and not self._awake() and self.speaker.idle.is_set():
                    self.follow_until = 0
                    self.status("sleeping" if self.sleeping else "idle")
                continue
            log.info("speech %.1fs", len(seg) / 16000)
            awake = self._awake()
            if self.sleeping and not awake:
                continue
            text, lang = self.stt.transcribe(seg)
            if not text:
                continue
            has_wake, cmd = split_wake(text, self.cfg["wake_words"])
            log.info("heard (%s, awake=%s): %s", lang, awake, text)
            if not has_wake and not awake:
                if self.cfg.get("show_heard", True):
                    self.hud and self.hud.show("Естідім: " + text, 3)
                continue
            if lang not in self.cfg["languages"]:
                lang = self.cfg["default_language"]
            if has_wake and not cmd:
                self.lang = lang
                self.say(random.choice(ACK[lang]), lang)
                self.speaker.wait()
                self.follow_until = time.monotonic() + self.cfg["follow_up_seconds"]
                self.status("listening")
                continue
            self.handle(cmd if has_wake else text, lang)

    def handle(self, cmd: str, lang: str) -> None:
        self.lang = lang
        self.caption(cmd)
        self.follow_until = 0
        try:
            self.brain.ask(cmd, lang, self.ctx, on_sentence=lambda s: self.say(s, lang), on_status=self.status)
        except Exception:
            log.exception("command failed")
            self.say({"kk": "Кешіріңіз, сэр, қате шықты.", "ru": "Простите, сэр, произошла ошибка.", "en": "Apologies, sir, an error occurred."}[lang], lang)
        self.speaker.wait()
        if self.running:
            self.follow_until = time.monotonic() + self.cfg["follow_up_seconds"]
            self.status("listening")


def setup_logging() -> None:
    config.DATA.mkdir(exist_ok=True)
    h = RotatingFileHandler(config.DATA / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[h, logging.StreamHandler(sys.stdout)],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "anthropic", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def single_instance() -> socket.socket | None:
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 47653))
        return s
    except OSError:
        return None


def main() -> None:
    setup_logging()
    lock = single_instance()
    if lock is None:
        print("Джарвис бұрыннан қосулы.")
        if sys.platform == "win32":  # start.bat терезесіз: хабарды көрсетпесе, «ештеңе болмады» деп ойлайсыз
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, "Джарвис бұрыннан қосулы (оң жақ төменгі бұрыштағы шеңбер).\n"
                                                "Қайта қосу үшін шеңберді оң жақ батырмамен басып, «Джарвисті жабу» таңдаңыз.",
                                             "JARVIS", 0x40)
        return
    cfg = config.load()
    j = Jarvis(cfg)
    try:
        import keyboard
        keyboard.add_hotkey(cfg["hotkey"], j.on_hotkey)
    except Exception as e:
        log.warning("hotkey unavailable: %s", e)
    threading.Thread(target=j.listen_loop, daemon=True).start()
    if cfg["hud"]:
        try:
            from .hud import HUD
            j.hud = HUD(cfg, on_click=j.on_hotkey, on_toggle_sleep=j.toggle_sleep, on_exit=j.stop,
                        level=lambda: j.mic.level if j.mic else 0.0)
            j.hud.run()
            return
        except Exception:
            log.exception("HUD failed; running without it")
            j.hud = None
    try:
        while j.running:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
