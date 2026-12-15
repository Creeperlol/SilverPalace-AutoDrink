"""白銀之城 咖啡工坊 自動調製 — 控制面板。

需以系統管理員身分執行（start.bat 會自動提權）。
F8：開始／停止。
"""
import json
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

from pynput import keyboard

from autodrink import config as C
from autodrink.bot import FROTH_MODES, REWARD_MODES, Bot, Settings
from autodrink.screen import Screen, is_admin

ROOT = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(ROOT, "settings.json")


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


class App:
    def __init__(self, root):
        self.root = root
        root.title("咖啡工坊 自動調製")
        root.attributes("-topmost", True)
        root.resizable(False, False)
        s = load_settings()

        self.res = tk.StringVar(value=s.get("resolution", C.DEFAULT_RESOLUTION))
        self.retries = tk.IntVar(value=s.get("retries", 0))
        self.reward = tk.StringVar(value=REWARD_MODES.get(s.get("reward_mode", "auto"), "自動領取"))
        self.froth = tk.StringVar(value=FROTH_MODES.get(s.get("froth_mode", "spam"), "連打"))
        self.latency = tk.IntVar(value=s.get("latency_ms", 60))
        self.debug = tk.BooleanVar(value=s.get("debug", False))

        f = ttk.Frame(root, padding=10)
        f.grid()
        rows = [
            ("解析度", ttk.Combobox(f, textvariable=self.res, values=list(C.RESOLUTIONS), state="readonly",
                                  width=12)),
            ("重新挑戰次數", ttk.Spinbox(f, from_=0, to=99, textvariable=self.retries, width=6)),
            ("營業獎勵", ttk.Combobox(f, textvariable=self.reward, values=list(REWARD_MODES.values()),
                                   state="readonly", width=12)),
            ("牛奶打發", ttk.Combobox(f, textvariable=self.froth, values=list(FROTH_MODES.values()),
                                   state="readonly", width=12)),
            ("精準模式延遲補償 (ms)", ttk.Spinbox(f, from_=0, to=300, increment=10, textvariable=self.latency,
                                           width=6)),
        ]
        for i, (label, w) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w")
            w.grid(row=i, column=1, sticky="w")
        n = len(rows)
        ttk.Checkbutton(f, text="除錯截圖（存至 logs/）", variable=self.debug).grid(
            row=n, column=0, columnspan=2, sticky="w")

        self.btn = ttk.Button(f, text="開始 (F8)", command=self.toggle)
        self.btn.grid(row=n + 1, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        self.status = ttk.Label(f, text="" if is_admin() else "⚠ 未以系統管理員身分執行，點擊可能無效",
                                foreground="#b00")
        self.status.grid(row=n + 2, column=0, columnspan=2, sticky="w")

        self.text = tk.Text(f, width=52, height=16, state="disabled", font=("Consolas", 9))
        self.text.grid(row=n + 3, column=0, columnspan=2, pady=(4, 0))

        self.q = queue.Queue()
        self.bot = None
        self.thread = None
        self.root.after(100, self._drain)
        self.hotkey = keyboard.GlobalHotKeys({"<f8>": lambda: self.root.after(0, self.toggle)})
        self.hotkey.start()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def log(self, msg):
        import time
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        self.q.put(line)
        try:
            os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
            with open(os.path.join(ROOT, "logs", "run.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def _drain(self):
        while not self.q.empty():
            msg = self.q.get()
            self.text.configure(state="normal")
            self.text.insert("end", msg + "\n")
            self.text.see("end")
            self.text.configure(state="disabled")
        if self.thread is not None and not self.thread.is_alive():
            self.thread = None
            self.btn.configure(text="開始 (F8)")
        self.root.after(100, self._drain)

    @staticmethod
    def _key(table, label):
        return next((k for k, v in table.items() if v == label), next(iter(table)))

    def save(self):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"resolution": self.res.get(), "retries": self.retries.get(),
                       "reward_mode": self._key(REWARD_MODES, self.reward.get()),
                       "froth_mode": self._key(FROTH_MODES, self.froth.get()),
                       "latency_ms": self.latency.get(), "debug": self.debug.get()}, f,
                      ensure_ascii=False, indent=2)

    def toggle(self):
        if self.thread is not None:
            self.bot.stop_event.set()
            self.btn.configure(text="停止中…")
            return
        self.save()
        w, h = C.RESOLUTIONS[self.res.get()]
        cfg = Settings(retries=self.retries.get(),
                       reward_mode=self._key(REWARD_MODES, self.reward.get()),
                       froth_mode=self._key(FROTH_MODES, self.froth.get()),
                       latency_ms=self.latency.get(), debug=self.debug.get())
        self.bot = Bot(Screen(w, h), cfg, log=self.log)
        self.thread = threading.Thread(target=self.bot.run, daemon=True)
        self.thread.start()
        self.btn.configure(text="停止 (F8)")

    def close(self):
        if self.bot:
            self.bot.stop_event.set()
        self.hotkey.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
