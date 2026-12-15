"""從已知分數的錄影幀建立分數數字模板，並以整段錄影檢查辨識結果是否單調遞增。

用法：python build_digits.py <錄製資料夾>
輸出：assets/digits/<數字>__<幀>_<位>.png
"""
import os
import shutil
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 幀編號 -> 畫面上的分數（人工確認）
TRUTH = {
    "f00117": 120, "f00136": 240, "f00151": 372, "f00165": 516, "f00181": 672,
    "f00196": 840, "f00215": 1020, "f00444": 3269, "f00462": 3539,
}
HOLDOUT = {"f00085": 0, "f00104": 120, "f00486": 3809}


def main():
    folder = sys.argv[1]
    names = {f[:6]: f for f in os.listdir(folder) if f.endswith(".jpg")}
    out = os.path.join(ROOT, "assets", "digits")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    from autodrink import score as S
    for fid, val in TRUTH.items():
        im = Image.open(os.path.join(folder, names[fid])).convert("L")
        for k, ch in enumerate(reversed(str(val))):
            im.crop(S.slot_box(k)).save(os.path.join(out, f"{ch}__{fid}_{k}.png"))
    print(len(os.listdir(out)), "digit templates:", sorted({f[0] for f in os.listdir(out)}))

    import importlib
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
