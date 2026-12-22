"""API кілтін қауіпсіз сақтау: Windows Credential Manager (keyring). Кілт ешқашан файлға немесе журналға жазылмайды."""
from __future__ import annotations

import getpass
import os

SERVICE, USER = "jarvis-assistant", "anthropic-api-key"


def get_key() -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return None  # SDK өзі алады
    try:
        import keyring
        return keyring.get_password(SERVICE, USER)
    except Exception:
        return None


def main() -> None:
    import keyring
    print("Anthropic API кілтін енгізіңіз (экранда көрінбейді). Жою үшін бос қалдырып Enter басыңыз.")
    key = getpass.getpass("Кілт: ").strip()
    if not key:
        try:
            keyring.delete_password(SERVICE, USER)
            print("Кілт жойылды.")
        except Exception:
            print("Сақталған кілт жоқ.")
        return
    if not key.startswith("sk-ant-"):
        print("Ескерту: кілт әдетте sk-ant- деп басталады. Бәрібір сақталды.")
    keyring.set_password(SERVICE, USER, key)
    print("Кілт Windows Credential Manager-ге сақталды. Енді start.bat арқылы Джарвисті қосыңыз.")


if __name__ == "__main__":
    main()
