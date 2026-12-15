"""影像辨識：訂單品項、目前步驟、計量條。輸入皆為 1280x720 的 PIL RGB 影像。"""
import os

import numpy as np
from PIL import Image

from . import config as C

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
FEAT = 20
INNER = 0.70  # 只取格子中心比例，避開半透明背景


def _feat(im):
    w, h = im.size
    m = (1 - INNER) / 2
    im = im.convert("RGB").crop((int(w * m), int(h * m), int(w * (1 - m)), int(h * (1 - m))))
    return np.asarray(im.resize((FEAT, FEAT)), dtype=np.float32)


def _load_templates():
    tdir = os.path.join(ASSETS, "templates")
    out = []
    for f in sorted(os.listdir(tdir)):
        if f.endswith(".png"):
            key = os.path.splitext(f)[0].split("__")[0]
            out.append((key, _feat(Image.open(os.path.join(tdir, f)))))
    return out


TEMPLATES = _load_templates()
MATCH_MAX = 14.0     # 最佳距離上限
MATCH_MARGIN = 4.0   # 與第二名（不同品項）的最小差距


AMBER = {"syrup_hazelnut", "syrup_caramel"}
AMBER_HUE_CUT = 20  # PIL HSV 色相（0~255）：焦糖約 12、榛果約 27


def _amber_kind(crop):
    """以液體色相區分榛果（黃）與焦糖（紅琥珀）。"""
    w, h = crop.size
    a = np.asarray(crop.convert("HSV").crop((w // 2 - 12, 11, w // 2 + 12, 46))).reshape(-1, 3)
    m = (a[:, 1] > 110) & (a[:, 2] > 90)
    if m.sum() < 40:
        return None
    return "syrup_hazelnut" if np.median(a[m, 0]) > AMBER_HUE_CUT else "syrup_caramel"


def classify_slot(crop):
    """回傳 (品項 key 或 None, 距離)。"""
    v = _feat(crop)
    if v.std() < 18:
        return None, 999.0
    scored = sorted(((float(np.abs(t - v).mean()), k) for k, t in TEMPLATES))
    best_d, best_k = scored[0]
    if best_k in AMBER and best_d <= MATCH_MAX:
        kind = _amber_kind(crop)
        return kind, best_d
    second = next((d for d, k in scored[1:] if k != best_k), 999.0)
    if best_d > MATCH_MAX or second - best_d < MATCH_MARGIN:
        return None, best_d
    return best_k, best_d


def _small(im, size):
    return np.asarray(im.convert("RGB").resize(size), dtype=np.float32)


_SCREENS = {
    name: (_small(Image.open(os.path.join(ASSETS, f)), size), box, thr)
    for name, f, box, size, thr in [
        ("step1", "panel_step1.png", C.PANEL_TITLE_BOX, (50, 12), 22.0),
        ("step2", "panel_step2.png", C.PANEL_TITLE_BOX, (50, 12), 22.0),
        ("result", "retry_btn.png", C.RETRY_BTN_BOX, (52, 10), 22.0),
        ("score", "continue_text.png", C.CONTINUE_TEXT_BOX, (44, 10), 13.0),
        ("reward", "claim_btn.png", C.CLAIM_BTN_BOX, (52, 10), 22.0),
    ]
}


def screen_scores(img):
    """各畫面模板的平均像素差（越小越像）。"""
    return {n: float(np.abs(_small(img.crop(box), t.shape[1::-1]) - t).mean())
            for n, (t, box, _) in _SCREENS.items()}


def detect_screen(img):
    """回傳 'step1' / 'step2' / 'score' / 'reward' / 'result' / None。"""
    sc = screen_scores(img)
    name = min(sc, key=sc.get)
    return name if sc[name] < _SCREENS[name][2] else None


_BEANS = [(k, t) for k, t in TEMPLATES if k.startswith("bean")]
SEARCH_DY = range(-16, 11, 2)   # 訂單卡位置會隨訂單數量上下偏移
SEARCH_DY_NEXT = range(84, 124, 2)  # 第二張（下一筆）訂單卡
SEARCH_DX = range(-6, 7, 2)


def _locate_card(img, dy_range=SEARCH_DY):
    """以第一格（咖啡豆）搜尋訂單卡偏移，回傳 (dx, dy) 或 None。"""
    r = C.ORDER_SLOT_R
    x, y = C.ORDER_SLOTS_X[0], C.ORDER_SLOT_Y
    best = (1e9, None)
    for dy in dy_range:
        for dx in SEARCH_DX:
            v = _feat(img.crop((x + dx - r, y + dy - r, x + dx + r, y + dy + r)))
            if v.std() < 18:
                continue
            d = min(float(np.abs(t - v).mean()) for _, t in _BEANS)
            if d < best[0]:
                best = (d, (dx, dy))
    if best[1] is None or best[0] > MATCH_MAX:
        return None
    # 以 1px 精修
    bdx, bdy = best[1]
    for dy in range(bdy - 1, bdy + 2):
        for dx in range(bdx - 1, bdx + 2):
            v = _feat(img.crop((x + dx - r, y + dy - r, x + dx + r, y + dy + r)))
            d = min(float(np.abs(t - v).mean()) for _, t in _BEANS)
            if d < best[0]:
                best = (d, (dx, dy))
    return best[1]


def read_order(img, nxt=False):
    """讀取左上訂單（nxt=True 時讀第二張），回傳品項 key 清單；無法辨識則回傳 None。"""
    off = _locate_card(img, SEARCH_DY_NEXT if nxt else SEARCH_DY)
    if off is None:
        return None
    dx, dy = off
    items = []
    r = C.ORDER_SLOT_R
    for x in C.ORDER_SLOTS_X:
        cx, cy = x + dx, C.ORDER_SLOT_Y + dy
        k, _ = classify_slot(img.crop((cx - r, cy - r, cx + r, cy + r)))
        if k is None:
            break
        items.append(k)
    if not items or not items[0].startswith("bean"):
        return None
    return items
