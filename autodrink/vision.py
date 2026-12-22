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
_SLOT_UNKNOWN = "__slot_unknown__"


_TEMPLATE_KEYS = [k for k, _ in TEMPLATES]


def _classify_slot_raw(crop):
    """回傳 (品項 key / _AMBER_UNKNOWN / _SLOT_UNKNOWN / None, 距離)。
    None 僅代表空白格；格內有明顯圖示但無法可靠辨識時回傳 _SLOT_UNKNOWN。"""
    v = _feat(crop)
    if v.std() < 18:
        return None, 999.0
    if len(_TEMPLATES_ARR) == 0:
        return _SLOT_UNKNOWN, 999.0
    dists = np.abs(_TEMPLATES_ARR - v).mean(axis=(1, 2, 3))
    order = np.argsort(dists)
    best_i = int(order[0])
    best_d, best_k = float(dists[best_i]), _TEMPLATE_KEYS[best_i]
    if best_k in AMBER and best_d <= MATCH_MAX:
        kind = _amber_kind(crop)
        return (kind if kind is not None else _AMBER_UNKNOWN), best_d
    second = next((float(dists[i]) for i in order[1:] if _TEMPLATE_KEYS[i] != best_k), 999.0)
    if best_d > MATCH_MAX or second - best_d < MATCH_MARGIN:
        return _SLOT_UNKNOWN, best_d
    return best_k, best_d


def classify_slot(crop):
    """回傳 (品項 key 或 None, 距離)。"""
    k, d = _classify_slot_raw(crop)
    return (None if k in (_AMBER_UNKNOWN, _SLOT_UNKNOWN) else k), d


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
    if isinstance(img, np.ndarray):
        img = Image.fromarray(img)
    sc = screen_scores(img)
    name = min(sc, key=sc.get)
    return name if sc[name] < _SCREENS[name][2] else None


def detect_panel(title_img):
    """僅比對 PANEL_TITLE_BOX 小圖，回傳 'step1' / 'step2' / None。"""
    if isinstance(title_img, np.ndarray):
        title_img = Image.fromarray(title_img)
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
_TEMPLATES_5_FLAT = (
    _TEMPLATES_ARR.reshape(len(_TEMPLATES_ARR), 5, 4, 5, 4, 3).mean(axis=(2, 4)).reshape(len(_TEMPLATES_ARR), -1)
    if len(_TEMPLATES_ARR) else np.empty((0, 75), dtype=np.float32)
)
_BEANS_5_FLAT = (
    _BEANS_ARR.reshape(len(_BEANS_ARR), 5, 4, 5, 4, 3).mean(axis=(2, 4)).reshape(len(_BEANS_ARR), -1)
    if len(_BEANS_ARR) else np.empty((0, 75), dtype=np.float32)
)
SEARCH_DY = range(-16, 11, 2)   # 訂單卡位置會隨訂單數量上下偏移
SEARCH_DY_NEXT = range(84, 124, 2)  # 第二張（下一筆）訂單卡
SEARCH_DX = range(-6, 7, 2)

_SLOT_INNER_C0 = int(2 * C.ORDER_SLOT_R * (1 - INNER) / 2)
_SLOT_INNER_C1 = int(2 * C.ORDER_SLOT_R * (1 - (1 - INNER) / 2))
_SLOT_INNER_SIZE = _SLOT_INNER_C1 - _SLOT_INNER_C0


def _make_bicubic_matrix(src, dst):
    scale = src / dst
    filterscale = max(1.0, scale)
    support = 2.0 * filterscale
    mat = np.zeros((dst, src), dtype=np.float32)
    for i in range(dst):
        center = (i + 0.5) * scale
        xmin = max(0, int(center - support + 0.5))
        xmax = min(src, int(center + support + 0.5))
        xs = (np.arange(xmin, xmax, dtype=np.float32) - center + 0.5) / filterscale
        ax = np.abs(xs)
        w = np.where(
            ax < 1.0,
            ((1.5 * ax - 2.5) * ax) * ax + 1.0,
            np.where(ax < 2.0, ((-0.5 * ax + 2.5) * ax - 4.0) * ax + 2.0, 0.0),
        )
        ws = w.sum()
        if ws != 0:
            w /= ws
        mat[i, xmin:xmax] = w
    return mat


_BICUBIC_M20 = _make_bicubic_matrix(_SLOT_INNER_SIZE, FEAT)
_BICUBIC_M20_T = _BICUBIC_M20.T.copy()
_BICUBIC_M5 = _BICUBIC_M20.reshape(5, 4, _SLOT_INNER_SIZE).mean(axis=1)
_BICUBIC_M5_T = _BICUBIC_M5.T.copy()
_COARSE_SLACK = 0.8  # 容許 bicubic/uint8 四捨五入誤差的三角不等式下界寬限
_LAST_OFFSET = {False: None, True: None}

BEAN_RELAXED_MAX = 24.0  # 已定位後，咖啡豆格可容許較大差距（例如被 Discord 覆蓋層部分遮住）
BEAN_RELAXED_MARGIN = 3.0


def _patch_feat_fast(arr_f, sx, sy, mat, mat_t, size):
    patch = arr_f[sy:sy + _SLOT_INNER_SIZE, sx:sx + _SLOT_INNER_SIZE]
    if patch.shape[0] != _SLOT_INNER_SIZE or patch.shape[1] != _SLOT_INNER_SIZE:
        return None
    tmp = mat @ patch.reshape(_SLOT_INNER_SIZE, _SLOT_INNER_SIZE * 3)
    return (tmp.reshape(size, _SLOT_INNER_SIZE, 3).transpose(0, 2, 1) @ mat_t).transpose(0, 2, 1)


def _slot_dist_fast(arr_f, slot, dx, dy, ox, oy, temps_arr, temps_5_flat=None, max_thr=None):
    if len(temps_arr) == 0:
        return 1e9
    r = C.ORDER_SLOT_R
    sx = C.ORDER_SLOTS_X[slot] + dx - r + _SLOT_INNER_C0 - ox
    sy = C.ORDER_SLOT_Y + dy - r + _SLOT_INNER_C0 - oy
    if sx < 0 or sy < 0:
        return 1e9
    if temps_5_flat is not None and max_thr is not None:
        v5 = _patch_feat_fast(arr_f, sx, sy, _BICUBIC_M5, _BICUBIC_M5_T, 5)
        if v5 is None:
            return 1e9
        if float(np.abs(temps_5_flat - v5.reshape(-1)).mean(axis=1).min()) > max_thr:
            return 1e9
    v = _patch_feat_fast(arr_f, sx, sy, _BICUBIC_M20, _BICUBIC_M20_T, FEAT)
    if v is None or v.std() < 18:
        return 1e9
    return float(np.abs(temps_arr - v).mean(axis=(1, 2, 3)).min())


def _locate_card(arr_f, dy_range=SEARCH_DY, ox=0, oy=0, cache_key=False):
    """搜尋訂單卡偏移，回傳 (dx, dy) 或 None。
    以第一格（咖啡豆）或第二格（任一品項）定位，取較吻合者，
    避免單一格被遮擋時整張卡無法辨識。"""
    best = (1e9, None, None, None)
    cached = _LAST_OFFSET.get(cache_key)
    cache_hit = False
    if (cached is not None
            and dy_range.start - 1 <= cached[1] <= dy_range.stop
            and SEARCH_DX.start - 1 <= cached[0] <= SEARCH_DX.stop):
        cdx, cdy = cached
        for slot, temps_arr in ((0, _BEANS_ARR), (1, _TEMPLATES_ARR)):
            d = _slot_dist_fast(arr_f, slot, cdx, cdy, ox, oy, temps_arr)
            if d < best[0]:
                best = (d, (cdx, cdy), slot, temps_arr)
        cache_hit = best[0] <= MATCH_MAX
    if not cache_hit:
        high_conf = MATCH_MAX * 0.7
        for slot, temps_arr, temps_5 in (
            (0, _BEANS_ARR, _BEANS_5_FLAT),
            (1, _TEMPLATES_ARR, _TEMPLATES_5_FLAT),
        ):
            thr = min(best[0], MATCH_MAX) + _COARSE_SLACK
            for dy in dy_range:
                for dx in SEARCH_DX:
                    d = _slot_dist_fast(arr_f, slot, dx, dy, ox, oy, temps_arr, temps_5, thr)
                    if d < best[0]:
                        best = (d, (dx, dy), slot, temps_arr)
                        thr = min(best[0], MATCH_MAX) + _COARSE_SLACK
            if slot == 0 and best[0] <= high_conf:
                break
    if best[1] is None or best[0] > MATCH_MAX:
        return None
    _, (bdx, bdy), slot, temps_arr = best
    if not (cache_hit and best[0] <= MATCH_MAX * 0.7):
        for dy in range(bdy - 1, bdy + 2):  # 以 1px 精修
            for dx in range(bdx - 1, bdx + 2):
                if dx == bdx and dy == bdy:
                    continue
                d = _slot_dist_fast(arr_f, slot, dx, dy, ox, oy, temps_arr)
                if d < best[0]:
                    best = (d, (dx, dy), slot, temps_arr)
    _LAST_OFFSET[cache_key] = best[1]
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


def read_order(img, nxt=False, box_origin=(0, 0)):
    """讀取左上訂單（nxt=True 時讀第二張），回傳品項 key 清單；無法辨識則回傳 None。
    img 可為 1280x720 PIL Image / numpy RGB 陣列，或搭配 box_origin 傳入局部 ORDER_BOX。"""
    ox, oy = box_origin
    arr = img if isinstance(img, np.ndarray) else np.asarray(img)
    if ox == 0 and oy == 0 and arr.shape[0] >= C.ORDER_BOX[3] and arr.shape[1] >= C.ORDER_BOX[2]:
        bx0, by0, bx1, by1 = C.ORDER_BOX
        arr = arr[by0:by1, bx0:bx1]
        ox, oy = bx0, by0
    arr_f = arr.astype(np.float32)
    off = _locate_card(arr_f, SEARCH_DY_NEXT if nxt else SEARCH_DY, ox=ox, oy=oy, cache_key=bool(nxt))
    if off is None:
        return None
    dx, dy = off
    items = []
    r = C.ORDER_SLOT_R
    ah, aw = arr.shape[:2]
    for i, x in enumerate(C.ORDER_SLOTS_X):
        cx, cy = x + dx - ox, C.ORDER_SLOT_Y + dy - oy
        x0, y0, x1, y1 = cx - r, cy - r, cx + r, cy + r
        if x0 < 0 or y0 < 0 or x1 > aw or y1 > ah:
            break
        crop = Image.fromarray(arr[y0:y1, x0:x1])
        if i == 0:
            k, _ = _classify_slot_raw(crop)
            if k == _AMBER_UNKNOWN:
                return None
            if k is None or k == _SLOT_UNKNOWN or not k.startswith("bean"):
                k = _classify_bean(crop)
        else:
            k, _ = _classify_slot_raw(crop)
            if k in (_AMBER_UNKNOWN, _SLOT_UNKNOWN):
                # 確認格內有圖示但無法可靠辨識，放棄整張卡避免截斷訂單
                return None
        if k is None:
            break
        items.append(k)
    if not items or not items[0].startswith("bean"):
        return None
    return items
