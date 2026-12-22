"""以錄影重播模擬牛奶打發：依幀時間戳餵給 Bot.do_gauge，列出按鍵時機。

用法：python sim_gauge.py <錄製資料夾> <起始幀> <結束幀>
注意：錄影僅約 7fps，按下後的畫面為玩家實際操作結果，僅能檢查判斷時機。
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image

import autodrink.bot as B
from autodrink.bot import Bot, Settings


class FakeScreen:
    def __init__(self, frames):
        self.frames = frames  # [(t, array)]
        self.i = 0
        self.presses = []

    def now(self):
        return self.frames[min(self.i, len(self.frames) - 1)][0]

    def region_array(self, box):
        a = self.frames[min(self.i, len(self.frames) - 1)][1]
        self.i += 1
        if self.i > len(self.frames) + 20:
            raise SystemExit
        return a

    def space(self, hold=0.03):
        self.presses.append(self.now())


def main():
    folder, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))[a:b]
    frames = [(int(f[7:14]) / 1000, np.asarray(Image.open(os.path.join(folder, f)).convert("RGB")))
              for f in files]
    scr = FakeScreen(frames)
    orig_monotonic = B.time.monotonic
    B.time.monotonic = scr.now  # 以幀時間取代單調時鐘
    try:
        bot = Bot(scr, Settings(froth_mode=sys.argv[4] if len(sys.argv) > 4 else "spam"), log=print)
        bot.order = ["snow"]
        bot.do_gauge()
    finally:
        B.time.monotonic = orig_monotonic


if __name__ == "__main__":
    main()
