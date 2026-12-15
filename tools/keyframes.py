"""從錄製資料夾挑出畫面變化明顯的關鍵幀，並輸出縮圖總覽。

用法：python keyframes.py <錄製資料夾> [--thresh 6] [--cols 4]
輸出：<資料夾>/_key/ 內的關鍵幀與 sheet_XX.jpg
"""
import argparse
import os
import shutil

import numpy as np
from PIL import Image, ImageDraw


def small(path):
    return np.asarray(Image.open(path).convert("L").resize((160, 90)), dtype=np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--thresh", type=float, default=6)
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--per_sheet", type=int, default=16)
    args = ap.parse_args()

    files = sorted(f for f in os.listdir(args.folder) if f.endswith(".jpg"))
    out = os.path.join(args.folder, "_key")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)

    keys, diffs = [files[0]], []
    ref = small(os.path.join(args.folder, files[0]))
    for f in files[1:]:
        cur = small(os.path.join(args.folder, f))
        d = float(np.abs(cur - ref).mean())
        diffs.append(d)
        if d > args.thresh:
            keys.append(f)
            ref = cur
    if keys[-1] != files[-1]:
        keys.append(files[-1])

    for f in keys:
        shutil.copy(os.path.join(args.folder, f), out)

    tw, th = 480, 270
    for s in range(0, len(keys), args.per_sheet):
        chunk = keys[s:s + args.per_sheet]
        rows = (len(chunk) + args.cols - 1) // args.cols
        sheet = Image.new("RGB", (tw * args.cols, (th + 20) * rows), "white")
        dr = ImageDraw.Draw(sheet)
        for i, f in enumerate(chunk):
            im = Image.open(os.path.join(args.folder, f)).resize((tw, th))
            x, y = (i % args.cols) * tw, (i // args.cols) * (th + 20)
            sheet.paste(im, (x, y + 20))
            dr.text((x + 4, y + 4), f, fill="black")
        sheet.save(os.path.join(out, f"sheet_{s // args.per_sheet:02d}.jpg"), quality=85)

    print(f"{len(files)} frames -> {len(keys)} keyframes, {(len(keys) + args.per_sheet - 1) // args.per_sheet} sheets")


if __name__ == "__main__":
    main()
