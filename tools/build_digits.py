"""從已知分數的錄影幀建立分數數字模板，並以整段錄影檢查辨識結果是否單調遞增。

用法：python build_digits.py <錄製資料夾>
輸出：assets/digits/<數字>__<幀>_<位>.png
"""
import importlib
import os
import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autodrink import score as S  # noqa: E402
from autodrink.paths import DIGITS_DIR  # noqa: E402

# 幀編號 -> 畫面上的分數（人工確認）
TRUTH = {
    "f00117": 120, "f00136": 240, "f00151": 372, "f00165": 516, "f00181": 672,
    "f00196": 840, "f00215": 1020, "f00444": 3269, "f00462": 3539,
}
HOLDOUT = {"f00085": 0, "f00104": 120, "f00486": 3809}


def main():
    folder = sys.argv[1]
    names = {f[:6]: f for f in os.listdir(folder) if f.endswith(".jpg")}
    shutil.rmtree(DIGITS_DIR, ignore_errors=True)
    DIGITS_DIR.mkdir(parents=True)
    for fid, val in TRUTH.items():
        im = Image.open(os.path.join(folder, names[fid])).convert("L")
        for k, ch in enumerate(reversed(str(val))):
            im.crop(S.slot_box(k)).save(DIGITS_DIR / f"{ch}__{fid}_{k}.png")
    digit_files = os.listdir(DIGITS_DIR)
    print(len(digit_files), "digit templates:", sorted({f[0] for f in digit_files}))

    importlib.reload(S)
    for fid, val in HOLDOUT.items():
        got = S.read_score(Image.open(os.path.join(folder, names[fid])).convert("RGB"))
        print(f"holdout {fid}: want {val} got {got}")

    files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
    seq = []
    for f in files:
        v = S.read_score(Image.open(os.path.join(folder, f)).convert("RGB"))
        if v is not None and (not seq or seq[-1][1] != v):
            seq.append((f[:6], v))
    drops = [(a, b) for a, b in zip(seq, seq[1:]) if b[1] < a[1]]
    print("distinct readings:", " ".join(f"{fid}:{v}" for fid, v in seq))
    print("decreases (suspect misreads):", drops)


if __name__ == "__main__":
    main()
