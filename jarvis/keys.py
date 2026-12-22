"""API кілтін қауіпсіз сақтау: Windows Credential Manager (keyring). Кілт ешқашан файлға немесе журналға жазылмайды.

setup_key.bat: кілтті Console-да «Копировать» басып көшіресіз де, осы терезеде Enter басасыз —
кілт буферден алынады, тексеріледі, сақталады, сосын буфер тазаланады.
"""
from __future__ import annotations

import getpass
import os
import re

SERVICE, USER = "jarvis-assistant", "anthropic-api-key"
KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")


def get_key() -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return None  # SDK өзі алады
    try:
        import keyring
        return keyring.get_password(SERVICE, USER)
    except Exception:
        return None


def extract_key(text: str | None) -> str | None:
    """Мәтіннен кілтті табу (бос орын, тырнақша, жаңа жол болса да)."""
    m = KEY_RE.search(text or "")
    return m.group(0) if m else None


def mask(key: str) -> str:
    return f"{key[:10]}…{key[-4:]} ({len(key)} таңба)"


def _clipboard() -> str:
    try:
        import pyperclip
        return pyperclip.paste() or ""
    except Exception:
        return ""


def check(key: str) -> tuple[bool, str]:
    """Кілтті Anthropic-ке тексеру (тегін сұрау: модельдер тізімі)."""
    import anthropic
    try:
        anthropic.Anthropic(api_key=key, timeout=20.0).models.list(limit=1)
        return True, "✓ Кілт жарамды."
    except anthropic.AuthenticationError:
        return False, "✗ Anthropic бұл кілтті қабылдамады. Console-да жаңа кілт жасап, қайталаңыз."
    except anthropic.PermissionDeniedError:
        return True, "✓ Кілт танылды, бірақ рұқсат шектеулі. Console → Billing бетінде балансты тексеріңіз."
    except anthropic.APIConnectionError:
        return True, "? Интернет жоқ, кілтті тексере алмадым (бірақ ол сақталды)."
    except Exception as e:
        return True, f"? Тексеру мүмкін болмады ({type(e).__name__}), бірақ кілт сақталды."


def main() -> None:
    import keyring
    print("=" * 60)
    print(" JARVIS: API кілтін сақтау")
    print("=" * 60)
    print(" 1) platform.claude.com → API Keys бетінде кілтті жасап, «Копировать» басыңыз.")
    print(" 2) Осы терезеге оралып, ENTER басыңыз (ештеңе жазбай).")
    print()
    input(" Кілтті көшірдіңіз бе? ENTER басыңыз... ")
    key = extract_key(_clipboard())
    if key:
        print(f" Буферден кілт табылды: {mask(key)}")
    else:
        print(" Буферде кілт табылмады.")
        print(" Кілтті қолмен қойыңыз: тінтуірдің ОҢ жақ батырмасы немесе Ctrl+V, сосын ENTER.")
        print(" (Қауіпсіздік үшін экранда ештеңе көрінбейді — бұл қалыпты.)")
        raw = getpass.getpass(" Кілт: ")
        key = extract_key(raw)
        if not key:
            got = len(raw.strip())
            print()
            print(f" ✗ Кілт танылмады (енгізілгені: {got} таңба). Кілт «sk-ant-» деп басталуы керек.")
            print("   Console-да «Копировать» басып, setup_key.bat-ты қайта іске қосыңыз.")
            return
        print(f" Кілт қабылданды: {mask(key)}")
    keyring.set_password(SERVICE, USER, key)
    if keyring.get_password(SERVICE, USER) != key:
        print(" ✗ Windows Credential Manager-ге сақтау мүмкін болмады.")
        return
    try:
        import pyperclip
        if extract_key(pyperclip.paste()) == key:
            pyperclip.copy("")  # кілт буферде қалмасын
    except Exception:
        pass
    print(" Тексеріп жатырмын…")
    ok, msg = check(key)
    print(" " + msg)
    print()
    if ok:
        print(" ✓ КІЛТ САҚТАЛДЫ. Енді test_mic.bat, сосын start.bat басыңыз.")


def check_full() -> None:
    """test_api.bat: сақталған кілтпен Джарвис жіберетін сұраудың дәл өзін (өте қысқа) жіберіп, нақты қатені көрсету."""
    import anthropic

    from . import config
    cfg = config.load()
    print("=" * 60)
    print(" JARVIS: Claude API тексеру")
    print("=" * 60)
    env = os.environ.get("ANTHROPIC_API_KEY")
    key = get_key() or env
    if env:
        print(f" ⚠ ANTHROPIC_API_KEY айнымалысы бар: {mask(env) if extract_key(env) else 'жарамсыз пішім'}. Ол бірінші қолданылады.")
    if not key:
        print(" ✗ Сақталған кілт табылмады. setup_key.bat іске қосыңыз.")
        return
    if not extract_key(key) or extract_key(key) != key:
        print(f" ✗ Сақталған кілттің пішімі дұрыс емес ({len(key)} таңба). setup_key.bat арқылы қайта енгізіңіз.")
        return
    print(f" Кілт: {mask(key)}")
    client = anthropic.Anthropic(api_key=key, timeout=60.0)
    print("\n 1) Кілт жарамды ма…")
    try:
        client.models.list(limit=1)
        print("    ✓ Иә")
    except anthropic.APIStatusError as e:
        print(f"    ✗ {e.status_code}: {e.message}")
        print("    → Console → API Keys бетінде жаңа кілт жасап, setup_key.bat арқылы енгізіңіз.")
        return
    except anthropic.APIConnectionError:
        print("    ✗ Интернетке қосылу мүмкін болмады.")
        return
    print(f"\n 2) {cfg['model']} моделіне сұрау…")
    try:
        r = client.beta.messages.create(
            model=cfg["model"], max_tokens=200, messages=[{"role": "user", "content": "Say: ready"}],
            output_config={"effort": "low"}, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        text = "".join(b.text for b in r.content if b.type == "text").strip()
        print(f"    ✓ Жауап: «{text[:60]}» (модель {r.model})")
    except anthropic.APIStatusError as e:
        print(f"    ✗ {e.status_code}: {e.message}")
        msg = str(e.message).lower()
        if "credit" in msg or "balance" in msg:
            print("    → Баланс жоқ: Console → Settings → Billing бетінде $5–10 салыңыз (төлем түскенше бірнеше минут).")
        elif "retention" in msg or "zero data" in msg:
            print("    → Бұл модель 30 күн деректерді сақтауды талап етеді. config.json → \"model\": \"claude-opus-5-5\" деп өзгертіңіз.")
        elif e.status_code in (403, 404):
            print("    → Кілттің workspace-інде бұл модельге рұқсат жоқ. Console → Workspaces → модель шектеулерін тексеріңіз.")
        print("    Осы терезенің скриншотын жіберуге болады (кілт жасырылған).")
        return

    print("\n 3) Джарвистің толық сұрауы (құралдар, веб-іздеу, ағын)…")
    from .brain import Brain
    from .tools.system import build
    brain = Brain(cfg, build(), client=client)
    for attempt in range(2):
        brain.messages = [{"role": "user", "content": "Reply with one short word: ready. Do not use tools."}]
        try:
            r = brain.request(lambda t: None)
            text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
            print(f"    ✓ Жауап: «{text[:60]}» (stop: {r.stop_reason})")
            print("\n ✓ БӘРІ ДҰРЫС. start.bat арқылы Джарвисті қосыңыз.")
            return
        except anthropic.APIStatusError as e:
            print(f"    ✗ {e.status_code}: {e.message}")
            if attempt == 0 and brain.drop_web_search(str(e)):
                print("    → Веб-іздеу Console-да өшірулі. Онсыз қайталаймын (Джарвис мұны өзі де жасайды)…")
                print("      Қосу үшін: platform.claude.com → Settings → Privacy → Web search → Enable.")
                continue
            print("    Осы терезенің скриншотын жіберіңіз (кілт жасырылған).")
            return
        except Exception as e:
            print(f"    ✗ {type(e).__name__}: {e}")
            print("    Осы терезенің скриншотын жіберіңіз (кілт жасырылған).")
            return


if __name__ == "__main__":
    import sys
    try:
        check_full() if "--check" in sys.argv else main()
    except Exception as e:
        print(f"\n ✗ Қате: {type(e).__name__}: {e}")
        print("   Осы жазудың скриншотын жіберуге болады (онда кілт жоқ).")
