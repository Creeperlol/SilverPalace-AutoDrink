"""以錄影驗證訂單辨識：列出辨識結果改變的時間點。

用法：python test_orders.py <錄製資料夾>
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image

from autodrink import config as C
from autodrink.vision import read_order


def main():
    folder = sys.argv[1]
    files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
    prev = "init"
    for f in files:
        im = Image.open(os.path.join(folder, f)).convert("RGB")
        o = read_order(im)
        s = " + ".join(C.LABELS[k] for k in o) if o else "-"
        if s != prev:
            print(f"{f[:6]}  {s}")
            prev = s


if __name__ == "__main__":
    main()
