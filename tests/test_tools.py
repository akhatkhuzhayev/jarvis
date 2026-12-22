import json

from jarvis.tools import CONFIRM_FIELD, Context, Registry, Tool, validate
from jarvis.tools import system


def reg(calls):
    r = Registry()
    r.add(Tool("shutdown", "x", {"delay": {"type": "integer"}}, ["delay"], lambda delay: calls.append(delay) or "ok", dangerous=True),
          Tool("hello", "x", {"name": {"type": "string"}}, ["name"], lambda name: f"hi {name}"),
          Tool("boom", "x", {}, [], lambda: 1 / 0))
    return r


def test_specs_are_valid_and_dangerous_tools_require_question():
    for s in system.build().specs():
        sch = s["input_schema"]
        assert sch["type"] == "object" and sch["additionalProperties"] is False
        assert set(sch["required"]) <= set(sch["properties"]), s["name"]
        json.dumps(s)
    specs = {s["name"]: s for s in system.build().specs()}
    for name in ("power", "close_app", "delete_file", "run_powershell", "write_file"):
        assert CONFIRM_FIELD in specs[name]["input_schema"]["required"], name
    assert CONFIRM_FIELD not in specs["open_app"]["input_schema"]["properties"]


def test_dangerous_action_runs_only_after_yes():
    calls, asked = [], []
    r = reg(calls)
    no = Context(confirm=lambda q: asked.append(q) or False)
    out, err = r.run("shutdown", {"delay": 5, CONFIRM_FIELD: "Сэр, өшірейін бе?"}, no)
    assert calls == [] and "NOT confirm" in out and not err and asked == ["Сэр, өшірейін бе?"]
    out, err = r.run("shutdown", {"delay": 5, CONFIRM_FIELD: "?"}, Context(confirm=lambda q: True))
    assert calls == [5] and out == "ok"
    # растау сұрағы жоқ болса — орындалмайды
    out, err = r.run("shutdown", {"delay": 5}, Context(confirm=lambda q: True))
    assert err and calls == [5]


def test_invalid_input_and_errors_do_not_crash():
    r = reg([])
    ctx = Context()
    assert r.run("hello", {"name": 5}, ctx)[1] is True
    assert r.run("hello", {"name": "a", "x": 1}, ctx)[1] is True
    assert r.run("hello", "not a dict", ctx)[1] is True
    assert r.run("nope", {}, ctx)[1] is True
    out, err = r.run("boom", {}, ctx)
    assert err and "ZeroDivisionError" in out
    assert r.run("hello", {"name": "Сэр"}, ctx) == ("hi Сэр", False)


def test_enum_and_bool_checks():
    t = system.build().tools["power"]
    assert validate(t, {"action": "explode", CONFIRM_FIELD: "?"})
    assert validate(t, {"action": "lock", CONFIRM_FIELD: "?"}) is None
    assert not t.is_dangerous({"action": "lock"}) and t.is_dangerous({"action": "shutdown"})
    assert validate(system.build().tools["set_volume"], {"percent": True})


def test_find_app_fuzzy():
    idx = {"google chrome": "C:/chrome.lnk", "telegram": "C:/tg.lnk", "microsoft word": "C:/w.lnk", "spotify": "shell:AppsFolder\\Spotify"}
    assert system.find_app("chrome", idx)[0] == "C:/chrome.lnk"
    assert system.find_app("Telegram", idx)[0] == "C:/tg.lnk"
    assert system.find_app("telegran", idx)[0] == "C:/tg.lnk"
    assert system.find_app("word", idx)[0] == "C:/w.lnk"
    assert system.find_app("photoshop", idx)[0] is None


def test_files_and_memory_are_confined(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "HOME", tmp_path)
    monkeypatch.setattr(system, "MEMORY", tmp_path / "mem.json")
    (tmp_path / "Documents").mkdir()
    assert "Saved" in system.write_file("Documents/есеп.txt", "сәлем")
    assert system.read_file("Documents/есеп.txt") == "сәлем"
    assert "есеп.txt" in system.find_files("есеп", folder="Documents")
    import pytest
    from jarvis.tools import ToolError
    with pytest.raises(ToolError):
        system.write_file(str(tmp_path.parent / "outside.txt"), "x")
    with pytest.raises(ToolError):
        system.delete_file(str(tmp_path))
    assert system._overwrites({"path": "Documents/есеп.txt"}) and not system._overwrites({"path": "Documents/new.txt"})
    system.remember("Сэрдің аты — Ерлан")
    assert system.load_memory()[0]["fact"] == "Сэрдің аты — Ерлан"
    assert system.forget("Ерлан") == "Forgot 1 item(s)."


def test_timer_announces():
    import time
    said = []
    out = system.set_timer(Context(announce=said.append), 0.002, "Шай дайын, сэр")
    time.sleep(0.4)
    assert said == ["Шай дайын, сэр"] and "Timer set" in out
