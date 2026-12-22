"""白銀之城 咖啡工坊 自動調製 — 控制面板。

需以系統管理員身分執行（直接執行或透過 start.bat 皆會自動提權）。
F8：開始／停止。
"""
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

from pynput import keyboard

from . import config as C
from .bot import FROTH_MODES, REWARD_MODES, SCORE_MODES, Bot, Settings
from .paths import LOGS_DIR, ROOT_DIR, SETTINGS_FILE
from .screen import Screen, is_admin


def request_admin(script_path=None, module=None):
    """若目前非系統管理員身分，透過 UAC 要求提權並重啟自身。回傳 True 表示已啟動提權行程。"""
    if sys.platform != "win32" or is_admin() or "--no-elevate" in sys.argv:
        return False
    if getattr(sys, "frozen", False):
        args = [*sys.argv[1:], "--no-elevate"]
    elif module:
        args = ["-m", module, *sys.argv[1:], "--no-elevate"]
    else:
        target = os.path.abspath(script_path or __file__)
        args = [target, *sys.argv[1:], "--no-elevate"]
    params = subprocess.list2cmdline(args)
    shell32 = ctypes.windll.shell32
    shell32.ShellExecuteW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_int,
    ]
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    try:
        res = shell32.ShellExecuteW(None, "runas", sys.executable, params, str(ROOT_DIR), 1)
    except Exception:
        return False
    return (res or 0) > 32


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


MAX_LOG_LINES = 500


def _safe_int(var, default, lo, hi):
    try:
        val = int(var.get())
    except (tk.TclError, ValueError, TypeError):
        val = default
    return max(lo, min(hi, val))


class App:
    def __init__(self, root):
        self.root = root
        root.title("咖啡工坊 自動調製")
        root.attributes("-topmost", True)
        root.resizable(True, True)
        root.minsize(220, 90)
        s = load_settings()
        if isinstance(s.get("geometry"), str) and s["geometry"]:
            try:
                root.geometry(s["geometry"])
            except tk.TclError:
                pass

        saved_res = s.get("resolution", C.DEFAULT_RESOLUTION)
        if saved_res not in C.RESOLUTIONS:
            saved_res = C.DEFAULT_RESOLUTION
        self.res = tk.StringVar(value=saved_res)
        self.retries = tk.IntVar(value=s.get("retries", 0))
        self.score_mode = tk.StringVar(value=SCORE_MODES.get(s.get("score_mode", "target"), "到目標分數停止"))
        self.target = tk.IntVar(value=s.get("target_score", 15000))
        self.reward = tk.StringVar(value=REWARD_MODES.get(s.get("reward_mode", "auto"), "自動領取"))
        self.froth = tk.StringVar(value=FROTH_MODES.get(s.get("froth_mode", "spam"), "連打"))
        self.latency = tk.IntVar(value=s.get("latency_ms", 60))
        self.debug = tk.BooleanVar(value=bool(s.get("debug", False)))

        outer = ttk.Frame(root, padding=6)
        outer.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=0)

        self.btn = ttk.Button(outer, text="開始 (F8)", command=self.toggle)
        self.btn.grid(row=0, column=0, sticky="ew")
        self.collapsed = tk.BooleanVar(value=s.get("collapsed", False))
        self.fold_btn = ttk.Button(outer, width=3, command=self.toggle_fold)
        self.fold_btn.grid(row=0, column=1, sticky="e", padx=(4, 0))

        f = self.settings_frame = ttk.Frame(outer, padding=(0, 6, 0, 0))
        score_cb = ttk.Combobox(f, textvariable=self.score_mode, values=list(SCORE_MODES.values()),
                                state="readonly", width=18)
        self.target_spin = ttk.Spinbox(f, from_=1000, to=100000, increment=1000, textvariable=self.target,
                                       width=8)
        rows = [
            ("解析度", ttk.Combobox(f, textvariable=self.res, values=list(C.RESOLUTIONS), state="readonly",
                                  width=12)),
            ("重新挑戰次數", ttk.Spinbox(f, from_=0, to=99, textvariable=self.retries, width=6)),
            ("分數模式", score_cb),
            ("目標分數", self.target_spin),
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
        if not is_admin():
            ttk.Label(f, text="⚠ 未以系統管理員身分執行，點擊可能無效", foreground="#b00").grid(
                row=n + 1, column=0, columnspan=2, sticky="w")

        log_frame = ttk.Frame(outer)
        log_frame.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(6, 0))
        outer.rowconfigure(2, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.text = tk.Text(log_frame, width=40, height=8, state="disabled", font=("Consolas", 9), wrap="none")
        self.text.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(log_frame, orient="vertical", command=self.text.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.text.configure(yscrollcommand=sb.set)
        score_cb.bind("<<ComboboxSelected>>", lambda _e: self._sync_target_state())
        self._sync_target_state()
        self._apply_fold()

        self.q = queue.Queue()
        self.bot = None
        self.thread = None
        self._closing = False
        self._log_dir_ready = False
        self._drain_job = self.root.after(100, self._drain)
        self.hotkey = None
        try:
            self.hotkey = keyboard.GlobalHotKeys({"<f8>": self._on_hotkey})
            self.hotkey.start()
        except Exception as e:
            self.log(f"全域熱鍵 F8 註冊失敗：{e}")
        root.protocol("WM_DELETE_WINDOW", self.close)

    def _on_hotkey(self):
        if not self._closing:
            try:
                self.root.after(0, self.toggle)
            except tk.TclError:
                pass

    def log(self, msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        self.q.put(line)
        try:
            if not self._log_dir_ready:
                LOGS_DIR.mkdir(parents=True, exist_ok=True)
                self._log_dir_ready = True
            with open(LOGS_DIR / "run.log", "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            self._log_dir_ready = False

    def _drain(self):
        if self._closing:
            return
        lines = []
        while not self.q.empty():
            lines.append(self.q.get())
        if lines:
            self.text.configure(state="normal")
            self.text.insert("end", "\n".join(lines) + "\n")
            extra = int(self.text.index("end-1c").split(".")[0]) - MAX_LOG_LINES
            if extra > 0:
                self.text.delete("1.0", f"{extra + 1}.0")
            self.text.see("end")
            self.text.configure(state="disabled")
        if self.thread is not None and not self.thread.is_alive():
            self.thread = None
            self.btn.configure(text="開始 (F8)")
        self._drain_job = self.root.after(100, self._drain)

    def _apply_fold(self):
        if self.collapsed.get():
            self.settings_frame.grid_remove()
            self.fold_btn.configure(text="▼")
        else:
            self.settings_frame.grid(row=1, column=0, columnspan=2, sticky="ew")
            self.fold_btn.configure(text="▲")

    def toggle_fold(self):
        """收合／展開設定區，只留開始鈕與紀錄。"""
        self.collapsed.set(not self.collapsed.get())
        self._apply_fold()

    def _sync_target_state(self):
        mode = self._key(SCORE_MODES, self.score_mode.get())
        self.target_spin.configure(state="normal" if mode == "target" else "disabled")

    @staticmethod
    def _key(table, label):
        return next((k for k, v in table.items() if v == label), next(iter(table)))

    def _collect_settings(self):
        res = self.res.get()
        if res not in C.RESOLUTIONS:
            res = C.DEFAULT_RESOLUTION
            self.res.set(res)
        retries = _safe_int(self.retries, 0, 0, 99)
        target = _safe_int(self.target, 15000, 1000, 100000)
        latency = _safe_int(self.latency, 60, 0, 300)
        self.retries.set(retries)
        self.target.set(target)
        self.latency.set(latency)
        return {
            "resolution": res,
            "retries": retries,
            "score_mode": self._key(SCORE_MODES, self.score_mode.get()),
            "target_score": target,
            "reward_mode": self._key(REWARD_MODES, self.reward.get()),
            "froth_mode": self._key(FROTH_MODES, self.froth.get()),
            "latency_ms": latency,
            "debug": bool(self.debug.get()),
            "collapsed": bool(self.collapsed.get()),
            "geometry": self.root.geometry(),
        }

    def save(self, data=None):
        payload = data if data is not None else self._collect_settings()
        tmp = SETTINGS_FILE.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_FILE)

    def _run_bot(self, bot):
        try:
            bot.run()
        except Exception as e:
            self.log(f"執行發生錯誤：{e}")

    def toggle(self):
        if self._closing:
            return
        if self.thread is not None:
            self.bot.stop_event.set()
            self.btn.configure(text="停止中…")
            return
        data = self._collect_settings()
        try:
            self.save(data)
        except Exception as e:
            self.log(f"儲存設定失敗：{e}")
        w, h = C.RESOLUTIONS[data["resolution"]]
        cfg = Settings(retries=data["retries"],
                       score_mode=data["score_mode"],
                       target_score=data["target_score"],
                       reward_mode=data["reward_mode"],
                       froth_mode=data["froth_mode"],
                       latency_ms=data["latency_ms"], debug=data["debug"])
        self.bot = Bot(Screen(w, h), cfg, log=self.log)
        self.thread = threading.Thread(target=self._run_bot, args=(self.bot,), daemon=True)
        self.thread.start()
        self.btn.configure(text="停止 (F8)")

    def close(self):
        if self._closing:
            return
        self._closing = True
        if self.bot:
            self.bot.stop_event.set()
        if self._drain_job is not None:
            try:
                self.root.after_cancel(self._drain_job)
            except tk.TclError:
                pass
            self._drain_job = None
        try:
            self.save()  # 記住視窗大小、位置與收合狀態
        except Exception:
            pass
        if self.hotkey is not None:
            try:
                self.hotkey.stop()
            except Exception:
                pass
        self.root.destroy()


def main(script_path=None, module=None):
    """啟動控制面板（必要時自動透過 UAC 提權重啟）。"""
    if script_path is None and module is None:
        module = "autodrink"
    if request_admin(script_path=script_path, module=module):
        sys.exit(0)
    root = tk.Tk()
    App(root)
    root.mainloop()
