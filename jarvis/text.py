"""Мәтінмен жұмыс: ояту сөзін табу, тілді анықтау, растау жауабын түсіну, сөйлемге бөлу."""
from __future__ import annotations

import re

KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")
_WORD = re.compile(r"[\w'-]+", re.UNICODE)


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", " ", s.lower())).strip()


def split_wake(text: str, wake_words: list[str]) -> tuple[bool, str]:
    """Мәтінде ояту сөзі бар ма; бар болса, одан кейінгі бөлігі (команда) қайтарылады.

    «Джарвис, браузерді аш» → (True, "браузерді аш"); «Джарвис» → (True, "").
    Ояту сөзі сөйлемнің басында немесе алғашқы үш сөздің ішінде болуы керек:
    әңгіме арасында «Джарвис туралы кино» десеңіз, ол оянбайды.
    """
    words = _WORD.findall(text)
    for i, w in enumerate(words[:3]):
        lw = w.lower()
        if any(lw == ww or lw.startswith(ww) for ww in wake_words):
            # бастапқы мәтіннен ояту сөзінен кейінгі бөлікті кесіп аламыз (тыныс белгілерін сақтап)
            m = list(re.finditer(_WORD, text))[i]
            rest = text[m.end():].lstrip(" ,.!?:;—-")
            return True, rest.strip()
    return False, ""


def detect_lang(text: str, default: str = "kk") -> str:
    """Жауап мәтінінің тілі: қазақ әріптері → kk, кириллица → ru, латын → en."""
    if any(ch in KK_LETTERS for ch in text):
        return "kk"
    cyr = sum(1 for ch in text if "а" <= ch.lower() <= "я" or ch.lower() == "ё")
    lat = sum(1 for ch in text if "a" <= ch.lower() <= "z")
    if cyr == 0 and lat == 0:
        return default
    if cyr >= lat:
        # кириллица, бірақ қазақ әрпі жоқ: қысқа қазақ сөйлемі болуы мүмкін
        return default if default == "kk" and _looks_kazakh(text) else "ru"
    return "en"


_KK_HINTS = {"иә", "жоқ", "болды", "рахмет", "жақсы", "дайын", "сағат", "бүгін", "ертең", "мына", "ашылды", "жабылды"}


def _looks_kazakh(text: str) -> bool:
    return any(w in _KK_HINTS for w in normalize(text).split())


YES = {"иә", "ия", "иа", "иэ", "иа", "әрине", "болады", "жарайды", "мақұл", "растаймын", "да", "конечно", "давай", "подтверждаю",
       "yes", "yeah", "yep", "sure", "confirm", "ok", "okay", "окей", "ок", "го", "орында", "выполняй"}
NO = {"жоқ", "жок", "керек", "емес", "тоқта", "тоқтат", "нет", "не", "отмена", "стоп", "no", "nope", "cancel", "stop", "don't"}


def parse_confirmation(text: str) -> bool | None:
    """Растау сұрағына жауап: True (иә), False (жоқ), None (түсініксіз). «Жоқ» басым: күмәнді болса, орындалмайды."""
    words = normalize(text).split()
    if not words:
        return None
    if any(w in NO for w in words):
        return False
    if any(w in YES for w in words):
        return True
    return None


_SENT_END = re.compile(r"[.!?…]+[\"»)]?\s+")


def pop_sentences(buf: str) -> tuple[list[str], str]:
    """Ағынмен келген мәтіннен толық сөйлемдерді бөліп алу (оларды бірден дыбыстауға болады).

    Сөйлем соңындағы белгіден кейін бос орын келгенде ғана бөлінеді; қалған бөлігі буферде қалады.
    """
    out = []
    while (m := _SENT_END.search(buf)):
        sent = buf[:m.end()].strip()
        if sent:
            out.append(sent)
        buf = buf[m.end():]
    return out, buf


def clean_for_speech(s: str) -> str:
    """Markdown пен сілтемелерді дауыстауға жарамды етіп тазалау."""
    s = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", s)
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"[*_`#>|]+", "", s)
    return re.sub(r"\s+", " ", s).strip()
