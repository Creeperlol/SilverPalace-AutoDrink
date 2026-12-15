"""螢幕錄製（逐格 JPEG）。

用法：
    python record.py [--fps 8] [--duration 180] [--scale 0.5]

輸出：recordings/<時間戳>/f<序號>_<毫秒>.jpg
停止：時間到、或於錄製資料夾內建立 stop.flag。
"""
import argparse
import os
import time
from datetime import datetime

from PIL import ImageGrab

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fps", type=float, default=8)
    ap.add_argument("--duration", type=float, default=180)
    ap.add_argument("--scale", type=float, default=0.5)
    ap.add_argument("--quality", type=int, default=80)
    args = ap.parse_args()

    out = os.path.join(ROOT, "recordings", datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(out, exist_ok=True)
    stop_flag = os.path.join(out, "stop.flag")
    print(f"recording -> {out}", flush=True)

    interval = 1.0 / args.fps
    t0 = time.perf_counter()
    n = 0
    while True:
        now = time.perf_counter()
        elapsed = now - t0
        if elapsed >= args.duration or os.path.exists(stop_flag):
            break
        img = ImageGrab.grab(all_screens=False)
        if args.scale != 1:
            img = img.resize((int(img.width * args.scale), int(img.height * args.scale)))
        img.save(os.path.join(out, f"f{n:05d}_{int(elapsed * 1000):07d}.jpg"), quality=args.quality)
        n += 1
        sleep = interval - (time.perf_counter() - now)
        if sleep > 0:
            time.sleep(sleep)

    print(f"done: {n} frames in {time.perf_counter() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
