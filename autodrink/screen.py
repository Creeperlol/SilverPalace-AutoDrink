"""螢幕擷取與滑鼠鍵盤輸入。內部座標一律以 1280x720 為基準，依解析度換算為實際像素。"""
import ctypes
import time

import mss
import numpy as np
from PIL import Image
from pynput.keyboard import Controller as KController, Key
from pynput.mouse import Button, Controller as MController

from . import config as C

try:  # 取得實體像素座標，避免 Windows 顯示縮放造成偏移
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class Screen:
    def __init__(self, width, height, left=0, top=0):
        self.w, self.h = width, height
        self.left, self.top = left, top
        self.sx = width / C.BASE_W
        self.sy = height / C.BASE_H
        self._mss = None
        self._mouse = MController()
        self._kb = KController()
        self._canvas = np.zeros((C.BASE_H, C.BASE_W, 3), dtype=np.uint8)

    @property
    def sct(self):
        if self._mss is None:  # mss 物件需在使用它的執行緒建立
            self._mss = mss.mss()
        return self._mss

    def close(self):
        """釋放 mss 擷取資源。"""
        if self._mss is not None:
            try:
                self._mss.close()
            except Exception:
                pass
            self._mss = None

    def _grab(self, box):
        x0, y0, x1, y1 = box
        mon = {
            "left": self.left + round(x0 * self.sx), "top": self.top + round(y0 * self.sy),
            "width": round((x1 - x0) * self.sx), "height": round((y1 - y0) * self.sy),
        }
        raw = self.sct.grab(mon)
        im = Image.frombuffer("RGB", raw.size, raw.bgra, "raw", "BGRX", 0, 1)
        target = (x1 - x0, y1 - y0)
        if raw.size != target:
            fx, fy = raw.size[0] / target[0], raw.size[1] / target[1]
            if abs(fx - round(fx)) < 0.01 and abs(fy - round(fy)) < 0.01:
                im = im.reduce((round(fx), round(fy)))  # 整數倍縮小，最快
                if im.size != target:
                    im = im.resize(target)
            else:
                im = im.resize(target, Image.BILINEAR, reducing_gap=2.0)
        return im

    def full_frame(self):
        """整個畫面，縮放為 1280x720 的 PIL 影像（較慢，供除錯截圖用）。"""
        return self._grab((0, 0, C.BASE_W, C.BASE_H))

    def full_frame_new(self):
        """於任意執行緒擷取整個畫面（自建 mss 實例），供背景除錯截圖使用。"""
        with mss.mss() as s:
            raw = s.grab({"left": self.left, "top": self.top, "width": self.w, "height": self.h})
            im = Image.frombuffer("RGB", raw.size, raw.bgra, "raw", "BGRX", 0, 1)
            return im.resize((C.BASE_W, C.BASE_H), Image.BILINEAR, reducing_gap=2.0)

    def _grab_bgra(self, mon):
        raw = self.sct.grab(mon)
        expected = raw.width * raw.height * 4
        buf = raw.raw if len(raw.raw) == expected else raw.bgra
        return np.frombuffer(buf, dtype=np.uint8).reshape((raw.height, raw.width, 4))

    @staticmethod
    def _downsample_rgb(bgra, target_w, target_h):
        h, w = bgra.shape[:2]
        rgb = bgra[:, :, 2::-1]
        if w == target_w and h == target_h:
            return rgb
        if w == target_w * 2 and h == target_h * 2:
            # 整數 2 倍以 uint16 做 2x2 平均，位元級等同 PIL.reduce((2, 2)) 且免除物件轉換
            s = rgb[0::2, 0::2].astype(np.uint16)
            s += rgb[0::2, 1::2]
            s += rgb[1::2, 0::2]
            s += rgb[1::2, 1::2]
            s += 2
            s >>= 2
            return s.astype(np.uint8)
        im = Image.fromarray(rgb)
        fx, fy = w / target_w, h / target_h
        if abs(fx - round(fx)) < 0.01 and abs(fy - round(fy)) < 0.01:
            im = im.reduce((round(fx), round(fy)))
            if im.size != (target_w, target_h):
                im = im.resize((target_w, target_h), Image.BILINEAR)
        else:
            im = im.resize((target_w, target_h), Image.BILINEAR, reducing_gap=2.0)
        return np.asarray(im)

    def _box_mon(self, box):
        x0, y0, x1, y1 = box
        return {
            "left": self.left + round(x0 * self.sx), "top": self.top + round(y0 * self.sy),
            "width": round((x1 - x0) * self.sx), "height": round((y1 - y0) * self.sy),
        }

    def grab_box(self, box):
        """只擷取指定單一區域（1280x720 基準座標），回傳該區域大小的 PIL RGB 影像。"""
        return self._grab(box)

    def grab_box_array(self, box):
        """只擷取指定單一區域（1280x720 基準座標），回傳 numpy RGB 陣列。"""
        x0, y0, x1, y1 = box
        bgra = self._grab_bgra(self._box_mon(box))
        return self._downsample_rgb(bgra, x1 - x0, y1 - y0)

    def frame(self):
        """單次擷取整個視窗再裁切 POLL_BOXES 貼到 1280x720 畫布，減少多次 grab 開銷與畫面撕裂。"""
        mon = {"left": self.left, "top": self.top, "width": self.w, "height": self.h}
        bgra = self._grab_bgra(mon)
        for x0, y0, x1, y1 in C.POLL_BOXES:
            rx0, ry0 = round(x0 * self.sx), round(y0 * self.sy)
            rx1 = rx0 + round((x1 - x0) * self.sx)
            ry1 = ry0 + round((y1 - y0) * self.sy)
            self._canvas[y0:y1, x0:x1] = self._downsample_rgb(bgra[ry0:ry1, rx0:rx1], x1 - x0, y1 - y0)
        return Image.fromarray(self._canvas)

    def region_array(self, box):
        """只擷取 box 範圍，貼回 1280x720 畫布（座標維持不變）後回傳 numpy 陣列。"""
        x0, y0, x1, y1 = box
        self._canvas[y0:y1, x0:x1] = self.grab_box_array(box)
        return self._canvas

    def click(self, pt, hold=0.018):
        x = self.left + round(pt[0] * self.sx)
        y = self.top + round(pt[1] * self.sy)
        self._mouse.position = (x, y)
        time.sleep(0.008)
        self._mouse.press(Button.left)
        time.sleep(hold)
        self._mouse.release(Button.left)

    def space_down(self):
        self._kb.press(Key.space)

    def space_up(self):
        self._kb.release(Key.space)

    def space(self, hold=0.018):
        self._kb.press(Key.space)
        time.sleep(hold)
        self._kb.release(Key.space)
