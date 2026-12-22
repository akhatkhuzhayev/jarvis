"""Whisper моделін жүктеу: компьютерде бар болса интернетке шықпайды, жоқ болса пайызбен көрсетіп жүктейді."""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("jarvis.models")

REPOS = {
    "tiny": "Systran/faster-whisper-tiny", "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small", "medium": "Systran/faster-whisper-medium",
    "large-v2": "Systran/faster-whisper-large-v2", "large-v3": "Systran/faster-whisper-large-v3",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}
SIZES_MB = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v2": 3090, "large-v3": 3090,
            "large-v3-turbo": 1620, "turbo": 1620}
PATTERNS = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]


def _dir_mb(path: Path) -> float:
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total / 2**20


def ensure(name: str, progress: Callable[[str], None] = lambda s: None) -> str:
    """Модельдің жергілікті жолын қайтарады. Атауы белгісіз болса (өз жолы), өзгертусіз қайтарады."""
    from huggingface_hub import constants, snapshot_download
    repo = REPOS.get(name)
    if repo is None:
        return name
    try:  # бұрын жүктелген болса — интернетсіз, бірден
        return snapshot_download(repo, allow_patterns=PATTERNS, local_files_only=True)
    except Exception:
        pass
    cache = Path(constants.HF_HUB_CACHE) / ("models--" + repo.replace("/", "--"))
    total = SIZES_MB.get(name, 1000)
    done = threading.Event()

    def watch() -> None:
        start = _dir_mb(cache) if cache.exists() else 0.0
        t0 = time.monotonic()
        while not done.wait(2):
            mb = _dir_mb(cache) if cache.exists() else 0.0
            pct = min(99, int(mb / total * 100))
            speed = max(0.0, (mb - start) / max(1e-6, time.monotonic() - t0))
            msg = f"Модель жүктелуде ({name}): {pct}%  ·  {mb:.0f}/{total} МБ  ·  {speed:.1f} МБ/с"
            print("  " + msg, flush=True)
            progress(msg)

    log.info("downloading whisper %s (~%d MB)", name, total)
    progress(f"Модель жүктелуде ({name}, ~{total} МБ)…")
    threading.Thread(target=watch, daemon=True).start()
    try:
        path = snapshot_download(repo, allow_patterns=PATTERNS)
    finally:
        done.set()
    log.info("downloaded %s", name)
    return path
