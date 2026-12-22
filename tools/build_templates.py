"""從已知答案的錄影幀建立訂單圖示模板。

用法：python build_templates.py <錄製資料夾>
輸出：assets/templates/<品項>__<幀>.png（同品項可有多張）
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

from autodrink import config as C  # noqa: E402
from autodrink.paths import TEMPLATES_DIR  # noqa: E402

# 幀編號 -> 訂單品項（人工確認）
TRUTH = {
    "f00085": ["bean_wine", "syrup_vanilla"],
    "f00117": ["bean_wine", "ice"],
    "f00138": ["bean_fruit", "ice"],
    "f00183": ["bean_wood", "water"],
    "f00262": ["bean_wood", "cup_l", "water"],
    "f00333": ["bean_fruit", "ice", "syrup_caramel"],
    "f00444": ["bean_wood", "cup_m", "milk"],
    "f00492": ["bean_wood", "cup_l", "syrup_caramel", "snow"],
    "f00549": ["bean_wood", "cup_m", "syrup_vanilla", "snow"],
    "f00653": ["bean_wine", "cup_l", "syrup_caramel", "snow"],
    "f00853": ["bean_fruit", "cup_s", "syrup_hazelnut", "snow"],
    "f00151": ["bean_fruit", "syrup_hazelnut"],
    "f00211": ["bean_wine", "cup_s"],
    "f00368": ["bean_wine", "ice", "syrup_hazelnut"],
    "f00165": ["bean_wine", "syrup_vanilla"],
}

# 不納入模板、僅供驗證的幀
HOLDOUT = {
    "f00196": ["bean_fruit", "syrup_hazelnut"],
    "f00242": ["bean_fruit", "syrup_caramel"],
    "f00288": ["bean_fruit", "cup_s", "milk"],
    "f00308": ["bean_fruit", "cup_m", "ice"],
    "f00328": ["bean_fruit", "ice", "syrup_caramel"],
    "f00347": ["bean_wine", "water", "syrup_caramel"],
    "f00389": ["bean_wood", "milk", "syrup_vanilla"],
    "f00413": ["bean_wood", "cup_m", "milk"],
    "f00588": ["bean_fruit", "ice", "syrup_caramel"],
    "f00796": ["bean_wine", "water", "syrup_caramel"],
    "f00867": ["bean_fruit", "cup_s", "syrup_hazelnut", "snow"],
}


def main():
    folder = sys.argv[1]
    names = {f[:6]: f for f in os.listdir(folder) if f.endswith(".jpg")}
    shutil.rmtree(TEMPLATES_DIR, ignore_errors=True)
    TEMPLATES_DIR.mkdir(parents=True)
    r = C.ORDER_SLOT_R
    for fid, items in TRUTH.items():
        im = Image.open(os.path.join(folder, names[fid])).convert("RGB")
        for x, key in zip(C.ORDER_SLOTS_X, items):
            im.crop((x - r, C.ORDER_SLOT_Y - r, x + r, C.ORDER_SLOT_Y + r)).save(
                TEMPLATES_DIR / f"{key}__{fid}.png")
    print(len(os.listdir(TEMPLATES_DIR)), "templates")

    from autodrink import vision
    importlib.reload(vision)
    ok = 0
    for fid, items in HOLDOUT.items():
        im = Image.open(os.path.join(folder, names[fid])).convert("RGB")
        got = vision.read_order(im)
        hit = got == items
        ok += hit
        if not hit:
            print(f"  MISS {fid}: want {items} got {got}")
    print(f"holdout {ok}/{len(HOLDOUT)}")


if __name__ == "__main__":
    main()
