"""Миды жалған Claude клиентімен тексеру (желі мен кілт қажет емес)."""
from types import SimpleNamespace as NS

import anthropic
import httpx2

from jarvis.brain import Brain
from jarvis.config import DEFAULTS
from jarvis.tools import CONFIRM_FIELD, Context, Registry, Tool


class FakeStream:
    def __init__(self, resp, texts):
        self.resp, self.texts = resp, texts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for t in self.texts:
            yield NS(type="text", text=t)

    def get_final_message(self):
        return self.resp


class FakeClient:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.beta = NS(messages=NS(stream=self.stream))

    def stream(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})  # сол сәттегі көшірме
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return FakeStream(*item)


def text_resp(t):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=t)]), [t[:5], t[5:]]


def tool_resp(name, inp, id_="t1"):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", name=name, input=inp, id=id_)]), []


def make(script, tools=()):
    r = Registry()
    r.add(*tools)
    cfg = dict(DEFAULTS)
    c = FakeClient(script)
    return Brain(cfg, r, client=c), c


def test_streams_sentences_and_sends_expected_request():
    b, c = make([text_resp("Дайын, сэр. Браузер ашылды.")])
    said = []
    out = b.ask("браузерді аш", "kk", Context(), said.append)
    assert said == ["Дайын, сэр.", "Браузер ашылды."] and out == "Дайын, сэр. Браузер ашылды."
    req = c.requests[0]
    assert req["model"] == "claude-opus-5-6" and req["output_config"] == {"effort": "medium"}
    assert req["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in req["betas"]
    assert "thinking" not in req and "temperature" not in req
    assert any(t.get("type") == "web_search_20260318" for t in req["tools"])
    assert "spoken language: kk" in req["messages"][0]["content"]


def test_tool_loop_with_confirmation_and_results():
    ran = []
    t = Tool("power", "x", {"action": {"type": "string"}}, ["action"], lambda action: ran.append(action) or "ok", dangerous=True)
    b, c = make([tool_resp("power", {"action": "shutdown", CONFIRM_FIELD: "Сэр, өшірейін бе?"}), text_resp("Жарайды, сэр.")], [t])
    out = b.ask("компьютерді өшір", "kk", Context(confirm=lambda q: False), lambda s: None)
    assert ran == [] and out == "Жарайды, сэр."
    second = c.requests[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    res = second[2]["content"][0]
    assert res["type"] == "tool_result" and res["tool_use_id"] == "t1" and "NOT confirm" in res["content"]


def test_api_errors_are_spoken_and_history_reset():
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    auth = anthropic.AuthenticationError("bad key", response=httpx2.Response(401, request=req), body=None)
    b, c = make([auth, anthropic.APIConnectionError(request=req), text_resp("Иә, сэр.")])
    said = []
    b.ask("сәлем", "kk", Context(), said.append)
    assert "API кілті" in said[-1] and b.messages == []
    b.ask("привет", "ru", Context(), said.append)
    assert "интернет" in said[-1].lower()
    assert b.ask("сәлем", "kk", Context(), said.append) == "Иә, сэр."


def test_conversation_continues_then_resets_after_idle():
    b, c = make([text_resp("Бір."), text_resp("Екі."), text_resp("Үш.")])
    b.ask("а", "kk", Context(), lambda s: None)
    b.ask("б", "kk", Context(), lambda s: None)
    assert len(c.requests[1]["messages"]) == 3
    b.last -= 3600
    b.ask("в", "kk", Context(), lambda s: None)
    assert len(c.requests[2]["messages"]) == 1


def test_refusal_and_pause_turn():
    pause = (NS(stop_reason="pause_turn", content=[NS(type="server_tool_use")]), [])
    b, c = make([pause, text_resp("Ауа райы жақсы, сэр.")])
    assert b.ask("ауа райы", "kk", Context(), lambda s: None) == "Ауа райы жақсы, сэр."
    assert len(c.requests) == 2
    b2, _ = make([(NS(stop_reason="refusal", content=[]), [])])
    said = []
    b2.ask("x", "en", Context(), said.append)
    assert said == ["I'm afraid I can't help with that, sir."]


def test_web_search_disabled_in_console_is_dropped_and_retried():
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    err = anthropic.BadRequestError("web search is not enabled for this organization",
                                    response=httpx2.Response(400, request=req), body=None)
    b, c = make([err, text_resp("Иә, сэр.")])
    assert b.ask("сәлем", "kk", Context(), lambda s: None) == "Иә, сэр."
    assert any(t.get("name") == "web_search" for t in c.requests[0]["tools"])
    assert not any(t.get("name") == "web_search" for t in c.requests[1]["tools"])


def test_cancel_stops_stream_and_keeps_history_valid():
    import threading
    cancel = threading.Event()
    b, c = make([text_resp("Бірінші сөйлем. Екінші сөйлем. Үшінші.")])
    said = []

    def on_sentence(s):
        said.append(s)
        cancel.set()  # бірінші сөйлемнен кейін пайдаланушы бөлді

    b.ask("ұзақ әңгіме айт", "kk", Context(), on_sentence, cancel=cancel)
    assert said == ["Бірінші сөйлем."]
    assert [m["role"] for m in b.messages] == ["user"]  # толық емес жауап тарихқа жазылмады


def test_cancel_before_tools_returns_cancelled_results():
    import threading
    cancel = threading.Event()
    ran = []
    t = Tool("hello", "x", {}, [], lambda: ran.append(1))
    b, c = make([tool_resp("hello", {})], [t])

    class Ctx(Context):
        pass
    orig = b.request

    def request(on_text):
        r = orig(on_text)
        cancel.set()
        return r
    b.request = request
    b.ask("сәлем", "kk", Context(), lambda s: None, cancel=cancel)
    assert ran == []
    assert b.messages[-1]["content"][0]["type"] == "tool_result" and b.messages[-1]["content"][0]["is_error"]
