"""以錄影驗證計量條偵測：輸出每幀的金色區與箭頭位置，並繪製標記圖。

用法：python test_gauge.py <錄製資料夾> <起始幀> <結束幀>
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image, ImageDraw

from autodrink import gauge as G


def main():
    folder, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))[a:b]
    W, H = 120, 380
    sheet = Image.new("RGB", (W * len(files), H + 14), "white")
    dr = ImageDraw.Draw(sheet)
    for i, f in enumerate(files):
        im = Image.open(os.path.join(folder, f)).convert("RGB")
        arr = np.asarray(im)
        vis = G.bar_visible(arr)
        z = G.find_zone(arr) if vis else None
        ay, sc = G.find_arrow(arr) if vis else (None, 0)
        state = ""
        if z and ay is not None and sc > 0.5:
            state = "CENTER" if z[2] <= ay <= z[3] else ("GOLD" if z[0] <= ay <= z[1] else "")
        print(f"{f[:6]} t={int(f[7:14])/1000:7.2f} vis={vis} zone={z and tuple(int(v) for v in z)} "
              f"arrow={ay} score={sc:.2f} {state}")
        crop = im.crop((790, 170, 910, 550)).copy()
        d = ImageDraw.Draw(crop)
        if z:
            d.rectangle((60, z[0] - 170, 75, z[1] - 170), outline=(0, 255, 0))
            d.rectangle((60, z[2] - 170, 75, z[3] - 170), outline=(255, 0, 0))
        if ay is not None and sc > 0.5:
            d.line((10, ay - 170, 55, ay - 170), fill=(0, 255, 255), width=2)
        sheet.paste(crop, (i * W, 14))
        dr.text((i * W + 2, 1), f[:6] + " " + state[:1], fill="black")
    out = os.path.join(folder, "_key", f"gauge_test_{a}.jpg")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sheet.save(out)
    print(out)


if __name__ == "__main__":
    main()
