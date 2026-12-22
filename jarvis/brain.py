"""Ми: Claude API-мен сөйлесу және құралдарды шақыру циклі.

Жауап ағынмен келеді: әр толық сөйлем бірден дыбысталады, сондықтан Джарвис ұзақ үнсіз тұрмайды.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Callable

import anthropic

from .text import clean_for_speech, pop_sentences
from .tools import Context, Registry
from .tools.system import load_memory

log = logging.getLogger("jarvis.brain")

SYSTEM = """You are J.A.R.V.I.S., a calm, witty, highly capable personal assistant running on the user's Windows computer. \
You hear the user through a microphone (speech is transcribed by Whisper, so expect small recognition errors and guess the intended meaning) \
and everything you write is read aloud by a text-to-speech voice. \
Kazakh recognition is the weakest: Kazakh words may come out with Russian letters (к instead of қ, а instead of ә, у instead of ұ/ү), \
split or merged, or as similar-sounding Russian words. Always reconstruct the most likely Kazakh command from context before acting.

Voice rules:
- Reply in Kazakh (қазақша) or Russian: the language the user spoke (English only if the user clearly speaks English). Never mix languages in one reply; write Kazakh with correct Kazakh letters (ә, ғ, қ, ң, ө, ұ, ү, һ, і). Address the user as «Сэр» / «сэр» (in English: "sir").
- Be brief: usually one or two short sentences. No markdown, lists, emoji, URLs or code in replies; say numbers and times naturally.
- Sound like a loyal British-style butler: polite, confident, a light dry humour now and then, never servile.
- After an action, confirm it in a few words (e.g. «Дайын, сэр.»). Do not narrate your tool calls.

Acting:
- You control the computer through tools. Prefer doing over explaining. Combine tools when needed (e.g. find a file, then open it).
- For questions about current events, weather, prices or anything after your knowledge, use web search; answer with the essentials only.
- Tools marked as needing confirmation ask the user aloud; write a short, clear confirm_question in the user's language. \
If the user declines, accept it and do not retry.
- If a request is ambiguous and acting wrongly could cause harm, ask one short question instead.
- When the user tells you something worth keeping (their name, preferences, important places), save it with the remember tool.
- If you cannot do something, say so briefly and suggest what you can do."""

ERRORS = {
    "auth": {"kk": "Сэр, API кілті жарамсыз. test_api.bat арқылы тексеріңіз.", "ru": "Сэр, ключ API недействителен.", "en": "Sir, the API key is invalid."},
    "forbidden": {"kk": "Сэр, бұл кілтке модельге рұқсат жоқ. test_api.bat арқылы тексеріңіз.", "ru": "Сэр, у ключа нет доступа к модели.", "en": "Sir, this key has no access to the model."},
    "nokey": {"kk": "Сэр, API кілті табылмады. setup_key.bat арқылы енгізіңіз.", "ru": "Сэр, ключ API не найден. Запустите setup_key.bat.", "en": "Sir, no API key found. Please run setup_key.bat."},
    "credit": {"kk": "Сэр, Anthropic балансы таусылған сияқты.", "ru": "Сэр, похоже, баланс Anthropic закончился.", "en": "Sir, the Anthropic balance seems to be empty."},
    "rate": {"kk": "Сэр, сұраулар тым жиі. Бір минуттан кейін қайталаңыз.", "ru": "Сэр, слишком много запросов. Повторите через минуту.", "en": "Sir, too many requests. Please try again in a minute."},
    "net": {"kk": "Сэр, интернетке қосылу мүмкін болмады.", "ru": "Сэр, нет соединения с интернетом.", "en": "Sir, I cannot reach the internet."},
    "refusal": {"kk": "Кешіріңіз, сэр, бұл өтінішті орындай алмаймын.", "ru": "Простите, сэр, этого я сделать не могу.", "en": "I'm afraid I can't help with that, sir."},
    "other": {"kk": "Кешіріңіз, сэр, бірдеңе дұрыс болмады.", "ru": "Простите, сэр, что-то пошло не так.", "en": "Apologies, sir, something went wrong."},
}


class Cancelled(Exception):
    """Пайдаланушы Джарвистің сөзін бөлді: ағынды тоқтатамыз."""


class Brain:
    def __init__(self, cfg: dict, registry: Registry, client: anthropic.Anthropic | None = None):
        self.cfg = cfg
        self.registry = registry
        self.client = client or make_client()
        self.messages: list = []
        self.last = 0.0
        self.tools = registry.specs()
        if cfg.get("web_search", True):
            ws = {"type": "web_search_20260318", "name": "web_search", "max_uses": 3}
            if cfg.get("city"):
                ws["user_location"] = {"type": "approximate", "city": cfg["city"], "country": "KZ", "timezone": "Asia/Almaty"}
            self.tools.append(ws)

    def reset(self) -> None:
        self.messages = []

    def _user_turn(self, text: str, lang: str) -> dict:
        # Уақыт пен жад жүйелік нұсқаудан тыс, хабарламада: жүйелік бөлік өзгермейді, кэш сақталады
        ctx = f"[now: {datetime.now():%A %Y-%m-%d %H:%M}; spoken language: {lang}]"
        if not self.messages:
            mem = load_memory()
            if mem:
                ctx += "\n[remembered about the user: " + "; ".join(m["fact"] for m in mem[-40:]) + "]"
        return {"role": "user", "content": f"{ctx}\n{text}"}

    def ask(self, text: str, lang: str, ctx: Context, on_sentence: Callable[[str], None],
            on_status: Callable[[str], None] = lambda s: None, cancel=None) -> str:
        """Бір команданы орындау. Сөйлемдер on_sentence арқылы ағынмен беріледі; толық жауап мәтіні қайтарылады."""
        idle = time.monotonic() - self.last > self.cfg["conversation_reset_minutes"] * 60
        # Тарих тек басынан бастап жаңартылады (ортасынан қиылмайды): бұл ойлау блоктарының шартына сай
        if idle or len(self.messages) > 80:
            self.reset()
        self.last = time.monotonic()
        ctx.lang = lang
        self.messages.append(self._user_turn(text, lang))
        spoken: list[str] = []

        def say(s: str) -> None:
            if cancel is not None and cancel.is_set():
                return
            s = clean_for_speech(s)
            if s:
                spoken.append(s)
                on_sentence(s)

        json_retries = 0
        for _round in range(12):  # бір командада ең көбі 12 қадам
            on_status("thinking")
            buf = ""
            try:
                def on_text(t: str) -> None:
                    nonlocal buf
                    if cancel is not None and cancel.is_set():
                        raise Cancelled
                    buf += t
                    sents, buf = pop_sentences(buf)
                    for s_ in sents:
                        say(s_)
                resp = self.request(on_text)
                json_retries = 0
            except Cancelled:
                # Жауап толық келмеді: тарихқа жазылмайды (келесі сұрау соңғы толық күйден жалғасады)
                log.info("cancelled by user")
                return " ".join(spoken)
            except ValueError as e:
                # Құрал енгізуі мүлде талданбады: осы қадамды қайта сұраймыз (шектеулі)
                log.error("stream parse error: %r", e)
                json_retries += 1
                if json_retries > 2:
                    return self._fail("other", lang, say)
                continue
            except anthropic.AuthenticationError as e:
                log.error("401: %s", e)
                return self._fail("auth", lang, say)
            except anthropic.PermissionDeniedError as e:
                log.error("403: %s", e)
                return self._fail("forbidden", lang, say)
            except anthropic.RateLimitError:
                return self._fail("rate", lang, say)
            except anthropic.BadRequestError as e:
                log.error("bad request: %s", e)
                if self.drop_web_search(str(e)):
                    continue  # Console-да веб-іздеу өшірулі: онсыз қайталаймыз
                return self._fail("credit" if "credit" in str(e).lower() else "other", lang, say)
            except anthropic.APIStatusError as e:
                log.error("api error: %s", e)
                return self._fail("other", lang, say)
            except anthropic.APIConnectionError:
                return self._fail("net", lang, say)
            except anthropic.AnthropicError as e:  # кілт мүлде жоқ болса, SDK сұрауды жібермей тұрып қате береді
                log.error("client error: %s", e)
                return self._fail("nokey" if "auth" in str(e).lower() or "api_key" in str(e).lower() else "other", lang, say)

            if cancel is not None and cancel.is_set() and resp.stop_reason != "tool_use":
                log.info("cancelled by user after stream")
                return " ".join(spoken)
            if buf.strip():
                say(buf)
            self.messages.append({"role": "assistant", "content": resp.content})

            if resp.stop_reason == "pause_turn":  # веб-іздеу жалғасуда
                continue
            if resp.stop_reason == "refusal":
                self.reset()
                return self._fail("refusal", lang, say)
            if resp.stop_reason == "schema_enforcement_failed":
                self.messages.pop()
                continue
            uses = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not uses:
                break  # end_turn, max_tokens: жауап дайын, құрал іске қосылмайды

            if cancel is not None and cancel.is_set():
                # Құралдарды іске қоспаймыз; тарих дұрыс болуы үшін «тоқтатылды» нәтижелерін береміз
                self.messages.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": b.id, "content": "Cancelled: the user interrupted.", "is_error": True}
                    for b in uses]})
                return " ".join(spoken)
            on_status("working")
            results = []
            for b in uses:
                out, is_err = self.registry.run(b.name, b.input, ctx)
                log.info("tool %s → %s", b.name, str(out)[:200] if not isinstance(out, list) else "[image]")
                r = {"type": "tool_result", "tool_use_id": b.id, "content": out if isinstance(out, list) else str(out)}
                if is_err:
                    r["is_error"] = True
                results.append(r)
            self.messages.append({"role": "user", "content": results})
        else:
            log.warning("too many steps")
        return " ".join(spoken)

    def request(self, on_text: Callable[[str], None]):
        """Claude-қа бір сұрау (ағынмен). Мәтін бөліктері on_text-ке беріледі; толық жауап қайтарылады."""
        with self.client.beta.messages.stream(
            model=self.cfg["model"],
            max_tokens=16000,
            system=SYSTEM,
            tools=self.tools,
            messages=self.messages,
            output_config={"effort": self.cfg["effort"]},
            cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            for event in stream:
                if event.type == "text":
                    on_text(event.text)
            return stream.get_final_message()

    def drop_web_search(self, err: str) -> bool:
        """Қате веб-іздеуге қатысты болса, оны тізімнен алып тастау (бір рет)."""
        e = err.lower()
        if ("web_search" in e or "web search" in e) and any(t.get("name") == "web_search" for t in self.tools):
            self.tools = [t for t in self.tools if t.get("name") != "web_search"]
            log.warning("web search disabled for this session: %s", err[:200])
            return True
        return False

    def _fail(self, kind: str, lang: str, say: Callable[[str], None]) -> str:
        # Сәтсіз сұрау тарихта қалмауы керек: келесі сұрау таза басталады
        self.reset()
        msg = ERRORS[kind].get(lang, ERRORS[kind]["en"])
        say(msg)
        return msg


def make_client() -> anthropic.Anthropic:
    """Кілт Windows Credential Manager-де (setup_key арқылы сақталған) немесе ANTHROPIC_API_KEY / `ant auth login`."""
    from .keys import get_key
    key = get_key()
    return anthropic.Anthropic(api_key=key, timeout=60.0) if key else anthropic.Anthropic(timeout=60.0)


def dump(messages: list) -> str:  # жөндеу үшін
    return json.dumps(messages, default=lambda o: getattr(o, "model_dump", lambda: str(o))(), ensure_ascii=False, indent=1)
