"""Автожаңарту: GitHub-тағы соңғы нұсқаны тексеру, жүктеу, орнату, Джарвисті қайта қосу.

Сіздің баптауларыңыз (config.json), журнал мен жад (data/) және кітапханалар (.venv/) өзгермейді.
Қолмен: update.bat.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import __version__, config

log = logging.getLogger("jarvis.updater")

DEFAULT_REPO = "akhatkhuzhayev/jarvis"
KEEP = {"config.json", "data", ".venv", ".git"}
UA = {"User-Agent": "JarvisUpdater/1.0"}


class UpdateError(Exception):
    pass


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def is_newer(remote: str, local: str = __version__) -> bool:
    return parse_version(remote) > parse_version(local)


def latest(repo: str | None = None, timeout: float = 15) -> dict:
    """{"version", "url", "notes"} — GitHub-тағы main тармағының нұсқасы (jarvis/__init__.py).
    Нұсқа нөмірі тек тексерілген өзгерістерден кейін көтеріледі. Репозиторий жабық (private) болса — UpdateError."""
    repo = repo or config.load().get("update_repo", DEFAULT_REPO)
    req = urllib.request.Request(f"https://raw.githubusercontent.com/{repo}/main/jarvis/__init__.py",
                                 headers={"User-Agent": UA["User-Agent"], "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("Жаңарту көзі табылмады: GitHub репозиторийі жабық (private).") from e
        raise UpdateError(f"GitHub қатесі: {e.code}") from e
    except OSError as e:
        raise UpdateError(f"Интернет жоқ: {e}") from e
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not m:
        raise UpdateError("Нұсқа нөмірі табылмады.")
    return {"version": m.group(1), "url": f"https://codeload.github.com/{repo}/zip/refs/heads/main", "notes": ""}


def _download(url: str, dest: Path, progress: Callable[[str], None]) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while chunk := r.read(1 << 16):
            f.write(chunk)
            got += len(chunk)
            if total:
                progress(f"Жаңарту жүктелуде: {got * 100 // total}%")


def _members(z: zipfile.ZipFile) -> tuple[str, list[zipfile.ZipInfo]]:
    """Архив түбірі: GitHub zipball «owner-repo-sha/» қалтасымен келеді, біздің zip — қалтасыз."""
    names = [i.filename for i in z.infolist()]
    first = {n.split("/", 1)[0] for n in names if n}
    prefix = (next(iter(first)) + "/") if len(first) == 1 and all("/" in n or n.endswith("/") for n in names) else ""
    out = []
    for i in z.infolist():
        rel = i.filename[len(prefix):]
        if not rel or rel.endswith("/"):
            continue
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts:
            raise UpdateError("Архивте қауіпті жол бар.")
        out.append(i)
    return prefix, out


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def install(info: dict, root: Path | None = None, progress: Callable[[str], None] = lambda s: None,
            pip: bool = True) -> str:
    """Жаңа нұсқаны орнату. Орнатылған нұсқа нөмірін қайтарады."""
    root = root or config.ROOT
    data = root / "data"
    data.mkdir(exist_ok=True)
    zpath = data / "update.zip"
    progress("Жаңарту жүктелуде…")
    _download(info["url"], zpath, progress)
    with zipfile.ZipFile(zpath) as z:
        prefix, members = _members(z)
        rels = {m.filename[len(prefix):] for m in members}
        if "jarvis/__init__.py" not in rels or "jarvis/app.py" not in rels:
            raise UpdateError("Архив Джарвиске ұқсамайды.")
        init = z.read(prefix + "jarvis/__init__.py").decode("utf-8")
        m = re.search(r'__version__\s*=\s*"([^"]+)"', init)
        new_version = m.group(1) if m else info.get("version", "?")
        old_req = _sha(root / "requirements.txt")
        progress("Жаңарту орнатылуда…")
        for mbr in members:
            rel = mbr.filename[len(prefix):]
            if rel.split("/", 1)[0] in KEEP:
                continue
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(mbr) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    zpath.unlink(missing_ok=True)
    if pip and _sha(root / "requirements.txt") != old_req:
        progress("Жаңа кітапханалар орнатылуда…")
        py = Path(sys.executable)
        py = py.with_name("python.exe") if py.name.lower() == "pythonw.exe" else py
        subprocess.run([str(py), "-m", "pip", "install", "-q", "-r", str(root / "requirements.txt")],
                       cwd=root, timeout=1800, creationflags=0x08000000 if sys.platform == "win32" else 0)
    log.info("updated %s -> %s", __version__, new_version)
    return new_version


def restart() -> None:
    """Жаңа Джарвисті іске қосу (ескісі жабылғанша ол күтеді)."""
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([sys.executable, "-m", "jarvis", "--restarted"], cwd=config.ROOT, creationflags=flags, close_fds=True)


def main() -> None:
    """update.bat"""
    print(f"JARVIS қазіргі нұсқасы: {__version__}")
    try:
        info = latest()
    except UpdateError as e:
        print(f"✗ {e}")
        return
    if not is_newer(info["version"]):
        print(f"✓ Сізде ең соңғы нұсқа ({info['version'] or __version__}).")
        return
    print(f"Жаңа нұсқа: {info['version']}\n")
    if input("Орнатайын ба? (y/n): ").strip().lower() not in ("y", "yes", "иә", "да", "д"):
        return
    try:
        v = install(info, progress=lambda s: print("  " + s, end="\r", flush=True))
    except UpdateError as e:
        print(f"\n✗ {e}")
        return
    print(f"\n✓ Орнатылды: {v}. Джарвисті start.bat арқылы қайта қосыңыз.")


if __name__ == "__main__":
    main()
