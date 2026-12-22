from jarvis.config import DEFAULTS
from jarvis.text import clean_for_speech, detect_lang, parse_confirmation, pop_sentences, split_wake

W = DEFAULTS["wake_words"]


def test_wake_word_variants_and_command():
    assert split_wake("Джарвис, браузерді аш", W) == (True, "браузерді аш")
    assert split_wake("Жарвис браузерді аш.", W) == (True, "браузерді аш.")
    assert split_wake("Jarvis, open Chrome", W) == (True, "open Chrome")
    assert split_wake("Эй, Джарвис! Сколько времени?", W) == (True, "Сколько времени?")
    assert split_wake("Джарвис.", W) == (True, "")
    assert split_wake("джарвису скажи", W)[0]  # септік жалғауы
    # сөз басында емес — оянбайды
    assert split_wake("кеше мен темір адам туралы кино көрдім онда джарвис бар", W) == (False, "")
    assert split_wake("музыканы қос", W) == (False, "")


def test_wake_word_fuzzy_whisper_spellings():
    for heard in ("Жарвыс, браузерді аш", "Джарвыс браузерді аш", "Жарбыс браузерді аш", "Чарвис, браузерді аш",
                  "Djarvis браузерді аш", "Jarviz, браузерді аш", "Джаррвис браузерді аш", "Жарвиз браузерді аш"):
        assert split_wake(heard, W) == (True, "браузерді аш"), heard
    for other in ("Жарайды, рахмет", "Жаңалықтар қандай", "Чарльз келді", "Жарыс болады", "Сервис жұмыс істемейді", "Жасыл түс"):
        assert split_wake(other, W)[0] is False, other


def test_language_detection():
    assert detect_lang("Дайын, сэр. Браузер ашылды.") == "kk"
    assert detect_lang("Қайырлы таң, сэр.") == "kk"
    assert detect_lang("Готово, сэр. Браузер открыт.") == "ru"
    assert detect_lang("Done, sir.") == "en"
    assert detect_lang("12:30", "ru") == "ru"


def test_confirmation_parsing_prefers_no():
    for yes in ("Иә", "иә, өшір", "Да, конечно", "yes please", "Әрине"):
        assert parse_confirmation(yes) is True, yes
    for no in ("Жоқ", "жоқ, керек емес", "Нет", "No", "иә жоқ жоқ, тоқта"):
        assert parse_confirmation(no) is False, no
    assert parse_confirmation("ммм") is None
    assert parse_confirmation("") is None


def test_sentence_streaming():
    sents, rest = pop_sentences("Дайын, сэр. Браузер аш")
    assert sents == ["Дайын, сэр."] and rest == "Браузер аш"
    sents, rest = pop_sentences("Сағат 12:30. Ауа райы жақсы! Тағы")
    assert sents == ["Сағат 12:30.", "Ауа райы жақсы!"] and rest == "Тағы"
    assert pop_sentences("Аяқталмаған сөйлем.") == ([], "Аяқталмаған сөйлем.")


def test_clean_for_speech():
    assert clean_for_speech("**Дайын**, сэр: https://x.kz/a") == "Дайын, сэр:"
    assert clean_for_speech("[сілтеме](http://a.b) бар") == "сілтеме бар"


def test_config_repairs_hand_edits():
    from jarvis.config import lenient_json
    broken = '{\n  "model": "claude-opus-5-6",\n  "voices": {\n    "kk": "kk-KZ-DauletNeural"\n  },\n  "city": "Astana"\n}\n"barge_in": false\n'
    assert lenient_json(broken) == {"model": "claude-opus-5-6", "voices": {"kk": "kk-KZ-DauletNeural"},
                                    "city": "Astana", "barge_in": False}
    assert lenient_json('{"a": 1\n"b": True,\n}') == {"a": 1, "b": True}
