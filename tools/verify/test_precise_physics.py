"""牛奶打發精準模式（雙 Perfect 連續物理模型與 Key Release）離線模擬驗證。

用法：uv run python -u tools/verify/test_precise_physics.py
"""
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import autodrink.bot as B
import autodrink.gauge as G
from autodrink.bot import Bot, Settings

BAR_H = 340.0
ZONE_H = BAR_H * G.GOOD_ZONE_RATIO         # 68px (20%)
PERFECT_HALF = BAR_H * (G.PERFECT_ZONE_RATIO / 2)  # 17px (5%)


class PhysicsGame:
    """依 docs/minigame_logic.md §6 離散幀公式模擬 QTE_3 狀態機。"""

    def __init__(
        self,
        amp0_ratio,
        phi0,
        zone_mid=355.0,
        fps=60,
        latency_s=0.06,
        seed=0,
        zone_change_at=None,
        new_zone_mid=290.0,
        arrow_noise_px=0.0,
    ):
        self.rng = random.Random(seed)
        self.fps = fps
        self.frame_dt = 1.0 / fps
        self.latency_s = latency_s
        self.t = 0.0
        self.zone_mid = zone_mid
        self.zone_change_at = zone_change_at
        self.new_zone_mid = new_zone_mid
        self.arrow_noise_px = arrow_noise_px

        self.amp_max = 0.20 * BAR_H + 50.0
        self.amp_cap = 2.5 * self.amp_max
        self.amp = amp0_ratio * BAR_H
        self.phi = phi0
        self.progress = 0
        self.last_accept_t = -1.0
        self.events = []       # (t_game, kind, err_px, amp_before)
        self.key_down_events = []
        self.key_up_events = []
        self.key_is_down = False
        self.done_at = None
        self.pending_inputs = []  # [t_effect]

    def _step_to(self, target_t):
        while self.t < target_t - 1e-9:
            dt = min(self.frame_dt, target_t - self.t)
            prev_t = self.t
            self.t += dt

            # 目標區跳轉
            if (self.zone_change_at is not None
                    and prev_t < self.zone_change_at <= self.t):
                self.zone_mid = self.new_zone_mid

            # 進入 Playing（GameBeginTimer = 0.25s）前指標靜止
            if self.t > G.GAME_BEGIN_TIMER:
                active_dt = min(dt, self.t - max(prev_t, G.GAME_BEGIN_TIMER))
                self.phi += G.OMEGA * active_dt
                self.amp *= (1.0 - G.DAMPING * active_dt)
                self.amp = min(self.amp, self.amp_cap)

            # 套用到期的 Key Release 輸入事件
            due = [ti for ti in self.pending_inputs if ti <= self.t + 1e-9]
            if due:
                self.pending_inputs = [ti for ti in self.pending_inputs if ti > self.t + 1e-9]
                for ti in sorted(due):
                    self._apply_click(ti)

    def _apply_click(self, ti):
        if self.done_at is not None or ti < G.GAME_BEGIN_TIMER:
            return
        if ti - self.last_accept_t < G.CLICK_CD:
            self.events.append((ti, "CD_REJECT", 0.0, self.amp))
            return
        self.last_accept_t = ti
        err = abs(self.amp * math.sin(self.phi))
        amp_before = self.amp
        if err <= PERFECT_HALF:
            self.progress += 50
            kind = "PERFECT"
        elif err <= ZONE_H / 2:
            self.progress += 34
            kind = "GOOD"
        else:
            kind = "FAIL"
        self.events.append((ti, kind, err, amp_before))
        if self.progress >= 100:
            self.done_at = ti
        else:
            delta = self.amp_max * (0.5 + self.rng.random() * 0.5)
            self.amp = min(self.amp_cap, self.amp + delta)

    def current_arrow_y(self):
        noise = self.rng.uniform(-self.arrow_noise_px, self.arrow_noise_px) if self.arrow_noise_px else 0.0
        return self.zone_mid + self.amp * math.sin(self.phi) + noise

    def current_zone(self):
        if self.done_at is not None:
            return None
        half_g = ZONE_H / 2
        half_p = PERFECT_HALF
        return (
            self.zone_mid - half_g,
            self.zone_mid + half_g,
            self.zone_mid - half_p,
            self.zone_mid + half_p,
        )


class SimClock:
    def __init__(self, game):
        self.game = game

    def monotonic(self):
        return self.game.t

    def sleep(self, s):
        if s > 0:
            self.game._step_to(self.game.t + s)


class SimStopEvent:
    def __init__(self, clock, stop_after_key_down=False):
        self.clock = clock
        self._flag = False
        self.stop_after_key_down = stop_after_key_down

    def is_set(self):
        return self._flag

    def set(self):
        self._flag = True

    def wait(self, timeout):
        if self._flag:
            return True
        if timeout is not None and timeout > 0:
            self.clock.sleep(timeout)
        return self._flag


class SimScreen:
    def __init__(self, game, stop_event, stop_on_down=False):
        self.game = game
        self.stop_event = stop_event
        self.stop_on_down = stop_on_down

    def region_array(self, _box):
        # 模擬每幀擷取耗時（至少推進一幀）
        self.game._step_to(self.game.t + self.game.frame_dt)
        return None

    def space_down(self):
        self.game.key_is_down = True
        self.game.key_down_events.append(self.game.t)
        if self.stop_on_down:
            self.stop_event.set()

    def space_up(self):
        self.game.key_is_down = False
        self.game.key_up_events.append(self.game.t)
        # Key Release 於 latency_s 後生效於遊戲
        self.game.pending_inputs.append(self.game.t + self.game.latency_s)

    def space(self, hold=0.0):
        self.space_down()
        if hold > 0:
            self.game._step_to(self.game.t + hold)
        self.space_up()


def run_case(game, center_margin=4, stop_on_down=False, collect_logs=False):
    clock = SimClock(game)
    stop_ev = SimStopEvent(clock)
    scr = SimScreen(game, stop_ev, stop_on_down=stop_on_down)
    logs = []
    bot = Bot(
        scr,
        Settings(
            froth_mode="precise",
            latency_ms=round(game.latency_s * 1000),
            center_margin=center_margin,
        ),
        log=(logs.append if collect_logs else (lambda _m: None)),
    )
    bot.stop_event = stop_ev
    bot._wait_until = lambda target_t: (
        clock.sleep(max(0.0, target_t - clock.monotonic())) or not stop_ev.is_set()
    )

    orig_mono = B.time.monotonic
    orig_bar = G.bar_visible
    orig_zone = G.find_zone
    orig_arrow = G.find_arrow
    B.time.monotonic = clock.monotonic
    G.bar_visible = lambda _a: game.done_at is None
    G.find_zone = lambda _a: game.current_zone()
    G.find_arrow = lambda _a: (game.current_arrow_y(), 0.99)
    try:
        bot._gauge_precise()
    finally:
        B.time.monotonic = orig_mono
        G.bar_visible = orig_bar
        G.find_zone = orig_zone
        G.find_arrow = orig_arrow
    return logs


def main():
    print("[Step 1/4] 驗證低振幅進場（含 0.08H~0.11H，預設 center_margin=4）：單次過零極速雙點法", flush=True)
    fast_ok = 0
    fast_total = 48
    fast_used = 0
    for i in range(fast_total):
        amp0 = 0.06 + (i % 6) * 0.01  # 0.06H ~ 0.11H
        phi0 = 0.20 + (i // 6) * 0.25
        g = PhysicsGame(amp0_ratio=amp0, phi0=phi0, fps=60, latency_s=0.06, seed=i)
        logs = run_case(g, center_margin=4, collect_logs=True)
        used_fast = any("極速雙點" in m for m in logs)
        if used_fast:
            fast_used += 1
        kinds = [e[1] for e in g.events]
        if kinds == ["PERFECT", "PERFECT"]:
            fast_ok += 1
        else:
            print(f"  [WARN] fast case {i} amp0={amp0:.2f} phi0={phi0:.2f} -> {kinds} logs={logs}", flush=True)
    print(f"  低振幅結果：{fast_ok}/{fast_total} 雙 PERFECT，其中極速雙點觸發 {fast_used} 次", flush=True)
    assert fast_ok == fast_total, f"低振幅未達 100% 雙 PERFECT: {fast_ok}/{fast_total}"
    assert fast_used > 0, "低振幅未觸發任何極速雙點"

    print("[Step 2/4] 驗證高振幅進場：自動切換半週期過零雙點法 (+1.0s)", flush=True)
    hp_ok = 0
    hp_total = 60
    hp_used = 0
    high_amp_all_hp = True
    for i in range(hp_total):
        amp0 = 0.18 + (i % 6) * 0.06  # 0.18H ~ 0.48H（其中 0.18H 經長等待衰減後可能 ≤ 0.11H）
        phi0 = 0.05 + (i // 6) * 0.30
        g = PhysicsGame(amp0_ratio=amp0, phi0=phi0, fps=60, latency_s=0.06, seed=100 + i, arrow_noise_px=0.5)
        logs = run_case(g, center_margin=4, collect_logs=True)
        used_hp = any("半週期" in m for m in logs)
        if used_hp:
            hp_used += 1
        elif amp0 >= 0.24:
            high_amp_all_hp = False
        kinds = [e[1] for e in g.events]
        if kinds == ["PERFECT", "PERFECT"] and g.done_at is not None and g.done_at < 3.0:
            hp_ok += 1
        else:
            print(f"  [WARN] hp case {i} amp0={amp0:.2f} phi0={phi0:.2f} -> {kinds} done={g.done_at}", flush=True)
    print(f"  高振幅結果：{hp_ok}/{hp_total} 於 3.0s 內雙 PERFECT，半週期觸發 {hp_used} 次（其餘皆為衰減至 ≤ 0.11H 後觸發極速雙點）", flush=True)
    assert hp_ok == hp_total, f"高振幅未達 100% 雙 PERFECT: {hp_ok}/{hp_total}"
    assert high_amp_all_hp, "amp0 >= 0.24H 未全數切換半週期"

    print("[Step 3/4] 驗證目標區中途跳轉：取消舊排程並重新完成", flush=True)
    g_jump = PhysicsGame(
        amp0_ratio=0.30,
        phi0=0.40,
        zone_mid=355.0,
        zone_change_at=1.20,
        new_zone_mid=290.0,
        fps=60,
        latency_s=0.06,
        seed=999,
    )
    run_case(g_jump, center_margin=4)
    jump_kinds = [e[1] for e in g_jump.events]
    print(f"  跳區結果：{jump_kinds}，完成時間 {g_jump.done_at:.3f}s", flush=True)
    assert g_jump.done_at is not None and jump_kinds == ["PERFECT", "PERFECT"], f"跳區測試失敗: {jump_kinds}"

    print("[Step 4/4] 驗證 KeyDown 後立即中斷時必釋放空白鍵", flush=True)
    g_abort = PhysicsGame(amp0_ratio=0.25, phi0=0.40, fps=60, latency_s=0.06, seed=7)
    run_case(g_abort, center_margin=4, stop_on_down=True)
    print(
        f"  中斷結果：key_down={len(g_abort.key_down_events)}, "
        f"key_up={len(g_abort.key_up_events)}, key_is_down={g_abort.key_is_down}",
        flush=True,
    )
    assert len(g_abort.key_down_events) == len(g_abort.key_up_events) and not g_abort.key_is_down, "空白鍵未正確釋放"

    print("[PASS] 全部物理模擬驗證通過", flush=True)


if __name__ == "__main__":
    main()
