"""右上角分數辨識。分數靠右對齊、等寬數字，由右至左逐格比對。座標以 1280x720 為基準。"""
import numpy as np
from PIL import Image

from .paths import DIGITS_DIR

RIGHT = 1242.0      # 最右一位數字的右緣
PITCH = 13.5        # 數字間距
DIGIT_W = 12
Y0, Y1 = 28, 52
MAX_DIGITS = 6
MIN_CORR = 0.70     # 低於此相關係數視為非數字（已到圖示或背景）
BOX = (1140, 22, 1260, 60)  # 擷取範圍


def _norm(a):
    a = a.astype(np.float32)
    a = a - a.mean()
    n = np.sqrt((a * a).sum())
    return a / n if n > 0 else a


def _load():
    out = []
    if not DIGITS_DIR.is_dir():
        return out
    for p in sorted(DIGITS_DIR.iterdir()):
        if p.suffix == ".png":
            out.append((int(p.name[0]), _norm(np.asarray(Image.open(p).convert("L")))))
    return out


TEMPLATES = _load()
_TEMPLATE_DIGITS = [d for d, _ in TEMPLATES]
_TEMPLATES_FLAT = (
    np.stack([t.reshape(-1) for _, t in TEMPLATES]) if TEMPLATES
    else np.empty((0, (Y1 - Y0) * DIGIT_W), dtype=np.float32)
)


def slot_box(k):
    """第 k 位（由右數，0 起）的裁切範圍。"""
    x1 = round(RIGHT - PITCH * k)
    return x1 - DIGIT_W, Y0, x1, Y1


def _gray(img):
    if isinstance(img, np.ndarray):
        return (img[:, :, 0].astype(np.float32) * 0.299
                + img[:, :, 1].astype(np.float32) * 0.587
                + img[:, :, 2].astype(np.float32) * 0.114)
    return np.asarray(img.convert("L"), dtype=np.float32)


def _read_digit_crop(g, k, ox, oy):
    """在相對於整張畫面的偏移 (ox, oy) 裁切陣列 g 中讀取第 k 位數字。"""
    x0, y0, x1, y1 = slot_box(k)
    x0 -= ox
    x1 -= ox
    y0 -= oy
    y1 -= oy
    if len(_TEMPLATES_FLAT) == 0:
        return None, -1.0
    best_d, best_c = None, -1.0
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            w = _norm(g[y0 + dy:y1 + dy, x0 + dx:x1 + dx]).reshape(-1)
            scores = _TEMPLATES_FLAT @ w
            idx = int(scores.argmax())
            c = float(scores[idx])
            if c > best_c:
                best_d, best_c = _TEMPLATE_DIGITS[idx], c
    return best_d, best_c


def read_digit(g, k):
    """回傳 (數字, 相關係數)。g 為整張 1280x720 灰階陣列。"""
    return _read_digit_crop(g, k, 0, 0)


class ScoreTracker:
    """過濾特效造成的誤讀：分數只增不減，且需連續讀到相同值才採用。"""
    MAX_JUMP = 1500       # 單次增加上限；超過時需連續讀到 3 次才採用
    CONFIRM = 2

    def __init__(self):
        self.value = 0
        self._cand = None
        self._count = 0

    def reset(self):
        self.__init__()

    @property
    def pending_higher(self):
        """是否已讀到高於目前確認值的候選分數（尚未達確認次數）。"""
        return self._cand is not None and self._cand > self.value

    def update(self, v):
        if v is None or v < self.value:
            return self.value
        if v == self._cand:
            self._count += 1
        else:
            self._cand, self._count = v, 1
        need = self.CONFIRM if v - self.value <= self.MAX_JUMP else 3
        if self._count >= need:
            self.value = v
        return self.value


def read_score(img):
    """回傳分數整數；無法辨識則回傳 None。img 為 1280x720 的 PIL 影像或 numpy RGB 陣列。"""
    if len(_TEMPLATES_FLAT) == 0:
        return None
    bx0, by0, bx1, by1 = BOX
    sub = img[by0:by1, bx0:bx1] if isinstance(img, np.ndarray) else img.crop(BOX)
    g = _gray(sub)
    digits = []
    for k in range(MAX_DIGITS):
        d, c = _read_digit_crop(g, k, bx0, by0)
        if c < MIN_CORR:
            break
        digits.append(d)
    if not digits:
        return None
    if len(digits) > 1 and digits[-1] == 0:  # 最高位不會是 0
        return None
    return int("".join(str(d) for d in reversed(digits)))
