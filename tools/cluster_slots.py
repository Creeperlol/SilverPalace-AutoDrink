"""裁切錄影中訂單卡的品項格並自動分群，用於建立圖示模板。

用法：python cluster_slots.py <錄製資料夾>
輸出：<資料夾>/_slots/c<群號>_<數量>.png 與 overview.jpg
座標以 1280x720 為準。
"""
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autodrink import config as C  # noqa: E402

SLOT_X = C.ORDER_SLOTS_X
SLOT_Y = C.ORDER_SLOT_Y
R = C.ORDER_SLOT_R


def feat(im):
    a = np.asarray(im.resize((16, 16)), dtype=np.float32)
    return a


def main():
    folder = sys.argv[1]
    files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
    out = os.path.join(folder, "_slots")
    os.makedirs(out, exist_ok=True)

    clusters = []  # [sum_feat, count, sample_img, first_name]
    for f in files:
        im = Image.open(os.path.join(folder, f)).convert("RGB")
        for x in SLOT_X:
            c = im.crop((x - R, SLOT_Y - R, x + R, SLOT_Y + R))
            v = feat(c)
            if v.std() < 18:  # 空格或模糊
                continue
            best, bd = None, 1e9
            for cl in clusters:
                d = np.abs(cl[0] / cl[1] - v).mean()
                if d < bd:
                    best, bd = cl, d
            if best is not None and bd < 16:
                best[0] += v
                best[1] += 1
            else:
                clusters.append([v.copy(), 1, c, f])

    clusters.sort(key=lambda c: -c[1])
    keep = [c for c in clusters if c[1] >= 8]
    cols = 10
    rows = (len(keep) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 110, rows * 125), "white")
    dr = ImageDraw.Draw(sheet)
    for i, c in enumerate(keep):
        c[2].save(os.path.join(out, f"c{i:02d}_{c[1]}.png"))
        x, y = (i % cols) * 110, (i // cols) * 125
        sheet.paste(c[2].resize((104, 104)), (x + 3, y + 18))
        dr.text((x + 3, y + 3), f"c{i:02d} n={c[1]}", fill="black")
    sheet.save(os.path.join(out, "overview.jpg"))
    print(f"{len(clusters)} clusters, {len(keep)} kept (n>=8)")


if __name__ == "__main__":
    main()
