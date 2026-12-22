"""Қазақшаға арнайы оқытылған Whisper моделін орнату (kazakh_model.bat).

Модель: CANDIDATES тізіміндегі бірінші қолжетімдісі (қазақ тіліне қосымша оқытылған Whisper).
Ол Hugging Face-те Transformers пішімінде тұр; Джарвис faster-whisper (CTranslate2) пішімін қолданады,
сондықтан бір рет түрлендіреміз → data/models/whisper-kk. Сосын config.json-да "whisper_model": "kazakh".
Түрлендіруге уақытша transformers + torch (CPU) керек: ~1 ГБ жүктеу, 5–15 минут.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import config

# Ретімен көреміз: біреуі жабық не өшірілген болса, келесісіне өтеміз
CANDIDATES = ["abilmansplus/whisper-turbo-ksc2",          # large-v3-turbo, KSC2: WER ≈ 9.2%
              "shyngys879/kazakh-whisper-large-v3-turbo",  # large-v3-turbo, FLEURS: WER ≈ 11.8%
              "olzhasAl/whisper-large-v3-tulpar"]          # large-v3, ~900 сағат қазақша
OUT = config.DATA / "models" / "whisper-kk"
EXTRA = ["tokenizer.json", "preprocessor_config.json"]


def pip(*args: str) -> None:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *args])


def convert(repo: str, out: Path = OUT) -> Path:
    import ctranslate2
    from huggingface_hub import list_repo_files, snapshot_download
    files = set(list_repo_files(repo))
    print(f"  Модель жүктелуде: {repo} …", flush=True)
    src = Path(snapshot_download(repo, allow_patterns=["*.json", "*.safetensors", "*.bin", "*.txt", "*.model"]))
    tmp = out.with_name(out.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    print("  Түрлендірілуде (CTranslate2, float16)…", flush=True)
    ctranslate2.converters.TransformersConverter(
        str(src), copy_files=[f for f in EXTRA if f in files], load_as_float16=True,
    ).convert(str(tmp), quantization="float16", force=True)
    if not (tmp / "preprocessor_config.json").exists():  # turbo 128 mel қолданады: бұл файлсыз дұрыс жұмыс істемейді
        base = snapshot_download("openai/whisper-large-v3-turbo", allow_patterns=["preprocessor_config.json", "tokenizer.json"])
        for f in EXTRA:
            if not (tmp / f).exists() and (Path(base) / f).exists():
                shutil.copy(Path(base) / f, tmp / f)
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    return out


def set_config() -> None:
    f = config.ROOT / "config.json"
    cfg = config.lenient_json(f.read_text(encoding="utf-8-sig")) if f.exists() else {}
    cfg["whisper_model"] = "kazakh"
    f.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    repos = sys.argv[1:] or CANDIDATES
    print("=== Қазақша тану моделін орнату ===")
    try:
        import transformers  # noqa: F401
        import torch  # noqa: F401
    except ImportError:
        print("  Түрлендіру құралдары орнатылуда (бір рет, ~1 ГБ)…", flush=True)
        pip("torch", "--index-url", "https://download.pytorch.org/whl/cpu")
        pip("transformers>=4.45", "safetensors")
    out = None
    for repo in repos:
        try:
            out = convert(repo)
            print(f"  Модель: {repo}")
            break
        except Exception as e:  # noqa: BLE001
            print(f"  ✗ {repo}: {str(e)[:150]}")
    if out is None:
        print("\n✗ Сәтсіз. Интернетті тексеріп, қайта басыңыз.")
        sys.exit(1)
    set_config()
    print(f"\n✓ Дайын: {out}\n  config.json → \"whisper_model\": \"kazakh\". Джарвисті қайта қосыңыз.")


if __name__ == "__main__":
    main()
