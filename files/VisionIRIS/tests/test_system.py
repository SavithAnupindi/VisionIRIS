"""
Offline tests — no camera, GPU, Pi or YOLO weights needed.
Run from the project root:   python -m unittest discover tests -v
"""
import os
import socket
import sys
import time
import types
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "laptop"))
sys.path.insert(0, os.path.join(ROOT, "pi"))

import config as cfg          # noqa: E402  (laptop config)
cfg.apply_profile("miniature")


def det(label="car", pos="centre", dist=0.5, rate=0.0, seen=10, key="t1", conf=0.9,
        bbox=(100, 100, 200, 200)):
    return {"label": label, "confidence": conf, "bbox": bbox, "track_id": 1, "key": key,
            "frames_seen": seen, "priority": cfg.OBJECT_PRIORITY.get(label, 10), "position": pos,
            "lat": {"left": -.7, "centre": 0., "right": .7}[pos], "lateral_m": 0.0,
            "distance": dist, "approach_rate": rate}


class TestDecision(unittest.TestCase):
    def test_ttc_and_tiers(self):
        from core.decision import DecisionEngine, ttc_of
        self.assertIsNone(ttc_of(0.5, 0.01))                 # not closing
        self.assertEqual(ttc_of(0.5, 0.25), 2.0)
        e = DecisionEngine()
        a = e.assess([det(dist=0.5, rate=0.25)], 0.0)
        self.assertEqual(a.objects[0]["tier"], "DANGER")     # TTC 2.0 <= 2.5
        a = e.assess([det(dist=1.1, rate=0.0, key="far")], 0.1)
        self.assertEqual(a.objects[0]["tier"], "INFO")

    def test_alert_needs_confirmation_and_only_danger_is_spoken(self):
        from core.decision import DecisionEngine
        e, fired = DecisionEngine(), []
        for i in range(6):
            fired += e.assess([det(dist=0.2, rate=0.3, seen=10 + i)], i * 0.05).alerts
        self.assertTrue(fired)
        self.assertTrue(all(a["speak"] for a in fired if a["tier"] == "DANGER"))
        self.assertEqual(len([a for a in fired if a["tier"] == "DANGER"]), 1)   # no spam

    def test_occlusion_marks_lower_priority(self):
        from core.decision import DecisionEngine
        a = DecisionEngine().assess([det("car", key="a"), det("dog", key="b")], 0.0)
        flags = {o["key"]: o["occluded"] for o in a.objects}
        self.assertTrue(flags["b"])
        self.assertFalse(flags["a"])


class TestHeadlight(unittest.TestCase):
    def objs(self, pos, tier, label="car", seen=10):
        return [{**det(label, pos, seen=seen), "tier": tier, "ttc": None, "threat_score": .9, "occluded": False}]

    def test_segment_mapping(self):
        from core.headlight import HeadlightLogic
        for pos, idx in (("left", 0), ("centre", 1), ("right", 2)):
            lv, threat = HeadlightLogic().update(self.objs(pos, "DANGER"), 0.0)
            self.assertEqual(lv[idx], cfg.DIM_LEVELS["DANGER"])
            self.assertEqual(threat, "DANGER")
        lv, _ = HeadlightLogic().update(self.objs("left", "DANGER"), 0.0)
        self.assertEqual(lv[2], 100)                         # far segment untouched
        self.assertTrue(10 < lv[1] < 100)                    # neighbour dips slightly

    def test_ignores_new_tracks_and_non_vehicles_and_info(self):
        from core.headlight import HeadlightLogic
        self.assertEqual(HeadlightLogic().update(self.objs("left", "DANGER", seen=1), 0)[0], [100] * 3)
        self.assertEqual(HeadlightLogic().update(self.objs("left", "DANGER", label="dog"), 0)[0], [100] * 3)
        self.assertEqual(HeadlightLogic().update(self.objs("left", "INFO"), 0)[0], [100] * 3)

    def test_hold_then_ramp(self):
        from core.headlight import HeadlightLogic
        h = HeadlightLogic()
        h.update(self.objs("centre", "DANGER"), 0.0)
        self.assertEqual(h.update([], 0.5)[0][1], 10)        # inside HOLD_S: stays dimmed
        self.assertEqual(h.update([], 0.7)[0][1], 10)
        lv = h.update([], 1.0)[0][1]
        self.assertTrue(10 < lv < 100)                       # hold over: ramping up
        self.assertEqual(h.update([], 5.0)[0][1], 100)       # fully recovered


class TestDetector(unittest.TestCase):
    """Runs Detector with a fake YOLO to verify distance & closing-speed maths."""

    def test_distance_and_rate(self):
        class Box:
            def __init__(s, h, tid=1):
                s.cls, s.conf, s.id = [2], [0.9], [tid]
                s.xyxy = [np.array([300., 200., 340., 200. + h])]

        class Res:
            def __init__(s, h): s.boxes = [Box(h)]

        class FakeYOLO:
            names = {2: "car", 0: "person"}
            seq = []
            def __init__(s, *a, **k): pass
            def __call__(s, *a, **k): return []
            def track(s, *a, **k): return [Res(FakeYOLO.seq.pop(0))]

        sys.modules["ultralytics"] = types.SimpleNamespace(YOLO=FakeYOLO)
        from core.detector import Detector
        d = Detector()
        # box height 49px, focal 615, car 4.5 cm  ->  D = 4.5*615/(49*100) = 0.565 m
        FakeYOLO.seq = [49]
        out = d.detect(np.zeros((480, 640, 3), np.uint8), 0.0)
        self.assertAlmostEqual(out[0]["distance"], 0.565, places=2)
        self.assertEqual(out[0]["position"], "centre")
        # object approaches: height grows 49 -> 61 px over 1 s  => positive closing rate
        FakeYOLO.seq = [51, 53, 55, 57, 59, 61]
        for i in range(6):
            out = d.detect(np.zeros((480, 640, 3), np.uint8), 0.2 * (i + 1))
        self.assertGreater(out[0]["approach_rate"], 0.04)
        self.assertGreaterEqual(out[0]["frames_seen"], 7)


class TestNetwork(unittest.TestCase):
    def test_udp_video_roundtrip_and_wraparound(self):
        import pi_config as pc
        from core.receiver import FrameReceiver
        from streamer import FrameStreamer
        port = 5600
        rx = FrameReceiver(port)
        rx.start()
        time.sleep(0.3)
        tx = FrameStreamer()
        tx.set_destination("127.0.0.1", port)
        tx._frame_id = 65534                                  # force u16 wrap
        img = (np.random.rand(480, 640, 3) * 255).astype(np.uint8)   # noisy = many chunks
        seq = 0
        for _ in range(4):
            self.assertTrue(tx.send_frame(img))
            time.sleep(0.2)
            got = rx.latest(seq)
            self.assertIsNotNone(got)
            self.assertEqual(got[0].shape, (480, 640, 3))
            seq = got[1]
        tx.send_heartbeat()
        time.sleep(0.2)
        self.assertTrue(rx.connected())
        rx.stop()
        tx.close()

    def test_led_link_commands_ack_and_failsafe(self):
        import pi_config as pc
        from core.pi_link import PiLink
        from leds import LedDriver, LedServer
        pc.LED_PORT = 5701
        pc.COMMAND_TIMEOUT_S = 0.6
        cfg.PI_LED_PORT = 5701
        drv = LedDriver()                                     # simulation mode on a PC
        self.assertTrue(drv.simulated)
        srv = LedServer(drv)
        srv.start()
        time.sleep(0.3)
        link = PiLink("127.0.0.1")
        link.start()
        t0 = time.time()
        while link.status != "connected" and time.time() - t0 < 3:
            time.sleep(0.05)
        self.assertEqual(link.status, "connected")
        link.set_command([100, 10, 55], "DANGER")
        time.sleep(0.4)
        self.assertEqual(drv.levels, (100, 10, 55))
        self.assertIsNotNone(link.rtt_ms)
        # kill the laptop side abruptly: Pi must fall back to safe levels
        link._halt.set()
        time.sleep(1.2)
        self.assertEqual(drv.levels, pc.SAFE_LEVELS)
        srv.stop()


if __name__ == "__main__":
    unittest.main()
