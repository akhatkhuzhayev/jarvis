"""Джарвистің жүрегі: тыңдау → тану → ояту сөзі → ми → дауыс. Барлық бөлікті біріктіреді."""
from __future__ import annotations

import difflib
import logging
import queue
import random
import socket
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

from . import config
from .brain import Brain
from .text import detect_lang, normalize, parse_confirmation, split_wake
from .tools import Context, Tool
from .tools.system import build, warm_up

log = logging.getLogger("jarvis")

ACK = {"kk": ["Иә, сэр?", "Тыңдап тұрмын, сэр.", "Қызметіңіздемін, сэр."], "ru": ["Да, сэр?", "Слушаю, сэр.", "К вашим услугам, сэр."],
       "en": ["Yes, sir?", "At your service, sir.", "Listening, sir."]}
STOP_WORDS = {"тоқта", "тоқтат", "тоқташы", "жетеді", "болды", "үндеме", "стоп", "хватит", "замолчи", "остановись",
              "stop", "enough", "quiet"}
UPDATE_Q = {"kk": "Сэр, Джарвистің жаңа нұсқасы шықты: {v}. Қазір орнатайын ба?",
            "ru": "Сэр, вышла новая версия Джарвиса: {v}. Установить сейчас?",
            "en": "Sir, a new version of Jarvis is available: {v}. Shall I install it now?"}
UPDATING = {"kk": "Жаңартып жатырмын, сэр. Бір минуттан соң қайта қосыламын.",
            "ru": "Обновляюсь, сэр. Вернусь через минуту.", "en": "Updating now, sir. Back in a minute."}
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
        self.registry.add(Tool(
            "update_jarvis", "Check for a new version of Jarvis itself and install it (Jarvis restarts afterwards).",
            {}, [], self.update_tool, dangerous=True))
        warm_up()
        self.segments: queue.Queue = queue.Queue()  # микрофон бөліктері (Джарвис үнсіз кезде)
        self.cancel = threading.Event()            # пайдаланушы сөзді бөлді
        self.pending: tuple[str, str] | None = None  # бөлу кезінде айтылған жаңа команда
        self.recent_speech: list[str] = []          # өз сөзін «естіп» қалмау үшін
        self.update_info: dict | None = None
        self.spoke_until = 0.0                      # Джарвис соңғы рет қашан сөйлеп болды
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
            if self.cfg.get("barge_in", True):
                if not on:
                    self.spoke_until = time.monotonic()
                    self.mic.flush_tail()  # динамиктегі соңғы жаңғырық командаға айналмасын
            else:
                self.mic.mute(on)
        self.status("speaking" if on else ("sleeping" if self.sleeping else "listening" if self._awake() else "idle"))

    def _awake(self) -> bool:
        return time.monotonic() < self.follow_until

    def say(self, text: str, lang: str | None = None) -> None:
        if self.cancel.is_set():
            return  # сөзі бөлінді: қалған сөйлемдер айтылмайды
        self.recent_speech = (self.recent_speech + [normalize(text)])[-6:]
        voice = detect_lang(text, lang or self.lang)
        if voice not in self.cfg["languages"]:  # мысалы, сөйлемде тек ағылшынша атау болса
            voice = lang if lang in self.cfg["languages"] else self.cfg["default_language"]
        self.speaker.say(text, voice)

    def is_echo(self, heard: str) -> bool:
        """Микрофон Джарвистің өз дауысын (динамиктен) естіді ме."""
        h = normalize(heard)
        if not h:
            return False
        for said in self.recent_speech:
            if h in said or difflib.SequenceMatcher(None, h, said).ratio() > 0.6:
                return True
        return False

    def next_segment(self, timeout: float | None = None):
        try:
            return self.segments.get(timeout=timeout)
        except queue.Empty:
            return None

    # ---------------------------------------------------------------- құлақ: сөйлеп тұрғанда да тыңдайды
    def ears_loop(self) -> None:
        """Микрофонның жалғыз оқырманы. Джарвис сөйлеп тұрса (немесе бөлік оның сөзі кезінде басталса —
        демек динамиктен шыққан өз дауысы) — тек «тоқта»/«Джарвис» сөздерін тексереді; әйтпесе командаға береді.
        Әйтпесе Джарвис өз дауысын команда деп қабылдап, өзімен-өзі сөйлесіп кетеді."""
        while self.running:
            seg = self.mic.next_segment(timeout=0.5)
            if seg is None:
                continue
            started = time.monotonic() - len(seg) / 16000
            if self.speaker.idle.is_set() and started + 0.3 >= self.spoke_until:
                self.segments.put(seg)
            elif self.cfg.get("barge_in", True):
                self.check_interrupt(seg)

    def check_interrupt(self, seg) -> None:
        text, lang = self.stt.transcribe(seg)
        if not text or self.is_echo(text):
            return
        has_wake, cmd = split_wake(text, self.cfg["wake_words"])
        first = normalize(cmd if has_wake else text).split()[:3]
        stop = any(w in STOP_WORDS for w in first)
        if not (has_wake or stop):
            return  # бөгде сөз немесе жаңғырық: сөйлей береміз
        log.info("interrupted by: %s", text)
        self.interrupt()
        if has_wake and cmd and not stop:
            self.pending = (cmd, lang if lang in self.cfg["languages"] else self.cfg["default_language"])
        else:
            self.follow_until = time.monotonic() + self.cfg["follow_up_seconds"]
            self.status("listening")

    def interrupt(self) -> None:
        self.cancel.set()
        self.speaker.stop()

    # ---------------------------------------------------------------- құралдарға арналған мүмкіндіктер
    def confirm(self, question: str) -> bool:
        """Сұрақты дауыстап қойып, «иә/жоқ» жауабын күту. Түсініксіз немесе үнсіз болса — жоқ."""
        self.caption(question)
        self.say(question)
        self.speaker.wait()
        while not self.segments.empty():  # сұрақтан бұрын айтылған сөздер жауап емес
            self.segments.get_nowait()
        for attempt in range(2):
            self.status("listening")
            seg = self.next_segment(timeout=7)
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
            self.interrupt()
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
        threading.Thread(target=self.ears_loop, daemon=True).start()
        if self.cfg.get("auto_update", True):
            threading.Thread(target=self.check_update, daemon=True).start()
        while self.running:
            if self.pending:
                cmd, lang = self.pending
                self.pending = None
                self.handle(cmd, lang)
                continue
            if self.update_info and self.speaker.idle.is_set() and not self._awake():
                self.offer_update()
                continue
            if self.trigger.is_set():
                self.trigger.clear()
                self.mic.flush()
                self.follow_until = time.monotonic() + self.cfg["follow_up_seconds"]
                self.status("listening")
            seg = self.next_segment(timeout=0.5)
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
            if not text or self.is_echo(text):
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
        self.cancel.clear()
        try:
            self.brain.ask(cmd, lang, self.ctx, on_sentence=lambda s: self.say(s, lang), on_status=self.status,
                           cancel=self.cancel)
        except Exception:
            log.exception("command failed")
            self.say({"kk": "Кешіріңіз, сэр, қате шықты.", "ru": "Простите, сэр, произошла ошибка.", "en": "Apologies, sir, an error occurred."}[lang], lang)
        self.speaker.wait()
        self.cancel.clear()
        if self.running:
            self.follow_until = time.monotonic() + self.cfg["follow_up_seconds"]
            self.status("listening")

    # ---------------------------------------------------------------- автожаңарту
    def check_update(self) -> None:
        from . import updater
        time.sleep(20)  # іске қосылу кезінде кедергі жасамау үшін
        while self.running:
            try:
                info = updater.latest(self.cfg.get("update_repo"))
                if updater.is_newer(info["version"]):
                    log.info("update available: %s", info["version"])
                    self.update_info = info
                    return
            except Exception as e:
                log.info("update check skipped: %s", e)
            time.sleep(6 * 3600)

    def offer_update(self) -> None:
        info, self.update_info = self.update_info, None
        if self.confirm(UPDATE_Q[self.lang].format(v=info["version"])):
            self.run_update(info)

    def update_tool(self) -> str:
        from . import updater
        try:
            info = updater.latest(self.cfg.get("update_repo"))
        except updater.UpdateError as e:
            return f"Update check failed: {e}"
        if not updater.is_newer(info["version"]):
            return f"Jarvis is already up to date (version {updater.__version__})."
        threading.Thread(target=self.run_update, args=(info,), daemon=True).start()
        return f"Installing version {info['version']}; Jarvis will restart in about a minute."

    def run_update(self, info: dict) -> None:
        from . import updater
        self.say(UPDATING[self.lang], self.lang)
        self.status("working")
        try:
            v = updater.install(info, progress=self.progress)
        except Exception as e:
            log.exception("update failed")
            self.say({"kk": "Кешіріңіз, сэр, жаңарту сәтсіз болды.", "ru": "Простите, сэр, обновление не удалось.",
                      "en": "Apologies, sir, the update failed."}[self.lang], self.lang)
            self.progress(f"Жаңарту қатесі: {e}")
            return
        log.info("restarting into %s", v)
        self.speaker.wait(15)
        updater.restart()
        self.stop()


def setup_logging() -> None:
    config.DATA.mkdir(exist_ok=True)
    h = RotatingFileHandler(config.DATA / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[h, logging.StreamHandler(sys.stdout)],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "anthropic", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def single_instance(wait: float = 0) -> socket.socket | None:
    """Бір уақытта бір Джарвис. Жаңартудан кейін ескісі жабылғанша wait секунд күтеміз."""
    deadline = time.monotonic() + wait
    while True:
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", 47653))
            return s
        except OSError:
            s.close()
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.5)


def main() -> None:
    setup_logging()
    lock = single_instance(wait=30 if "--restarted" in sys.argv else 0)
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
