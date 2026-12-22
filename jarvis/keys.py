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


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n ✗ Қате: {type(e).__name__}: {e}")
        print("   Осы жазудың скриншотын жіберуге болады (онда кілт жоқ).")
