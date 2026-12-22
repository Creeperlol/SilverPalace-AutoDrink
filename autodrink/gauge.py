"""牛奶打發計量條偵測與指標預測。座標以 1280x720 為基準，輸入為 numpy RGB 陣列（整張 1280x720）。"""
import math

import numpy as np
from PIL import Image

from .paths import SCREENS_DIR

BAR_X0, BAR_X1 = 846, 858          # 長條內部取樣欄
BAR_Y0, BAR_Y1 = 185, 526          # 長條內部有效範圍
ARROW_X0, ARROW_X1 = 804, 842      # 箭頭所在欄
ZONE_R_MIN = 110                   # 金色區 R 通道下限
CENTER_RATIO = 0.49                # 正中區佔金色區比例

# 遊戲規格常數（docs/minigame_logic.md §6）
OMEGA = math.pi                    # 振盪角速度 π rad/s（0.5 Hz，週期 2.0s）
HALF_PERIOD = math.pi / OMEGA      # 半週期 1.0s（每 1.0s 過中心一次）
DAMPING = 0.8                      # 阻尼係數 CursorDampingRatio
GAME_BEGIN_TIMER = 0.25            # OnShow 後進入 Playing 的延遲（秒）
CLICK_CD = 0.15                    # 最小點擊間隔 ClickCD（秒）
GOOD_ZONE_RATIO = 0.20             # Good 區（金色區）寬度佔條高比例
PERFECT_ZONE_RATIO = 0.10          # Perfect 區寬度佔條高比例（中心 ±5%）
FAST_DOUBLE_MAX_AMP_RATIO = (PERFECT_ZONE_RATIO / 2) / abs(math.sin(OMEGA * CLICK_CD))
MAX_FIT_AMP = 450.0                # 擬合振幅合理上限（避免奇異解發散）


def perfect_window(amp, bar_h):
    """估算單次過零點的 Perfect 有效時間窗口總寬度（秒），小角度近似。"""
    if amp <= 1e-6 or bar_h <= 0.0:
        return math.inf
    return (PERFECT_ZONE_RATIO * bar_h) / (OMEGA * amp)

_ARROW = None
_ARROW_NORM = 0.0
_ARROW_FFT_CACHE = {}


def _arrow_template():
    global _ARROW, _ARROW_NORM
    if _ARROW is None:
        t = np.asarray(Image.open(SCREENS_DIR / "arrow.png").convert("L"), dtype=np.float32)
        _ARROW = t - t.mean()
        _ARROW_NORM = float(np.sqrt((_ARROW * _ARROW).sum()))
    return _ARROW


def _arrow_fft(shape):
    cached = _ARROW_FFT_CACHE.get(shape)
    if cached is None:
        t = _arrow_template()
        cached = np.conj(np.fft.rfft2(t, shape))
        _ARROW_FFT_CACHE[shape] = cached
    return cached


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
    """回傳 (箭頭尖端 y, 正規化相關分數 0~1)。以 FFT 與積分圖加速計算。"""
    t = _arrow_template()
    th, tw = t.shape
    y0 = BAR_Y0 - th // 2 - 6
    sub = a[y0:BAR_Y1 + th // 2 + 6, ARROW_X0:ARROW_X1]
    g = (sub[:, :, 0].astype(np.float32)
         + sub[:, :, 1].astype(np.float32)
         + sub[:, :, 2].astype(np.float32)) * (1.0 / 3.0)
    gh, gw = g.shape
    if gh < th or gw < tw:
        return None, 0.0
    ny, nx = gh - th + 1, gw - tw + 1
    fh = 1 << (gh - 1).bit_length()
    fw = 1 << (gw - 1).bit_length()

    pad_g = np.zeros((gh + 1, gw + 1), dtype=np.float64)
    pad_g[1:, 1:] = g
    cs = pad_g.cumsum(axis=0).cumsum(axis=1)
    s1 = cs[th:, tw:] - cs[:-th, tw:] - cs[th:, :-tw] + cs[:-th, :-tw]

    pad_g2 = np.zeros((gh + 1, gw + 1), dtype=np.float64)
    pad_g2[1:, 1:] = g * g
    cs2 = pad_g2.cumsum(axis=0).cumsum(axis=1)
    s2 = cs2[th:, tw:] - cs2[:-th, tw:] - cs2[th:, :-tw] + cs2[:-th, :-tw]

    var = np.maximum(s2 - (s1 * s1) / (th * tw), 0.0)
    num = np.fft.irfft2(np.fft.rfft2(g, (fh, fw)) * _arrow_fft((fh, fw)), (fh, fw))[:ny, :nx]
    denom = np.sqrt(var) * _ARROW_NORM
    score = np.divide(num, denom, out=np.zeros_like(num), where=var > 1.0)
    iy, ix = np.unravel_index(int(score.argmax()), score.shape)
    return int(iy + y0 + th // 2), float(score[iy, ix])


class DampedSinePredictor:
    """牛奶打發指標阻尼正弦波預測器。

    u(t) = y(t) - zone_mid = exp(-DAMPING * τ) * (c1 * cos(OMEGA * τ) + c2 * sin(OMEGA * τ))，
    τ = t - t_now。於目標區跳轉（ZoneChangeInterval）或點擊後重置歷史。
    """

    def __init__(self, window=0.25, zone_jump_px=5.0, static_ptp=2.0, static_span=0.04):
        self.window = window
        self.zone_jump_px = zone_jump_px
        self.static_ptp = static_ptp
        self.static_span = static_span
        self._zone_mid = None
        self._hist = []

    def reset(self):
        self._hist.clear()

    def update(self, t, y, zone_mid):
        if self._zone_mid is None or abs(zone_mid - self._zone_mid) > self.zone_jump_px:
            self._hist.clear()
        self._zone_mid = zone_mid
        self._hist = [(ht, hu) for ht, hu in self._hist if t - ht <= self.window]
        self._hist.append((t, y - zone_mid))

    def _fit(self, t_now):
        n = len(self._hist)
        if n == 0:
            return "empty", 0.0, 0.0
        t_last, u_last = self._hist[-1]
        if n == 1:
            return "single", u_last, 0.0
        us = np.array([hu for _, hu in self._hist], dtype=np.float64)
        span = t_last - self._hist[0][0]
        if span >= self.static_span and (us.max() - us.min()) <= self.static_ptp:
            return "static", float(us.mean()), 0.0
        if n >= 3 and span >= 0.03:
            ts = np.array([ht - t_now for ht, _ in self._hist], dtype=np.float64)
            env = np.exp(-DAMPING * ts)
            b1 = env * np.cos(OMEGA * ts)
            b2 = env * np.sin(OMEGA * ts)
            a11 = float(np.dot(b1, b1))
            a12 = float(np.dot(b1, b2))
            a22 = float(np.dot(b2, b2))
            det = a11 * a22 - a12 * a12
            if det > 1e-6 * max(a11 * a22, 1.0):
                r1 = float(np.dot(b1, us))
                r2 = float(np.dot(b2, us))
                c1 = (a22 * r1 - a12 * r2) / det
                c2 = (a11 * r2 - a12 * r1) / det
                if math.hypot(c1, c2) <= MAX_FIT_AMP:
                    return "sine", c1, c2
        if span >= 0.008:
            v = (u_last - self._hist[0][1]) / span
            return "linear", u_last, v
        return "single", u_last, 0.0

    def predict(self, t_now, dt):
        """回傳 (預測 y, 估計速度 px/s, 模式)。"""
        if self._zone_mid is None:
            return None, 0.0, "empty"
        mode, c1, c2 = self._fit(t_now)
        if mode in ("empty", "single", "static"):
            return self._zone_mid + c1, 0.0, mode
        if mode == "linear":
            return self._zone_mid + c1 + c2 * dt, c2, mode
        env = math.exp(-DAMPING * dt)
        u_pred = env * (c1 * math.cos(OMEGA * dt) + c2 * math.sin(OMEGA * dt))
        v_now = OMEGA * c2 - DAMPING * c1
        return self._zone_mid + u_pred, v_now, mode

    def amplitude(self, t_now, dt=0.0):
        """回傳預測於 t_now + dt 時的阻尼包絡振幅（像素），無法擬合時回傳 None。"""
        mode, c1, c2 = self._fit(t_now)
        if mode != "sine":
            return None
        return math.hypot(c1, c2) * math.exp(-DAMPING * dt)

    def next_crossing_dt(self, t_now, max_dt, min_dt=0.0):
        """回傳指標下一次穿過目標區中心的秒數 dt ∈ [min_dt, max_dt]，否則回傳 None。"""
        mode, c1, c2 = self._fit(t_now)
        if mode == "sine":
            if math.hypot(c1, c2) < 1.0:
                return min_dt if min_dt <= max_dt else None
            tau = math.atan2(-c1, c2) / OMEGA
            while tau < min_dt:
                tau += HALF_PERIOD
            while tau >= min_dt + HALF_PERIOD:
                tau -= HALF_PERIOD
            return tau if tau <= max_dt else None
        if mode == "linear" and abs(c2) > 1e-3:
            tau = -c1 / c2
            if min_dt <= tau <= max_dt:
                return tau
        return None
