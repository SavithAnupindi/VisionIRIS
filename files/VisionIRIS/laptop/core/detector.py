"""
detector.py — YOLOv8 + ByteTrack, monocular distance, closing speed.

Per detection it returns a dict:
  label, confidence, bbox, track_id, key, frames_seen, priority,
  position ("left"/"centre"/"right"), lat (-1..1), lateral_m,
  distance (m | None), approach_rate (m/s, + = closing)
"""
from collections import defaultdict, deque

import numpy as np

import config as cfg


class Detector:
    def __init__(self):
        from ultralytics import YOLO                      # heavy import, done lazily
        self.model = YOLO(cfg.MODEL_NAME)
        self.model(np.zeros((cfg.FRAME_H, cfg.FRAME_W, 3), np.uint8), verbose=False)  # warm-up
        names = self.model.names
        self.class_ids = [i for i, n in names.items() if n in cfg.ROAD_CLASSES]
        self.reset()

    def reset(self):
        self._dist = defaultdict(lambda: deque(maxlen=cfg.HISTORY_LEN))   # tid -> (t, metres)
        self._seen = defaultdict(int)
        self._last_frame = {}
        self._n = 0

    # ── public ────────────────────────────────────────────────────────────────
    def detect(self, frame: np.ndarray, ts: float) -> list:
        h, w = frame.shape[:2]
        f_px = cfg.FOCAL_LENGTH_PX * w / 640.0            # focal length scales with width
        self._n += 1

        res = self.model.track(
            frame, persist=True, verbose=False, conf=cfg.DETECTION_CONF, iou=0.45,
            classes=self.class_ids, tracker="bytetrack.yaml")[0]

        out = []
        if res.boxes is not None:
            for b in res.boxes:
                label = self.model.names[int(b.cls[0])]
                x1, y1, x2, y2 = b.xyxy[0].tolist()
                tid = int(b.id[0]) if b.id is not None else -1
                cx = (x1 + x2) / 2.0
                position = "left" if cx < w / 3 else ("centre" if cx < 2 * w / 3 else "right")

                dist, rate = None, 0.0
                if (y2 - y1) >= cfg.BOX_MIN_PX:
                    h_cm = cfg.HEIGHTS_CM.get(label, cfg.DEFAULT_HEIGHT_CM)
                    raw = h_cm * f_px / ((y2 - y1) * 100.0)
                    if tid >= 0:
                        dist = self._smooth(tid, raw, ts)
                        rate = self._rate(tid)
                    else:
                        dist = raw

                if tid >= 0:
                    self._seen[tid] += 1
                    self._last_frame[tid] = self._n
                out.append({
                    "label": label, "confidence": float(b.conf[0]),
                    "bbox": (int(x1), int(y1), int(x2), int(y2)),
                    "track_id": tid,
                    "key": f"t{tid}" if tid >= 0 else f"{label}@{position}",
                    "frames_seen": self._seen[tid] if tid >= 0 else 1,
                    "priority": cfg.OBJECT_PRIORITY.get(label, 10),
                    "position": position,
                    "lat": max(-1.0, min(1.0, (cx - w / 2.0) / (w / 2.0))),
                    "lateral_m": round((cx - w / 2.0) * dist / f_px, 3) if dist else None,
                    "distance": round(dist, 3) if dist is not None else None,
                    "approach_rate": rate,
                })
        if self._n % 30 == 0:
            self._purge()
        out.sort(key=lambda d: (d["priority"], d["distance"] if d["distance"] is not None else 99))
        return out

    # ── internals ─────────────────────────────────────────────────────────────
    def _smooth(self, tid, raw, ts):
        hist = self._dist[tid]
        val = raw if not hist else cfg.EMA_ALPHA * raw + (1 - cfg.EMA_ALPHA) * hist[-1][1]
        hist.append((ts, val))
        return val

    def _rate(self, tid):
        """Closing speed in m/s = -(least-squares slope of distance vs time)."""
        hist = self._dist[tid]
        if len(hist) < cfg.MIN_SAMPLES:
            return 0.0
        t = np.array([p[0] for p in hist])
        d = np.array([p[1] for p in hist])
        if t[-1] - t[0] < 0.1:
            return 0.0
        t = t - t[0]
        slope = np.polyfit(t, d, 1)[0]
        return round(float(-slope), 3)

    def _purge(self):
        for tid in [k for k, n in self._last_frame.items() if self._n - n > 60]:
            self._last_frame.pop(tid, None)
            self._dist.pop(tid, None)
            self._seen.pop(tid, None)
