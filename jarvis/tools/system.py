"""Компьютерді басқару құралдары (Windows). Windows-қа тән кітапханалар тек қажет кезде жүктеледі."""
from __future__ import annotations

import base64
import difflib
import io
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus

from ..config import DATA
from . import Context, Registry, Tool, ToolError

IS_WIN = sys.platform == "win32"
HOME = Path.home()


def _need_windows() -> None:
    if not IS_WIN:
        raise ToolError("This action works only on Windows.")


def _startfile(target: str) -> None:
    _need_windows()
    os.startfile(target)  # type: ignore[attr-defined]


# ---------------------------------------------------------------- бағдарламалар

ALIASES = {
    # Қазақша/орысша атаулар → Windows атауы немесе команда
    "блокнот": "notepad", "notepad": "notepad", "калькулятор": "calc", "calculator": "calc",
    "проводник": "explorer", "зерттеуші": "explorer", "файлдар": "explorer", "explorer": "explorer",
    "параметрлер": "ms-settings:", "баптаулар": "ms-settings:", "настройки": "ms-settings:", "settings": "ms-settings:",
    "диспетчер задач": "taskmgr", "тапсырмалар диспетчері": "taskmgr", "task manager": "taskmgr",
    "paint": "mspaint", "пэйнт": "mspaint", "cmd": "cmd", "командная строка": "cmd", "терминал": "wt", "terminal": "wt",
    "powershell": "powershell", "панель управления": "control", "control panel": "control",
    "камера": "microsoft.windows.camera:", "camera": "microsoft.windows.camera:", "калькулятор windows": "calc",
}

_apps: dict[str, str] | None = None
_apps_lock = threading.Lock()


def _scan_apps() -> dict[str, str]:
    """Бастау мәзіріндегі және жұмыс үстеліндегі жарлықтар + Microsoft Store қосымшалары."""
    found: dict[str, str] = {}
    roots = [Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
             Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
             HOME / "Desktop", Path(os.environ.get("PUBLIC", "")) / "Desktop"]
    for r in roots:
        if r.is_dir():
            for p in r.rglob("*"):
                if p.suffix.lower() in (".lnk", ".url", ".appref-ms"):
                    name = p.stem.lower()
                    if "uninstall" not in name and "удал" not in name:
                        found.setdefault(name, str(p))
    if IS_WIN:
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
                                 capture_output=True, text=True, timeout=20, creationflags=0x08000000).stdout
            for a in json.loads(out or "[]"):
                found.setdefault(a["Name"].lower(), "shell:AppsFolder\\" + a["AppID"])
        except Exception:
            pass
    return found


def apps() -> dict[str, str]:
    global _apps
    with _apps_lock:
        if _apps is None:
            _apps = _scan_apps()
        return _apps


def warm_up() -> None:
    """Бағдарламалар тізімін алдын ала жинау (бірінші команда тез орындалуы үшін)."""
    threading.Thread(target=apps, daemon=True).start()


def find_app(name: str, index: dict[str, str]) -> tuple[str | None, list[str]]:
    n = name.lower().strip()
    if n in index:
        return index[n], []
    contains = sorted((k for k in index if n in k), key=len)
    if contains:
        return index[contains[0]], contains[1:5]
    close = difflib.get_close_matches(n, list(index), n=5, cutoff=0.6)
    if close:
        return index[close[0]], close[1:]
    return None, difflib.get_close_matches(n, list(index), n=5, cutoff=0.3)


def open_app(name: str) -> str:
    n = name.lower().strip()
    if n in ALIASES:
        target = ALIASES[n]
        if target.endswith(":"):
            _startfile(target)
        else:
            _need_windows()
            subprocess.Popen(target, shell=True, creationflags=0x08000000)
        return f"Opened {name}"
    target, others = find_app(n, apps())
    if not target:
        hint = f" Similar: {', '.join(others)}" if others else ""
        raise ToolError(f"App '{name}' not found.{hint}")
    if target.startswith("shell:"):
        _need_windows()
        subprocess.Popen(["explorer.exe", target])
    else:
        _startfile(target)
    return f"Opened {Path(target).stem if not target.startswith('shell:') else name}"


def close_app(name: str) -> str:
    import psutil
    n = name.lower().removesuffix(".exe")
    killed = []
    for p in psutil.process_iter(["name", "pid"]):
        pn = (p.info["name"] or "").lower().removesuffix(".exe")
        if pn and (pn == n or n in pn) and p.pid != os.getpid() and pn not in ("explorer", "python", "pythonw"):
            try:
                p.terminate()
                killed.append(p.info["name"])
            except Exception:
                pass
    if not killed:
        raise ToolError(f"No running process matches '{name}'.")
    return f"Closed: {', '.join(sorted(set(killed)))}"


def running_apps() -> str:
    import psutil
    rows = {}
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            nm = p.info["name"]
            rows[nm] = rows.get(nm, 0) + p.info["memory_info"].rss
        except Exception:
            pass
    top = sorted(rows.items(), key=lambda x: -x[1])[:25]
    return "\n".join(f"{n}: {m // 2**20} MB" for n, m in top)


# ---------------------------------------------------------------- файлдар

KNOWN = {"desktop": "Desktop", "жұмыс үстелі": "Desktop", "рабочий стол": "Desktop", "downloads": "Downloads",
         "жүктеулер": "Downloads", "загрузки": "Downloads", "documents": "Documents", "құжаттар": "Documents",
         "документы": "Documents", "pictures": "Pictures", "суреттер": "Pictures", "изображения": "Pictures",
         "videos": "Videos", "бейнелер": "Videos", "видео": "Videos", "music": "Music", "музыка": "Music"}


def resolve(path: str) -> Path:
    p = path.strip().strip('"')
    if p.lower() in KNOWN:
        return HOME / KNOWN[p.lower()]
    q = Path(os.path.expandvars(os.path.expanduser(p)))
    return q if q.is_absolute() else HOME / q


def inside_home(p: Path) -> bool:
    try:
        return p.resolve().is_relative_to(HOME.resolve())
    except OSError:
        return False


def open_path(path: str) -> str:
    p = resolve(path)
    if not p.exists():
        raise ToolError(f"Not found: {p}")
    _startfile(str(p))
    return f"Opened {p}"


SEARCH_SKIP = {"appdata", "node_modules", ".git", "$recycle.bin", "venv", ".venv", "__pycache__"}


def find_files(query: str, folder: str = "", extension: str = "") -> str:
    """Пайдаланушы қалталарынан аты бойынша іздеу (5 секунд шегі)."""
    roots = [resolve(folder)] if folder else [HOME / d for d in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music", "OneDrive")]
    words = [w for w in query.lower().split() if w]
    ext = extension.lower().lstrip(".")
    hits: list[tuple[float, Path]] = []
    deadline = time.monotonic() + 5
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in SEARCH_SKIP and not d.startswith(".")]
            for f in filenames + [d for d in dirnames]:
                fl = f.lower()
                if all(w in fl for w in words) and (not ext or fl.endswith("." + ext)):
                    p = Path(dirpath) / f
                    try:
                        hits.append((p.stat().st_mtime, p))
                    except OSError:
                        pass
            if time.monotonic() > deadline or len(hits) > 300:
                break
    if not hits:
        return "Nothing found."
    hits.sort(reverse=True)
    return "\n".join(f"{datetime.fromtimestamp(t):%Y-%m-%d %H:%M}  {p}" for t, p in hits[:30])


def write_file(path: str, content: str, append: bool = False) -> str:
    p = resolve(path)
    if not inside_home(p):
        raise ToolError("For safety, files can be written only inside the user's home folder.")
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a" if append else "w", encoding="utf-8") as f:
        f.write(content)
    return f"Saved {p}"


def read_file(path: str) -> str:
    p = resolve(path)
    if not p.is_file():
        raise ToolError(f"Not a file: {p}")
    if p.stat().st_size > 2_000_000:
        raise ToolError("File is too large to read (over 2 MB).")
    text = p.read_text(encoding="utf-8", errors="replace")
    return text[:20000] + ("\n…[truncated]" if len(text) > 20000 else "")


def delete_file(path: str) -> str:
    p = resolve(path)
    if not p.exists():
        raise ToolError(f"Not found: {p}")
    if not inside_home(p) or p.resolve() == HOME.resolve():
        raise ToolError("For safety, only items inside the user's home folder can be deleted.")
    from send2trash import send2trash
    send2trash(str(p))
    return f"Moved to Recycle Bin: {p}"


def _overwrites(args: dict) -> bool:
    return not args.get("append") and resolve(args.get("path", "")).exists()


# ---------------------------------------------------------------- интернет

def open_url(url: str) -> str:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    webbrowser.open(url)
    return f"Opened {url}"


def browser_search(query: str, site: str = "google") -> str:
    base = {"google": "https://www.google.com/search?q=", "youtube": "https://www.youtube.com/results?search_query=",
            "maps": "https://www.google.com/maps/search/", "wikipedia": "https://kk.wikipedia.org/w/index.php?search="}[site]
    webbrowser.open(base + quote_plus(query))
    return f"Opened {site} search for: {query}"


# ---------------------------------------------------------------- дыбыс, медиа, пернетақта

VK = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2, "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}


def _press_vk(code: int, times: int = 1) -> None:
    _need_windows()
    import ctypes
    for _ in range(times):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)
        time.sleep(0.01)


def media(action: str) -> str:
    _press_vk(VK[action])
    return f"{action} done"


def _endpoint():
    from pycaw.pycaw import AudioUtilities
    dev = AudioUtilities.GetSpeakers()
    if hasattr(dev, "EndpointVolume"):  # pycaw ≥ 2025
        return dev.EndpointVolume
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume
    return cast(dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))


def set_volume(percent: int) -> str:
    percent = max(0, min(100, percent))
    _need_windows()
    try:
        ep = _endpoint()
        ep.SetMute(0, None)
        ep.SetMasterVolumeLevelScalar(percent / 100, None)
    except Exception:
        # pycaw жұмыс істемесе: дыбыс пернелерімен (әр басу ≈ 2%)
        _press_vk(VK["volume_down"], 50)
        _press_vk(VK["volume_up"], round(percent / 2))
    return f"Volume set to {percent}%"


def get_volume() -> str:
    _need_windows()
    ep = _endpoint()
    return f"Volume {round(ep.GetMasterVolumeLevelScalar() * 100)}%, muted: {bool(ep.GetMute())}"


def press_keys(keys: str) -> str:
    """Мысалы: "win+d", "alt+tab", "ctrl+s", "alt+f4"."""
    import keyboard
    keyboard.send(keys)
    return f"Pressed {keys}"


def type_text(text: str) -> str:
    import keyboard
    keyboard.write(text, delay=0.005)
    return "Typed."


def clipboard(action: str, text: str = "") -> str:
    import pyperclip
    if action == "get":
        v = pyperclip.paste()
        return v[:10000] if v else "(clipboard is empty)"
    pyperclip.copy(text)
    return "Copied to clipboard."


# ---------------------------------------------------------------- жүйе

def power(action: str) -> str:
    _need_windows()
    if action == "lock":
        import ctypes
        ctypes.windll.user32.LockWorkStation()
    elif action == "sleep":
        subprocess.Popen("rundll32.exe powrprof.dll,SetSuspendState 0,1,0", shell=True)
    elif action == "shutdown":
        subprocess.Popen("shutdown /s /t 10", shell=True)
    elif action == "restart":
        subprocess.Popen("shutdown /r /t 10", shell=True)
    elif action == "sign_out":
        subprocess.Popen("shutdown /l", shell=True)
    elif action == "cancel":
        subprocess.Popen("shutdown /a", shell=True)
    return f"{action} started" + (" (in 10 seconds; say cancel to abort)" if action in ("shutdown", "restart") else "")


def system_info() -> str:
    import psutil
    parts = [f"CPU {psutil.cpu_percent(interval=0.4)}%", f"RAM {psutil.virtual_memory().percent}% used"]
    try:
        d = psutil.disk_usage(str(Path(HOME.anchor or "/")))
        parts.append(f"disk {d.free // 2**30} GB free of {d.total // 2**30} GB")
    except Exception:
        pass
    b = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if b:
        parts.append(f"battery {round(b.percent)}%{' charging' if b.power_plugged else ''}")
    parts.append(f"uptime {timedelta(seconds=int(time.time() - psutil.boot_time()))}")
    return ", ".join(parts)


def brightness(percent: int) -> str:
    import screen_brightness_control as sbc
    sbc.set_brightness(max(0, min(100, percent)))
    return f"Brightness {percent}%"


def run_powershell(command: str) -> str:
    _need_windows()
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                       capture_output=True, text=True, timeout=90, creationflags=0x08000000)
    out = (r.stdout or "") + (("\nSTDERR:\n" + r.stderr) if r.stderr.strip() else "")
    out = out.strip() or "(no output)"
    return f"exit code {r.returncode}\n" + (out[:6000] + "\n…[truncated]" if len(out) > 6000 else out)


def screenshot(question: str = "") -> list:
    """Экранды суретке түсіріп, Claude-ға көрсету (не көрініп тұр, қате мәтінін оқу т.б.)."""
    import mss
    from PIL import Image
    with mss.mss() as s:
        shot = s.grab(s.monitors[1])
        img = Image.frombytes("RGB", shot.size, shot.rgb)
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.standard_b64encode(buf.getvalue()).decode()}},
        {"type": "text", "text": f"Screenshot of the main monitor. {question}".strip()},
    ]


# ---------------------------------------------------------------- таймер, жад

def set_timer(ctx: Context, minutes: float, message: str) -> str:
    if minutes <= 0 or minutes > 24 * 60:
        raise ToolError("Timer must be between 0 and 1440 minutes.")
    t = threading.Timer(minutes * 60, ctx.announce, args=(message,))
    t.daemon = True
    t.start()
    at = datetime.now() + timedelta(minutes=minutes)
    return f"Timer set for {at:%H:%M}."


def remind_at(ctx: Context, time_hhmm: str, message: str) -> str:
    try:
        h, m = map(int, time_hhmm.replace(".", ":").split(":"))
        now = datetime.now()
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    except ValueError:
        raise ToolError("Time must look like 15:30.")
    if at <= now:
        at += timedelta(days=1)
    return set_timer(ctx, (at - now).total_seconds() / 60, message)


MEMORY = DATA / "memory.json"


def load_memory() -> list[dict]:
    try:
        return json.loads(MEMORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def remember(fact: str) -> str:
    mem = load_memory()
    mem.append({"fact": fact.strip(), "date": f"{datetime.now():%Y-%m-%d}"})
    MEMORY.parent.mkdir(exist_ok=True)
    MEMORY.write_text(json.dumps(mem[-200:], ensure_ascii=False, indent=1), encoding="utf-8")
    return "Remembered."


def forget(query: str) -> str:
    mem = load_memory()
    keep = [m for m in mem if query.lower() not in m["fact"].lower()]
    MEMORY.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
    return f"Forgot {len(mem) - len(keep)} item(s)."


def assistant(ctx: Context, action: str) -> str:
    ctx.control(action)
    return f"{action} scheduled"


# ---------------------------------------------------------------- тізілім

def S(desc: str, **kw) -> dict:
    return {"type": "string", "description": desc, **kw}


def build() -> Registry:
    r = Registry()
    r.add(
        Tool("open_app", "Open/launch an application by name (English or local name: chrome, telegram, word, spotify, notepad, calculator, settings...).",
             {"name": S("Application name")}, ["name"], open_app),
        Tool("close_app", "Close a running application by process name (e.g. chrome, telegram, winword). Unsaved work may be lost.",
             {"name": S("Process/app name")}, ["name"], close_app, dangerous=True),
        Tool("running_apps", "List running processes with memory use.", {}, [], running_apps),
        Tool("open_path", "Open a file or folder in its default app. Accepts absolute paths, paths relative to the home folder, or names: desktop, downloads, documents, pictures, videos, music.",
             {"path": S("Path or known folder name")}, ["path"], open_path),
        Tool("find_files", "Search the user's folders (Desktop, Documents, Downloads, Pictures, Videos, Music, OneDrive) for files whose names contain all query words. Newest first.",
             {"query": S("Words from the file name"), "folder": S("Optional folder to search in"), "extension": S("Optional extension, e.g. pdf, docx, mp4")}, ["query"], find_files),
        Tool("read_file", "Read a text file (up to 20,000 characters).", {"path": S("File path")}, ["path"], read_file),
        Tool("write_file", "Create or overwrite a text file inside the home folder (relative paths go to the home folder, e.g. Documents/notes.txt).",
             {"path": S("File path"), "content": S("Text to write"), "append": {"type": "boolean", "description": "Append instead of overwrite"}},
             ["path", "content"], write_file, dangerous=_overwrites),
        Tool("delete_file", "Move a file or folder inside the home folder to the Recycle Bin.", {"path": S("Path")}, ["path"], delete_file, dangerous=True),
        Tool("open_url", "Open a website in the default browser.", {"url": S("URL")}, ["url"], open_url),
        Tool("browser_search", "Open a search page in the browser (google, youtube for music/videos, maps, wikipedia).",
             {"query": S("Search text"), "site": S("Where to search", enum=["google", "youtube", "maps", "wikipedia"])}, ["query"], browser_search),
        Tool("media", "Control media playback or system volume with media keys.",
             {"action": S("Action", enum=list(VK))}, ["action"], media),
        Tool("set_volume", "Set the system volume to a percentage (0-100).", {"percent": {"type": "integer"}}, ["percent"], set_volume),
        Tool("get_volume", "Get the current system volume.", {}, [], get_volume),
        Tool("brightness", "Set screen brightness (laptops and supported monitors).", {"percent": {"type": "integer"}}, ["percent"], brightness),
        Tool("press_keys", "Press a keyboard shortcut, e.g. win+d (show desktop), alt+tab, ctrl+s, ctrl+shift+esc, alt+f4, win+shift+s (snip).",
             {"keys": S("Shortcut")}, ["keys"], press_keys, dangerous=lambda a: "f4" in a.get("keys", "").lower()),
        Tool("type_text", "Type text into the currently focused window, as if from the keyboard.", {"text": S("Text")}, ["text"], type_text),
        Tool("clipboard", "Read or set the clipboard.", {"action": S("get or set", enum=["get", "set"]), "text": S("Text for set")}, ["action"], clipboard),
        Tool("power", "Lock, sleep, shut down, restart, sign out, or cancel a pending shutdown.",
             {"action": S("Action", enum=["lock", "sleep", "shutdown", "restart", "sign_out", "cancel"])}, ["action"], power,
             dangerous=lambda a: a.get("action") in ("shutdown", "restart", "sign_out", "sleep")),
        Tool("system_info", "CPU, RAM, disk, battery and uptime.", {}, [], system_info),
        Tool("screenshot", "Take a screenshot of the main monitor and look at it (to answer 'what is on my screen', read an error, find a button).",
             {"question": S("What to look for")}, [], screenshot),
        Tool("run_powershell", "Run a PowerShell command and return its output. Use only when no other tool fits (e.g. Wi-Fi info, IP, installed programs, advanced settings).",
             {"command": S("PowerShell command")}, ["command"], run_powershell, dangerous=True),
        Tool("set_timer", "Set a timer; when it ends Jarvis says the message aloud.",
             {"minutes": {"type": "number"}, "message": S("What to say when the timer ends, in the user's language")}, ["minutes", "message"], set_timer, needs_ctx=True),
        Tool("remind_at", "Remind at a clock time today (or tomorrow if passed).",
             {"time_hhmm": S("Time like 15:30"), "message": S("What to say, in the user's language")}, ["time_hhmm", "message"], remind_at, needs_ctx=True),
        Tool("remember", "Save a lasting fact about the user or their preferences (name, favourite music, important folders...).",
             {"fact": S("The fact")}, ["fact"], remember),
        Tool("forget", "Delete remembered facts containing the given text.", {"query": S("Text to match")}, ["query"], forget),
        Tool("assistant", "Control Jarvis itself: 'sleep' (stop listening until the hotkey or HUD click), 'exit' (quit Jarvis).",
             {"action": S("Action", enum=["sleep", "exit"])}, ["action"], assistant, needs_ctx=True),
    )
    return r
