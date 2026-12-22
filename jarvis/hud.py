"""HUD: экран бұрышындағы мөлдір, үнемі үстінде тұратын шеңбер (реактор стилі).

Күйлер: idle (күңгірт көгілдір), listening (жарқын, пульсирует), thinking/working (қызғылт сары, айналады),
speaking (толқын), sleeping (сұр). Шертсеңіз — тыңдайды, оң жақ батырма — мәзір, сүйреп жылжытуға болады.
"""
from __future__ import annotations

import math
import queue
import time
import tkinter as tk
from typing import Callable

COLORS = {"idle": "#2bb3d9", "listening": "#53e8ff", "thinking": "#ffad33", "working": "#ff8a1f",
          "speaking": "#53e8ff", "sleeping": "#5d6b74", "error": "#ff4d4d"}
KEY = "#010203"  # мөлдір фон түсі


class HUD:
    def __init__(self, cfg: dict, on_click: Callable[[], None], on_toggle_sleep: Callable[[], None], on_exit: Callable[[], None],
                 level: Callable[[], float] = lambda: 0.0):
        self.size = cfg["hud_size"]
        self.state = "idle"
        self.caption = ""
        self.caption_until = 0.0
        self.level = level
        self.events: queue.Queue = queue.Queue()
        self.root = tk.Tk()
        self.root.title("JARVIS")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass
        w, h = self.size + 120, self.size + 40
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        corner = cfg["hud_corner"]
        x = 20 if "left" in corner else sw - w - 20
        y = 20 if "top" in corner else sh - h - 60
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.c = tk.Canvas(self.root, width=w, height=h, bg=KEY, highlightthickness=0)
        self.c.pack()
        self.cx, self.cy, self.w = w / 2, self.size / 2 + 4, w
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Тыңдауды тоқтату / қосу", command=on_toggle_sleep)
        menu.add_separator()
        menu.add_command(label="Джарвисті жабу", command=on_exit)
        self.c.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        self.c.bind("<ButtonPress-1>", self._press)
        self.c.bind("<B1-Motion>", self._drag)
        self.c.bind("<ButtonRelease-1>", lambda e: on_click() if not self._moved else None)
        self._moved = False
        self.t0 = time.monotonic()
        self._tick()

    # — басқа ағындардан қауіпсіз шақыру —
    def set_state(self, s: str) -> None:
        self.events.put(("state", s))

    def show(self, text: str, seconds: float = 6) -> None:
        self.events.put(("caption", (text, seconds)))

    def quit(self) -> None:
        self.events.put(("quit", None))

    def run(self) -> None:
        self.root.mainloop()

    def _press(self, e):
        self._moved = False
        self._start = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _drag(self, e):
        sx, sy, wx, wy = self._start
        if abs(e.x_root - sx) + abs(e.y_root - sy) > 4:
            self._moved = True
            self.root.geometry(f"+{wx + e.x_root - sx}+{wy + e.y_root - sy}")

    def _tick(self) -> None:
        while not self.events.empty():
            kind, v = self.events.get_nowait()
            if kind == "state":
                self.state = v
            elif kind == "caption":
                self.caption, self.caption_until = v[0], time.monotonic() + v[1]
            elif kind == "quit":
                self.root.destroy()
                return
        self._draw()
        self.root.after(33, self._tick)

    def _draw(self) -> None:
        c, cx, cy, r = self.c, self.cx, self.cy, self.size / 2 - 6
        t = time.monotonic() - self.t0
        col = COLORS.get(self.state, COLORS["idle"])
        c.delete("all")
        pulse = 0.0
        if self.state == "listening":
            pulse = min(1.0, self.level()) * 0.12 + 0.04 * math.sin(t * 6)
        elif self.state == "speaking":
            pulse = 0.06 + 0.05 * abs(math.sin(t * 9)) * abs(math.sin(t * 3.3))
        rr = r * (1 + pulse)
        # сыртқы айналатын сегменттер
        speed = {"thinking": 220, "working": 300, "listening": 90, "speaking": 60}.get(self.state, 25)
        for i in range(6):
            start = (t * speed + i * 60) % 360
            c.create_arc(cx - rr, cy - rr, cx + rr, cy + rr, start=start, extent=38, style="arc", outline=col, width=4)
        # ішкі айналмалы жіңішке шеңбер
        r2 = rr * 0.78
        for i in range(3):
            start = (-t * speed * 0.7 + i * 120) % 360
            c.create_arc(cx - r2, cy - r2, cx + r2, cy + r2, start=start, extent=80, style="arc", outline=col, width=2)
        # ортасы (реактор)
        r3 = rr * 0.42
        c.create_oval(cx - r3, cy - r3, cx + r3, cy + r3, outline=col, width=3)
        glow = rr * (0.22 + (0.05 * math.sin(t * 2) if self.state == "idle" else 0.08 * math.sin(t * 8)))
        c.create_oval(cx - glow, cy - glow, cx + glow, cy + glow, fill=col, outline="")
        if self.state == "speaking":
            for k in range(-4, 5):
                hgt = (6 + 14 * abs(math.sin(t * 10 + k))) * (1 - abs(k) / 6)
                c.create_line(cx + k * 6, cy + r3 + 10 - hgt / 2, cx + k * 6, cy + r3 + 10 + hgt / 2, fill=col, width=2)
        if self.caption and time.monotonic() < self.caption_until:
            text = self.caption if len(self.caption) <= 60 else self.caption[:57] + "…"
            c.create_text(cx + 1, self.size + 21, text=text, fill="#000000", font=("Segoe UI", 9), width=self.w - 10)
            c.create_text(cx, self.size + 20, text=text, fill="#dff8ff", font=("Segoe UI", 9), width=self.w - 10)
