"""
End-to-end simulation (no hardware, no YOLO weights):
 Pi streamer -> UDP -> laptop Pipeline (fake YOLO: toy car approaching on the left)
 -> decision -> headlight logic -> TCP -> Pi LedServer (simulation driver)
Run from the project root:  python tests/e2e_sim.py
"""
import os, sys, threading, time, types
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "laptop")); sys.path.insert(0, os.path.join(ROOT, "pi"))

heights = iter([])
class Box:
    def __init__(s, h):
        s.cls, s.conf, s.id = [2], [0.9], [1]
        s.xyxy = [np.array([60., 300. - h, 60. + h * 1.4, 300.])]     # left third of the frame
class Res:
    def __init__(s, h): s.boxes = [Box(h)]
class FakeYOLO:
    names = {2: "car"}
    n = 0
    def __init__(s, *a, **k): pass
    def __call__(s, *a, **k): return []
    def track(s, frame, **k):
        FakeYOLO.n += 1
        return [Res(min(40 + FakeYOLO.n * 2.2, 140))]                 # 40 px -> 140 px  (far -> very close)
sys.modules["ultralytics"] = types.SimpleNamespace(YOLO=FakeYOLO)

import config as cfg, pi_config as pc
from leds import LedDriver, LedServer
from streamer import FrameStreamer
from core.pipeline import Pipeline

drv = LedDriver(); srv = LedServer(drv); srv.start(); time.sleep(0.3)
tx = FrameStreamer(); tx.set_destination("127.0.0.1")
pipe = Pipeline("pi", pi_host="127.0.0.1", speech=False); pipe.start()

stop = False
def feed():
    img = np.full((480, 640, 3), 90, np.uint8)
    while not stop:
        tx.send_frame(img); time.sleep(1 / 20)
threading.Thread(target=feed, daemon=True).start()

seen_levels, alerts = set(), []
t0 = time.time()
while time.time() - t0 < 9:
    s = pipe.snapshot()
    seen_levels.add(tuple(s.levels))
    alerts += pipe.pop_alerts()
    time.sleep(0.05)
s = pipe.snapshot()
print("status:", s.status, "| ai fps %.0f | rx fps %.0f | link %s rtt %s" % (s.fps, s.rx_fps, s.link, s.rtt_ms))
print("last object:", {k: s.objects[0][k] for k in ("label", "position", "distance", "approach_rate", "ttc", "tier")} if s.objects else None)
print("distinct level triples seen:", sorted(seen_levels)[:6], "...")
print("Pi driver levels now:", drv.levels)
print("alerts:", [(a["tier"], a["speak"]) for a in alerts][:5])
ok = (s.video_ok and s.link == "connected" and any(l[0] < 100 for l in seen_levels)
      and any(a["tier"] == "DANGER" for a in alerts) and all(l[2] == 100 for l in seen_levels))
stop = True; pipe.stop(); srv.stop()
print("E2E:", "PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
