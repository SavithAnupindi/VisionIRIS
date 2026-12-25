"""
pipeline.py — the whole laptop-side brain in one background thread.

 frame source ─► Detector ─► DecisionEngine ─► HeadlightLogic ─► PiLink (LEDs)
                                   │                 │
                                   └──── Snapshot ───┴──► Dashboard (read-only)

Sources:  "pi"     UDP stream from the Raspberry Pi (normal operation)
          "camera" laptop webcam      (test without the Pi camera)
          "video"  video file         (repeatable tests)
Any source can drive the real Pi LEDs if a Pi host is given.
"""
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import cv2

import config as cfg
from core import audio
from core.decision import DecisionEngine
from core.headlight import HeadlightLogic
from core.overlay import annotate
from core.pi_link import PiLink
from core.receiver import FrameReceiver


@dataclass
class Snapshot:
    seq: int = 0
    status: str = "Starting…"
    frame: object = None
    video_ok: bool = False
    objects: list = field(default_factory=list)
    levels: list = field(default_factory=lambda: [100, 100, 100])
    threat: str = "NONE"
    ttc: float = None
    ttc_label: str = ""
    density: str = "SPARSE"
    threshold: float = 0.55
    fps: float = 0.0
    rx_fps: float = 0.0
    link: str = "off"
    rtt_ms: float = None


class Pipeline(threading.Thread):
    def __init__(self, source="pi", pi_host="", video_path="", camera_index=0, speech=True):
        super().__init__(daemon=True, name="pipeline")
        self.source, self.video_path, self.camera_index = source, video_path, camera_index
        self.muted = not speech
        self.rx = FrameReceiver(cfg.UDP_PORT, cfg.STREAM_TIMEOUT_S) if source == "pi" else None
        self.link = PiLink(pi_host)
        self.engine, self.lights = DecisionEngine(), HeadlightLogic()
        self._lock, self._snap = threading.Lock(), Snapshot()
        self._alerts = queue.Queue()
        self._halt = threading.Event()
        self._cap = None
        self._n = 0
        self._vid_t0 = None

    # ── API for the UI ────────────────────────────────────────────────────────
    def snapshot(self) -> Snapshot:
        with self._lock:
            return self._snap

    def pop_alerts(self):
        out = []
        while True:
            try:
                out.append(self._alerts.get_nowait())
            except queue.Empty:
                return out

    def stop(self):
        self._halt.set()
        self.link.close()
        if self.rx:
            self.rx.stop()
        if self._cap:
            self._cap.release()
        audio.clear()

    # ── thread ────────────────────────────────────────────────────────────────
    def run(self):
        self._publish(Snapshot(status="Loading YOLO model…"))
        try:
            from core.detector import Detector
            det = Detector()
        except Exception as e:                       # missing package / model download failed
            self._publish(Snapshot(status=f"Model load failed: {e}"))
            raise

        if self.rx:
            self.rx.start()
        if not self._open_source():
            return
        self.link.start()

        last_seq, times = 0, deque(maxlen=20)
        while not self._halt.is_set():
            got = self._next_frame(last_seq)
            if got is None:
                self._idle()
                continue
            frame, last_seq, ts = got
            t0 = time.perf_counter()

            now = time.monotonic()
            asm = self.engine.assess(det.detect(frame, ts), now)
            levels, threat = self.lights.update(asm.objects, now)
            self.link.set_command(levels, threat)

            for a in asm.alerts:
                self._alerts.put(a)
                if a["speak"] and not self.muted:
                    audio.speak(a["text"], audio.CRITICAL)

            times.append(time.perf_counter() - t0)
            self._n += 1
            self._publish(Snapshot(
                seq=self._n, status="LIVE", video_ok=True,
                frame=annotate(frame.copy(), asm.objects), objects=asm.objects,
                levels=levels, threat=threat, ttc=asm.ttc, ttc_label=asm.ttc_label,
                density=asm.density, threshold=asm.threshold,
                fps=len(times) / max(sum(times), 1e-6),
                rx_fps=self.rx.fps() if self.rx else 0.0,
                link=self.link.status, rtt_ms=self.link.rtt_ms))

    # ── sources ───────────────────────────────────────────────────────────────
    def _open_source(self):
        if self.source == "camera":
            self._cap = cv2.VideoCapture(self.camera_index)
        elif self.source == "video":
            self._cap = cv2.VideoCapture(self.video_path)
        if self._cap is not None and not self._cap.isOpened():
            self._publish(Snapshot(status=f"Cannot open {self.source} source"))
            return False
        return True

    def _next_frame(self, last_seq):
        """-> (frame, seq, timestamp) or None"""
        if self.source == "pi":
            got = self.rx.latest(last_seq)
            if got is None:
                time.sleep(0.004)
            return got
        ok, frame = self._cap.read()
        if not ok:
            if self.source == "video":               # loop the clip
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                self._vid_t0 = None
                self.lights.reset()
            else:
                time.sleep(0.05)
            return None
        if frame.shape[:2] != (cfg.FRAME_H, cfg.FRAME_W):
            frame = cv2.resize(frame, (cfg.FRAME_W, cfg.FRAME_H))
        if self.source == "video":
            vt = self._cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            if self._vid_t0 is None:
                self._vid_t0 = (time.perf_counter(), vt)
            wait = (vt - self._vid_t0[1]) - (time.perf_counter() - self._vid_t0[0])
            if wait > 0:
                time.sleep(wait)                      # play at real-time speed
            return frame, last_seq + 1, vt
        return frame, last_seq + 1, time.perf_counter()

    def _idle(self):
        """No new frame. For the Pi stream: if the video is gone, fail safe to full beams."""
        if self.source == "pi" and not self.rx.connected():
            self.lights.reset()
            self.link.set_command([100, 100, 100], "NO_VIDEO")
            msg = self.rx.error or "Waiting for Raspberry Pi video on UDP %d…" % cfg.UDP_PORT
            self._publish(Snapshot(seq=self._n, status=msg, link=self.link.status,
                                   rtt_ms=self.link.rtt_ms))
            time.sleep(0.2)

    def _publish(self, snap):
        with self._lock:
            self._snap = snap
