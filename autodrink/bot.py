"""自動調製主流程。

狀態判斷：
- step1：讀取訂單 → 點選咖啡豆、杯型 → 空白鍵
- step2：點選配料（複選）→ 空白鍵
- 計量條：訂單含雪頂時，於 Step2 送出後出現 → 連打或精準按空白鍵
- score：分數頁 → 點空白處繼續
- reward：獎勵頁（三鍵）→ 依領獎模式處理
- result：無獎勵頁（兩鍵）→ 依設定重新挑戰或停止
"""
import threading
import time
from dataclasses import dataclass

import numpy as np

from . import config as C
from . import gauge as G
from .paths import LOGS_DIR
from .score import ScoreTracker, read_score
from .vision import detect_panel, detect_screen, read_order

REWARD_MODES = {"auto": "自動領取", "manual": "手動領取", "skip": "不領取"}
FROTH_MODES = {
    "spam": "連打",
    "precise": "精準",
    "yellow": "黃區連打",
    "yellow_tap": "黃區連點",
}
SCORE_MODES = {
    "target": "到目標分數停止",
    "cap": "獎勵上限（25000分）",
    "max": "挑戰最高分",
}
REWARD_CAP_SCORE = 25000    # 無盡模式 50 箱獎勵上限分數
RESULT_SCREENS = ("score", "reward", "result")
GAUGE_CLICK_CD = G.CLICK_CD + 0.005  # 規格冷卻 0.15s，預留 5ms 誤差邊界
GAUGE_HOLD = 0.02                    # 空白鍵按住秒數（Step4 於 Released 觸發）
YELLOW_MARGIN = 6                    # 黃區預測內縮像素（1280 基準，吸收延遲誤差）
CROSS_LOOKAHEAD = 0.025              # 精準模式過中心排程視窗（秒）


@dataclass
class Settings:
    retries: int = 0            # 自動「重新挑戰」次數，0 表示結算後停止
    score_mode: str = "target"  # target：到目標分數停止；cap：到 25000 分停止；max：挑戰最高分
    target_score: int = 15000   # 目標分數
    reward_mode: str = "auto"   # auto / manual / skip
    froth_mode: str = "spam"    # spam / precise / yellow / yellow_tap
    spam_interval: float = 0.02  # 連打間隔秒數
    yellow_interval: float = 0.015  # 黃區連打間隔秒數
    latency_ms: int = 60        # 精準模式按鍵延遲補償
    center_margin: int = 4      # 精準模式正中區內縮像素（1280 基準）
    click_delay: float = 0.02   # 點擊間隔秒數
    prefetch: bool = True       # 完成一杯後預讀第二張訂單卡
    debug: bool = False         # 動作時存下截圖至 logs/


class Bot:
    def __init__(self, screen, settings, log=print):
        self.scr = screen
        self.cfg = settings
        self.log = log
        self.stop_event = threading.Event()
        self.order = None
        self.step2_sent = 0.0
        self.step2_tries = 0
        self.expect_gauge_until = 0.0
        self.retries_done = 0
        self.drinks = 0
        self.failures = 0
        self.claim_tries = 0
        self.manual_notified = False
        self.streak = (None, 0)
        self.last_known = time.monotonic()
        self.last_unknown_snap = 0.0
        self.last_done = None
        self._last_done_score = None
        self._last_done_order = None
        self._score_seen_since_done = False
        self.prefetch_fails = 0
        self.score = ScoreTracker()
        self.target_reached = False
        self._last_gauge_screen_check = 0.0

    # ---------- 工具 ----------
    def _sleep(self, s):
        self.stop_event.wait(s)

    def _snap(self, tag):
        """除錯截圖：背景執行緒擷取並存檔，不拖慢主流程。"""
        if not self.cfg.debug:
            return

        def work():
            try:
                img = self.scr.full_frame_new()
                LOGS_DIR.mkdir(parents=True, exist_ok=True)
                img.save(LOGS_DIR / f"{time.strftime('%H%M%S')}_{int(time.time() * 1000) % 1000:03d}_{tag}.jpg",
                         quality=80)
            except Exception as e:  # 除錯功能失敗不影響主流程
                self.log(f"截圖失敗：{e}")

        threading.Thread(target=work, daemon=True).start()

    def _update_score_from_frame(self, img, screen_name):
        if screen_name not in RESULT_SCREENS:
            v = read_score(img)
            if v is not None:
                self._score_seen_since_done = True
            self.score.update(v)
            self._check_target()

    def _wait_leave(self, screen_name, timeout):
        t0 = time.monotonic()
        fast = screen_name in ("step1", "step2") and hasattr(self.scr, "grab_box")
        while time.monotonic() - t0 < timeout and not self.stop_event.is_set():
            if fast:
                p = detect_panel(self.scr.grab_box(C.PANEL_TITLE_BOX))
                if p == screen_name:
                    self._sleep(0.004)
                    continue
                if screen_name == "step1" and p == "step2":
                    return "step2"
            img = self.scr.frame()
            s = detect_screen(img)
            self._update_score_from_frame(img, s)
            if s != screen_name:
                return s
            self._sleep(0.004 if fast else 0.01)
        return "timeout"

    def _wait_for(self, screen_name, timeout, abort_screens=()):
        t0 = time.monotonic()
        fast = screen_name in ("step1", "step2") and hasattr(self.scr, "grab_box")
        while time.monotonic() - t0 < timeout and not self.stop_event.is_set():
            if fast:
                p = detect_panel(self.scr.grab_box(C.PANEL_TITLE_BOX))
                if p == screen_name:
                    return "ok"
                if p is not None or not abort_screens:
                    self._sleep(0.004)
                    continue
            img = self.scr.frame()
            s = detect_screen(img)
            self._update_score_from_frame(img, s)
            if s == screen_name:
                return "ok"
            if s in abort_screens:
                return "aborted"
            self._sleep(0.004 if fast else 0.01)
        return "timeout"

    def _stable_order(self, n=2, gap=0.015, nxt=False, first_img=None):
        last = None
        use_box = hasattr(self.scr, "grab_box_array")
        ox, oy = C.ORDER_BOX[0], C.ORDER_BOX[1]
        for i in range(n):
            if i == 0 and first_img is not None:
                o = read_order(first_img, nxt=nxt)
            elif use_box:
                o = read_order(self.scr.grab_box_array(C.ORDER_BOX), nxt=nxt, box_origin=(ox, oy))
            else:
                o = read_order(self.scr.frame(), nxt=nxt)
            if o is None or (last is not None and o != last):
                return None
            last = o
            if i < n - 1:
                self._sleep(gap)
        return last

    @staticmethod
    def _fmt(order):
        return " + ".join(C.LABELS[k] for k in order)

    def _finish(self, msg):
        self.log(msg)
        self.stop_event.set()

    # ---------- 調製 ----------
    def do_step1(self, img=None):
        first_img = img if img is not None else self.scr.frame()
        order = self._stable_order(first_img=first_img)
        prefetched = False
        # 剛完成一杯時，第一張卡仍在播 Finish_Out 離場動畫（1.58 秒），
        # 下一筆訂單已顯示在第二張卡，可先行讀取以省下等待時間。
        if (order is None and self.cfg.prefetch and self.prefetch_fails < 2
                and self.last_done is not None and time.monotonic() - self.last_done < 3.0):
            order = self._stable_order(nxt=True, first_img=first_img)
            prefetched = order is not None
        if order is None:
            return
        self.order = order
        self.step2_sent = 0.0
        self.step2_tries = 0
        self.expect_gauge_until = 0.0
        self.log(f"訂單：{self._fmt(order)}" + ("（預讀）" if prefetched else ""))
        step1_items = [k for k in order if k in C.STEP1_ITEMS]
        for i, k in enumerate(step1_items):
            if self.stop_event.is_set():
                return
            if i > 0:
                self._sleep(self.cfg.click_delay)
                if self.stop_event.is_set():
                    return
            self.scr.click(C.PANEL_STEP1[k])
        if step1_items:
            self._sleep(0.02)
        if self.stop_event.is_set():
            return
        self._snap("step1")
        self.scr.space()
        if not prefetched:
            left = self._wait_leave("step1", 1.5)
            if left == "step2" and not self.stop_event.is_set() and not self.target_reached:
                self.do_step2()
            elif left == "timeout" and not self.stop_event.is_set():
                self.log("Step1 送出未進入 Step2，重試")
            return
        res = self._wait_for("step2", 1.5, abort_screens=RESULT_SCREENS)
        if res == "ok":
            self.prefetch_fails = 0
            if not self.stop_event.is_set() and not self.target_reached:
                self.do_step2()
            return
        if res == "aborted" or self.stop_event.is_set():
            return
        self.prefetch_fails += 1
        self.order = None
        if self.prefetch_fails >= 2:
            self.log("動畫期間點選無效，停用預讀")
        else:
            self.log("預讀送出未進入 Step2，改等第一張訂單")
            self.last_done = None

    def do_step2(self):
        if self.order is None:
            self.order = self._stable_order()
            if self.order is None:
                return
        now = time.monotonic()
        if self.step2_sent == 0.0:
            step2_items = [k for k in self.order if k in C.STEP2_ITEMS]
            for i, k in enumerate(step2_items):
                if self.stop_event.is_set():
                    return
                if i > 0:
                    self._sleep(self.cfg.click_delay)
                    if self.stop_event.is_set():
                        return
                self.scr.click(C.PANEL_STEP2[k])
            if step2_items:
                self._sleep(0.02)
            if self.stop_event.is_set():
                return
            self._snap("step2")
            self.scr.space()
            self.step2_sent, self.step2_tries = now, 1
            need_snow = "snow" in self.order
            if need_snow:
                self.expect_gauge_until = now + 6.0
                self._last_gauge_screen_check = time.monotonic()
            left = self._wait_leave("step2", 1.5)
            if (left != "timeout" and not self.stop_event.is_set()
                    and left not in RESULT_SCREENS and not need_snow):
                self._done_drink()
        elif now - self.step2_sent > 1.2:
            if self.step2_tries >= 3:  # 空白鍵似乎無效，重新點選
                self.log("Step2 未送出，重新點選")
                self.step2_sent = 0.0
                return
            if self.stop_event.is_set():
                return
            self.scr.space()
            self.step2_sent, self.step2_tries = now, self.step2_tries + 1
            need_snow = bool(self.order and "snow" in self.order)
            left = self._wait_leave("step2", 1.5)
            if (left != "timeout" and not self.stop_event.is_set()
                    and left not in RESULT_SCREENS and not need_snow):
                self._done_drink()

    def _reset_round_stats(self):
        self.drinks = 0
        self.failures = 0
        self._last_done_score = None
        self._last_done_order = None
        self._score_seen_since_done = False

    def _done_drink(self):
        now_score = self.score.value
        # 上一杯若實際製作失敗（訂單不符），右上角分數會停留在原值且無更高候選分數。
        if (self._last_done_score is not None and self._last_done_score > 0
                and self._score_seen_since_done and not self.score.pending_higher
                and now_score == self._last_done_score):
            self.failures += 1
            if self.drinks > 0:
                self.drinks -= 1
            prev = self._fmt(self._last_done_order) if self._last_done_order else "未知"
            self.log(f"製作失敗（分數停在 {now_score}，前一杯：{prev}）")
        self.last_done = time.monotonic()
        self.drinks += 1
        self.log(f"完成第 {self.drinks} 杯（分數 {now_score}）")
        self._last_done_score = now_score
        self._last_done_order = self.order
        self._score_seen_since_done = False
        self.order = None

    def _goal_score(self):
        if self.cfg.score_mode == "cap":
            return REWARD_CAP_SCORE
        if self.cfg.score_mode == "target":
            return self.cfg.target_score
        return None

    def _check_target(self):
        goal = self._goal_score()
        if goal is not None and not self.target_reached and self.score.value >= goal:
            self.target_reached = True
            label = "獎勵上限" if self.cfg.score_mode == "cap" else "目標分數"
            self.log(f"已達{label} {self.score.value} ≥ {goal}，停止出餐，等待計時結束")

    # ---------- 牛奶打發 ----------
    def do_gauge(self):
        if self.cfg.froth_mode == "precise":
            self._gauge_precise()
        elif self.cfg.froth_mode == "yellow":
            self._gauge_yellow()
        elif self.cfg.froth_mode == "yellow_tap":
            self._gauge_yellow_tap()
        else:
            self._gauge_spam()
        self.expect_gauge_until = 0.0
        if self.stop_event.is_set():
            return
        self._done_drink()

    def _gauge_spam(self):
        self.log("牛奶打發（連打）")
        t_start = last_seen = time.monotonic()
        presses = 0
        while not self.stop_event.is_set() and time.monotonic() - t_start < 12:
            a = self.scr.region_array(C.GAUGE_CAPTURE_BOX)
            t = time.monotonic()
            if G.bar_visible(a) and G.find_zone(a):
                last_seen = t
                self.scr.space(hold=GAUGE_HOLD)
                presses += 1
                self._sleep(self.cfg.spam_interval)
            elif t - last_seen > 0.25:
                break
            else:
                self._sleep(0.01)
        self.log(f"  連打 {presses} 次")

    def _gauge_tracked(self, label, cd, decide, on_press=None):
        """共用阻尼正弦波追蹤打發迴圈。

        decide(t, y, yp, z, pred, lat, mode) 回傳等待秒數（>=0）以觸發空白鍵，或回傳 None 略過。
        """
        self.log(f"牛奶打發（{label}）")
        lat = self.cfg.latency_ms / 1000
        pred = G.DampedSinePredictor()
        last_press = -cd
        t_start = last_seen = time.monotonic()
        presses = 0
        while not self.stop_event.is_set() and time.monotonic() - t_start < 12:
            a = self.scr.region_array(C.GAUGE_CAPTURE_BOX)
            t = time.monotonic()
            z = G.find_zone(a) if G.bar_visible(a) else None
            if z is None:
                if t - last_seen > 0.3:
                    break
                self._sleep(0.005)
                continue
            last_seen = t
            y, sc = G.find_arrow(a)
            if y is None or sc < 0.55:
                continue
            zone_mid = (z[0] + z[1]) / 2
            pred.update(t, y, zone_mid)
            if t - last_press < cd:
                continue
            yp, _, mode = pred.predict(t, lat)
            if mode in ("empty", "single"):
                continue
            wait_dt = decide(t, y, yp, z, pred, lat, mode)
            if wait_dt is None:
                continue
            if wait_dt > 0.0:
                self._sleep(wait_dt)
                if self.stop_event.is_set():
                    break
            t_fire = time.monotonic()
            self.scr.space(hold=GAUGE_HOLD)
            presses += 1
            last_press = t_fire
            pred.reset()
            if on_press is not None:
                on_press(presses, y, yp, z)
        return presses

    def _gauge_yellow(self):
        cd = max(GAUGE_CLICK_CD, self.cfg.yellow_interval)

        def decide(_t, _y, yp, z, _pred, _lat, _mode):
            return 0.0 if z[0] + YELLOW_MARGIN <= yp <= z[1] - YELLOW_MARGIN else None

        presses = self._gauge_tracked("黃區連打", cd, decide)
        self.log(f"  黃區連打 {presses} 次")

    def _gauge_yellow_tap(self):
        self.log("牛奶打發（黃區連點）")
        t_start = last_seen = time.monotonic()
        presses = 0
        while not self.stop_event.is_set() and time.monotonic() - t_start < 12:
            a = self.scr.region_array(C.GAUGE_CAPTURE_BOX)
            t = time.monotonic()
            z = G.find_zone(a) if G.bar_visible(a) else None
            if z is None:
                if t - last_seen > 0.3:
                    break
                self._sleep(0.005)
                continue
            last_seen = t
            y, sc = G.find_arrow(a)
            if y is not None and sc >= 0.55 and z[0] <= y <= z[1]:
                self.scr.space(hold=GAUGE_HOLD)
                presses += 1
                self._sleep(self.cfg.yellow_interval)
            else:
                self._sleep(0.005)
        self.log(f"  黃區連點 {presses} 次")

    def _gauge_precise(self):
        def decide(t, _y, yp, z, pred, lat, mode):
            inner_lo = z[2] + self.cfg.center_margin
            inner_hi = z[3] - self.cfg.center_margin
            if inner_lo <= yp <= inner_hi:
                return 0.0
            if mode == "sine":
                dt_cross = pred.next_crossing_dt(t, lat + CROSS_LOOKAHEAD)
                if dt_cross is not None and dt_cross >= lat:
                    return dt_cross - lat
            return None

        def on_press(presses, y, yp, z):
            self.log(f"  按下 #{presses}（箭頭 {y:.0f}→預測 {yp:.0f}，正中區 {z[2]:.0f}~{z[3]:.0f}）")

        self._gauge_tracked("精準", GAUGE_CLICK_CD, decide, on_press=on_press)

    # ---------- 結算 ----------
    def _can_retry(self):
        return self.retries_done < self.cfg.retries

    def _retry(self, pt, from_screen):
        self.retries_done += 1
        self.log(f"重新挑戰（{self.retries_done}/{self.cfg.retries}）")
        self._reset_round_stats()
        self.score.reset()
        self.target_reached = False
        self.order = None
        self.expect_gauge_until = 0.0
        self.last_done = None
        self.claim_tries = 0
        self.manual_notified = False
        self.scr.click(pt)
        self._sleep(0.2)
        self._wait_leave(from_screen, 1.8)

    def do_score(self):
        if self.drinks > 0 or self.failures > 0 or self.score.value > 0:
            fail_text = f"，製作失敗 {self.failures} 杯" if self.failures > 0 else ""
            self.log(f"營業完成，本場共 {self.drinks} 杯{fail_text}，分數約 {self.score.value}")
        else:
            self.log("結算畫面，繼續")
        self._reset_round_stats()
        self.score.reset()
        self.target_reached = False
        self.expect_gauge_until = 0.0
        self.order = None
        self.scr.click(C.CONTINUE_CLICK)
        self._wait_leave("score", 1.0)

    def do_reward(self):
        mode = self.cfg.reward_mode
        if mode == "auto" and self.claim_tries < 2:
            self.claim_tries += 1
            self.log("領取獎勵")
            self._snap("reward")
            self.scr.click(C.CLAIM_BTN)
            self._sleep(0.3)
            self._wait_leave("reward", 1.7)
            return
        if mode == "auto":
            self.log("領取似乎失敗（體力不足？），改為不領取")
        if mode == "manual":
            if not self.manual_notified:
                self.manual_notified = True
                self.log("等待手動領取獎勵…" + ("" if self._can_retry() else "（已達重新挑戰次數，領取後即結束）"))
            self._sleep(0.3)
            return
        if self._can_retry():
            self._retry(C.REWARD_RETRY_BTN, "reward")
        else:
            self._finish("已達重新挑戰次數，停止。")

    def do_result(self):
        if self._can_retry():
            self._retry(C.RETRY_BTN, "result")
        else:
            self._finish("已達重新挑戰次數，停止。")

    # ---------- 主迴圈 ----------
    def run(self):
        goal = self._goal_score()
        goal_text = (
            f"獎勵上限 {goal} 分" if self.cfg.score_mode == "cap"
            else f"目標 {goal} 分" if goal is not None
            else "挑戰最高分"
        )
        self.log(f"開始（{goal_text}，領獎：{REWARD_MODES[self.cfg.reward_mode]}，"
                 f"打發：{FROTH_MODES[self.cfg.froth_mode]}，重新挑戰 {self.cfg.retries} 次）")
        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                if (now < self.expect_gauge_until
                        and hasattr(self.scr, "region_array")
                        and now - self._last_gauge_screen_check < 0.25):
                    a = self.scr.region_array(C.GAUGE_CAPTURE_BOX)
                    if G.bar_visible(a) and G.find_zone(a):
                        self.do_gauge()
                    else:
                        self._sleep(0.005)
                    continue
                img = self.scr.frame()
                s = detect_screen(img)
                now = time.monotonic()
                if now < self.expect_gauge_until:
                    self._last_gauge_screen_check = now
                self.streak = (s, self.streak[1] + 1) if s == self.streak[0] else (s, 1)
                if s is not None:
                    self.last_known = now
                if s not in RESULT_SCREENS:
                    self._update_score_from_frame(img, s)
                if s in ("step1", "step2") and self.target_reached:
                    self._sleep(0.2)  # 已達目標：不再出餐，等計時結束進入結算
                elif s == "step1":
                    self.do_step1(img)
                elif s == "step2":
                    self.do_step2()
                elif s in RESULT_SCREENS:
                    if self.streak[1] < 3:  # 結算畫面需連續出現才動作，避免過場誤判
                        self._sleep(0.015)
                    elif s == "score":
                        self.do_score()
                    elif s == "reward":
                        self.do_reward()
                    else:
                        self.do_result()
                elif now < self.expect_gauge_until:
                    a = np.asarray(img)
                    if G.bar_visible(a) and G.find_zone(a):
                        self.do_gauge()
                    else:
                        self._sleep(0.005)
                else:
                    if self.cfg.debug and now - self.last_known > 4 and now - self.last_unknown_snap > 10:
                        self.last_unknown_snap = now
                        self._snap("unknown")
                    self._sleep(0.01)
        finally:
            close = getattr(self.scr, "close", None)
            if callable(close):
                close()
        self.log("已停止")
