"""影像辨識：訂單品項、目前步驟、計量條。輸入皆為 1280x720 的 PIL RGB 影像。"""
import numpy as np
from PIL import Image

from . import config as C
from .paths import SCREENS_DIR, TEMPLATES_DIR

FEAT = 20
INNER = 0.70  # 只取格子中心比例，避開半透明背景


def _feat(im):
    w, h = im.size
    m = (1 - INNER) / 2
    if im.mode != "RGB":
        im = im.convert("RGB")
    im = im.crop((int(w * m), int(h * m), int(w * (1 - m)), int(h * (1 - m))))
    return np.asarray(im.resize((FEAT, FEAT)), dtype=np.float32)


def _load_templates():
    out = []
    for p in sorted(TEMPLATES_DIR.iterdir()):
        if p.suffix == ".png":
            key = p.stem.split("__")[0]
            out.append((key, _feat(Image.open(p))))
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


_AMBER_UNKNOWN = "__amber_unknown__"


def _classify_slot_raw(crop):
    """回傳 (品項 key / _AMBER_UNKNOWN / None, 距離)。"""
    v = _feat(crop)
    if v.std() < 18:
        return None, 999.0
    scored = sorted(((float(np.abs(t - v).mean()), k) for k, t in TEMPLATES))
    best_d, best_k = scored[0]
    if best_k in AMBER and best_d <= MATCH_MAX:
        kind = _amber_kind(crop)
        return (kind if kind is not None else _AMBER_UNKNOWN), best_d
    second = next((d for d, k in scored[1:] if k != best_k), 999.0)
    if best_d > MATCH_MAX or second - best_d < MATCH_MARGIN:
        return None, best_d
    return best_k, best_d


def classify_slot(crop):
    """回傳 (品項 key 或 None, 距離)。"""
    k, d = _classify_slot_raw(crop)
    return (None if k == _AMBER_UNKNOWN else k), d


def _small(im, size):
    if im.mode != "RGB":
        im = im.convert("RGB")
    return np.asarray(im.resize(size), dtype=np.float32)


_SCREENS = {
    name: (_small(Image.open(SCREENS_DIR / f), size), box, thr)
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


def detect_panel(title_img):
    """僅比對 PANEL_TITLE_BOX 小圖，回傳 'step1' / 'step2' / None。"""
    best_name, best_score = None, 1e9
    for name in ("step1", "step2"):
        t, _, thr = _SCREENS[name]
        s = float(np.abs(_small(title_img, t.shape[1::-1]) - t).mean())
        if s < thr and s < best_score:
            best_name, best_score = name, s
    return best_name


_BEANS = [(k, t) for k, t in TEMPLATES if k.startswith("bean")]
_TEMPLATES_ARR = np.stack([t for _, t in TEMPLATES]) if TEMPLATES else np.empty((0, FEAT, FEAT, 3), dtype=np.float32)
_BEANS_ARR = np.stack([t for _, t in _BEANS]) if _BEANS else np.empty((0, FEAT, FEAT, 3), dtype=np.float32)
SEARCH_DY = range(-16, 11, 2)   # 訂單卡位置會隨訂單數量上下偏移
SEARCH_DY_NEXT = range(84, 124, 2)  # 第二張（下一筆）訂單卡
SEARCH_DX = range(-6, 7, 2)


BEAN_RELAXED_MAX = 24.0  # 已定位後，咖啡豆格可容許較大差距（例如被 Discord 覆蓋層部分遮住）
BEAN_RELAXED_MARGIN = 3.0


def _slot_dist(img, slot, dx, dy, temps_arr):
    if len(temps_arr) == 0:
        return 1e9
    r = C.ORDER_SLOT_R
    x, y = C.ORDER_SLOTS_X[slot] + dx, C.ORDER_SLOT_Y + dy
    v = _feat(img.crop((x - r, y - r, x + r, y + r)))
    if v.std() < 18:
        return 1e9
    return float(np.abs(temps_arr - v).mean(axis=(1, 2, 3)).min())


def _locate_card(img, dy_range=SEARCH_DY):
    """搜尋訂單卡偏移，回傳 (dx, dy) 或 None。
    以第一格（咖啡豆）或第二格（任一品項）定位，取較吻合者，
    避免單一格被遮擋時整張卡無法辨識。"""
    best = (1e9, None, None, None)
    for slot, temps_arr in ((0, _BEANS_ARR), (1, _TEMPLATES_ARR)):
        for dy in dy_range:
            for dx in SEARCH_DX:
                d = _slot_dist(img, slot, dx, dy, temps_arr)
                if d < best[0]:
                    best = (d, (dx, dy), slot, temps_arr)
    if best[1] is None or best[0] > MATCH_MAX:
        return None
    _, (bdx, bdy), slot, temps_arr = best
    for dy in range(bdy - 1, bdy + 2):  # 以 1px 精修
        for dx in range(bdx - 1, bdx + 2):
            d = _slot_dist(img, slot, dx, dy, temps_arr)
            if d < best[0]:
                best = (d, (dx, dy), slot, temps_arr)
    return best[1]


def _classify_bean(crop):
    """已知此格必為咖啡豆時，僅在三種豆之間比較。"""
    v = _feat(crop)
    if v.std() < 18:
        return None
    best = {}
    for k, t in _BEANS:
        d = float(np.abs(t - v).mean())
        best[k] = min(d, best.get(k, 1e9))
    ranked = sorted(best.items(), key=lambda kv: kv[1])
    (k1, d1), (_, d2) = ranked[0], ranked[1]
    if d1 > BEAN_RELAXED_MAX or d2 - d1 < BEAN_RELAXED_MARGIN:
        return None
    return k1


def read_order(img, nxt=False):
    """讀取左上訂單（nxt=True 時讀第二張），回傳品項 key 清單；無法辨識則回傳 None。"""
    off = _locate_card(img, SEARCH_DY_NEXT if nxt else SEARCH_DY)
    if off is None:
        return None
    dx, dy = off
    items = []
    r = C.ORDER_SLOT_R
    for i, x in enumerate(C.ORDER_SLOTS_X):
        cx, cy = x + dx, C.ORDER_SLOT_Y + dy
        crop = img.crop((cx - r, cy - r, cx + r, cy + r))
        if i == 0:
            k, _ = _classify_slot_raw(crop)
            if k == _AMBER_UNKNOWN:
                return None
            if k is None or not k.startswith("bean"):
                k = _classify_bean(crop)
        else:
            k, _ = _classify_slot_raw(crop)
            if k == _AMBER_UNKNOWN:
                # 確認為糖漿瓶但色相樣本不足，放棄整張卡避免截斷訂單
                return None
        if k is None:
            break
        items.append(k)
    if not items or not items[0].startswith("bean"):
        return None
    return items
