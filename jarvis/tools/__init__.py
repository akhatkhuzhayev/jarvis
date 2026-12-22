"""Құралдар тізілімі: Claude шақыратын әрекеттер, олардың схемасы және қауіпті әрекеттерді растау.

Қауіпті құрал (өшіру, файл жою, PowerShell, бағдарламаны жабу...) міндетті `confirm_question`
өрісін алады: Claude пайдаланушының тілінде сұрақ жазады, Джарвис оны дауыстап сұрайды да,
«иә» естімесе, әрекетті орындамайды.
"""
from __future__ import annotations

import logging
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger("jarvis.tools")

CONFIRM_FIELD = "confirm_question"
_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


class ToolError(Exception):
    """Пайдаланушыға/Claude-ға түсінікті қате (стек ізісіз)."""


@dataclass
class Context:
    """Құралдарға берілетін мүмкіндіктер: растау сұрау, хабарландыру айту, ағымдағы тіл."""
    confirm: Callable[[str], bool] = lambda q: False
    announce: Callable[[str], None] = lambda text: None
    control: Callable[[str], None] = lambda action: None
    lang: str = "kk"


@dataclass
class Tool:
    name: str
    description: str
    properties: dict
    required: list[str]
    func: Callable[..., Any]
    dangerous: bool | Callable[[dict], bool] = False
    needs_ctx: bool = False

    def is_dangerous(self, args: dict) -> bool:
        return self.dangerous(args) if callable(self.dangerous) else bool(self.dangerous)

    def spec(self) -> dict:
        props = dict(self.properties)
        req = list(self.required)
        if self.dangerous:
            props[CONFIRM_FIELD] = {"type": "string", "description":
                "Short spoken yes/no question in the user's language, addressing them as Sir, "
                "e.g. «Сэр, компьютерді өшірейін бе?». It is read aloud and the action runs only after a clear yes."}
            req.append(CONFIRM_FIELD)
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {"type": "object", "properties": props, "required": req, "additionalProperties": False},
            # Ұзын енгізу (мысалы, файл мазмұны) бірден ағынмен келеді; тексеруді өзіміз жасаймыз
            "eager_input_streaming": True,
        }


def validate(tool: Tool, args: Any) -> str | None:
    """Енгізуді схемаға қарсы тексеру. Қате болса, сипаттамасын қайтарады."""
    if not isinstance(args, dict):
        return "input must be an object"
    spec = tool.spec()["input_schema"]
    for k in spec["required"]:
        if k not in args or args[k] in (None, ""):
            return f"missing required field: {k}"
    for k, v in args.items():
        p = spec["properties"].get(k)
        if p is None:
            return f"unknown field: {k}"
        t = _TYPES.get(p.get("type"))
        if t and not isinstance(v, t) or (p.get("type") in ("integer", "number") and isinstance(v, bool)):
            return f"field {k} must be {p.get('type')}"
        if "enum" in p and v not in p["enum"]:
            return f"field {k} must be one of {p['enum']}"
    return None


@dataclass
class Registry:
    tools: dict[str, Tool] = field(default_factory=dict)

    def add(self, *tools: Tool) -> None:
        for t in tools:
            self.tools[t.name] = t

    def specs(self) -> list[dict]:
        return [t.spec() for t in self.tools.values()]

    def run(self, name: str, args: Any, ctx: Context) -> tuple[Any, bool]:
        """Құралды орындау. (нәтиже, қате ме) қайтарады; нәтиже — мәтін немесе content блоктарының тізімі."""
        tool = self.tools.get(name)
        if not tool:
            return f"Unknown tool: {name}", True
        err = validate(tool, args)
        if err:
            return f"INVALID_INPUT: {err}", True
        args = dict(args)
        question = args.pop(CONFIRM_FIELD, None)
        if tool.is_dangerous(args):
            if not ctx.confirm(question or "Сэр, растайсыз ба?"):
                log.info("declined: %s %s", name, args)
                return "The user did NOT confirm. The action was not performed. Do not retry unless asked again.", False
        try:
            log.info("run: %s %s", name, args)
            out = tool.func(ctx, **args) if tool.needs_ctx else tool.func(**args)
            return (out if out is not None else "done"), False
        except ToolError as e:
            return str(e), True
        except Exception as e:  # құрал құласа да Джарвис жұмысын жалғастырады
            log.error("tool %s failed: %s", name, traceback.format_exc())
            return f"Error: {type(e).__name__}: {e}", True
