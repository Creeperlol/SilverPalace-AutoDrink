"""牛奶打發計量條偵測。座標以 1280x720 為基準，輸入為 numpy RGB 陣列（整張 1280x720）。"""
import os

import numpy as np
from PIL import Image

BAR_X0, BAR_X1 = 846, 858          # 長條內部取樣欄
BAR_Y0, BAR_Y1 = 185, 526          # 長條內部有效範圍
ARROW_X0, ARROW_X1 = 804, 842      # 箭頭所在欄
ZONE_R_MIN = 110                   # 金色區 R 通道下限
CENTER_RATIO = 0.49                # 正中區佔金色區比例

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
_ARROW = None


def _arrow_template():
    global _ARROW
    if _ARROW is None:
        t = np.asarray(Image.open(os.path.join(ASSETS, "arrow.png")).convert("L"), dtype=np.float32)
        _ARROW = t - t.mean()
    return _ARROW


def bar_visible(a):
    """長條是否顯示：內部大部分為深色。"""
    col = a[BAR_Y0:BAR_Y1, BAR_X0:BAR_X1, 0].mean(axis=1)
    return (col < 70).mean() > 0.55


def find_zone(a):
    """回傳 (zone_top, zone_bottom, center_top, center_bottom) 或 None。"""
    col = a[BAR_Y0:BAR_Y1, BAR_X0:BAR_X1, 0].mean(axis=1)
    mask = col > ZONE_R_MIN
    best, cur = None, None
    for i, m in enumerate(mask):
        if m:
            cur = [i, i] if cur is None else [cur[0], i]
        elif cur is not None:
            if best is None or cur[1] - cur[0] > best[1] - best[0]:
                best = cur
            cur = None
    if cur is not None and (best is None or cur[1] - cur[0] > best[1] - best[0]):
        best = cur
    if best is None or best[1] - best[0] < 30:
        return None
    top, bot = best[0] + BAR_Y0, best[1] + BAR_Y0
    mid = (top + bot) / 2
    half = (bot - top) * CENTER_RATIO / 2
    return top, bot, mid - half, mid + half


def find_arrow(a):
    """回傳 (箭頭尖端 y, 正規化相關分數 0~1)。"""
    t = _arrow_template()
    th, tw = t.shape
    y0 = BAR_Y0 - th // 2 - 6
    g = a[y0:BAR_Y1 + th // 2 + 6, ARROW_X0:ARROW_X1].astype(np.float32).mean(axis=2)
    if g.shape[0] < th or g.shape[1] < tw:
        return None, 0.0
    win = np.lib.stride_tricks.sliding_window_view(g, (th, tw))  # (ny, nx, th, tw)
    win = win - win.mean(axis=(2, 3), keepdims=True)
    num = (win * t).sum(axis=(2, 3))
    den = np.sqrt((win * win).sum(axis=(2, 3))) * np.sqrt((t * t).sum()) + 1e-6
    score = num / den
    iy, ix = np.unravel_index(int(score.argmax()), score.shape)
    return int(iy + y0 + th // 2), float(score[iy, ix])
