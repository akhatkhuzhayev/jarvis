"""Мәтінмен жұмыс: ояту сөзін табу, тілді анықтау, растау жауабын түсіну, сөйлемге бөлу."""
from __future__ import annotations

import difflib
import re

KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")
_WORD = re.compile(r"[\w'-]+", re.UNICODE)


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", " ", s.lower())).strip()


_SKEL = str.maketrans({
    "д": "d", "ж": "j", "ч": "j", "щ": "j", "ш": "j", "а": "a", "ә": "a", "я": "a", "р": "r", "в": "v", "б": "v", "у": "v",
    "и": "i", "і": "i", "ы": "i", "е": "i", "э": "i", "й": "i", "ё": "i", "с": "s", "з": "s", "ц": "s", "к": "k", "қ": "k",
    "о": "o", "ө": "o", "x": "k", "c": "s", "z": "s", "y": "i", "e": "i", "w": "v", "b": "v", "g": "j", "h": "", "ь": "", "ъ": "",
    "'": "", "-": "",
})


def skeleton(word: str) -> str:
    """Сөздің «дыбыстық қаңқасы»: кириллица/латын, ұқсас дыбыстар бір әріпке келтіріледі.

    Джарвис, Жарвыс, Джервис, Jarvis, Djarvis, Чарвис → бәрі "jarvis" немесе соған өте жақын.
    """
    sk = word.lower().translate(_SKEL)
    sk = sk.replace("dj", "j").replace("dz", "j").replace("ch", "j").replace("sh", "j")
    return re.sub(r"(.)\1+", r"\1", sk)  # қос әріптер: «джаррвис» → «jarvis»


def is_wake(word: str, wake_words: list[str]) -> bool:
    lw = word.lower()
    if any(lw == ww or lw.startswith(ww) for ww in wake_words):
        return True
    sk = skeleton(lw)
    if len(sk) < 5 or "v" not in sk[2:5]:  # «Жарыс», «Жасыл» сияқты сөздерде «в/б» дыбысы жоқ
        return False
    # септік жалғауы болса да («Джарвиске», «Джарвисім») алдыңғы бөлігін салыстырамыз
    for cand in {sk, sk[:6], sk[:7]}:
        if difflib.SequenceMatcher(None, cand, "jarvis").ratio() >= 0.8:
            return True
    return False


def split_wake(text: str, wake_words: list[str]) -> tuple[bool, str]:
    """Мәтінде ояту сөзі бар ма; бар болса, одан кейінгі бөлігі (команда) қайтарылады.

    «Джарвис, браузерді аш» → (True, "браузерді аш"); «Джарвис» → (True, "").
    Ояту сөзі сөйлемнің басында немесе алғашқы үш сөздің ішінде болуы керек:
    әңгіме арасында «Джарвис туралы кино» десеңіз, ол оянбайды.
    """
    matches = list(_WORD.finditer(text))
    for m in matches[:3]:
        if is_wake(m.group(0), wake_words):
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
