"""
receiver.py — UDP JPEG frame receiver (laptop side).

Packet (big-endian), identical to pi/streamer.py:
    "VAPI" | frame_id u16 | chunk_idx u16 | total_chunks u16 | data_len u16 | payload
    total_chunks == 0  ->  heartbeat (keep-alive, no payload)
"""
import socket
import struct
import threading
import time
from collections import deque

import cv2
import numpy as np

MAGIC      = b"VAPI"
HEADER_LEN = 12


class FrameReceiver:
    def __init__(self, port: int = 5000, timeout: float = 5.0):
        self._port, self._timeout = port, timeout
        self._lock    = threading.Lock()
        self._running = False
        self._thread  = None
        self._frame   = None
        self._seq     = 0
        self._ts      = 0.0
        self._last_rx = 0.0
        self._arrivals = deque(maxlen=60)
        self._pending  = {}            # frame_id -> {"total": int, "chunks": {idx: bytes}}
        self._last_done = None
        self.error     = ""

    # ── public ────────────────────────────────────────────────────────────────
    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="udp-rx")
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)

    def latest(self, after_seq: int = 0):
        """(frame, seq, timestamp) if a frame newer than `after_seq` exists, else None.
        The returned array is never modified afterwards — copy before drawing on it."""
        with self._lock:
            if self._frame is None or self._seq <= after_seq:
                return None
            return self._frame, self._seq, self._ts

    def connected(self) -> bool:
        return self._running and self._last_rx > 0 and \
               (time.monotonic() - self._last_rx) < self._timeout

    def fps(self) -> float:
        now = time.monotonic()
        recent = [t for t in self._arrivals if now - t < 2.0]
        return len(recent) / 2.0

    # ── internals ─────────────────────────────────────────────────────────────
    def _loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        except OSError:
            pass
        sock.settimeout(0.5)
        try:
            sock.bind(("0.0.0.0", self._port))
        except OSError as e:
            self.error = f"UDP bind failed on port {self._port}: {e}"
            print("[rx]", self.error)
            self._running = False
            return
        print(f"[rx] listening on UDP {self._port}")

        while self._running:
            try:
                data, _ = sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < HEADER_LEN or data[:4] != MAGIC:
                continue
            fid, idx, total, dlen = struct.unpack(">HHHH", data[4:12])
            self._last_rx = time.monotonic()
            if total == 0 or idx >= total:          # heartbeat / malformed
                continue

            bucket = self._pending.get(fid)
            if bucket is None or bucket["total"] != total:
                bucket = self._pending[fid] = {"total": total, "chunks": {}}
                # evict frames that are clearly in the past (handles u16 wrap-around)
                for old in [f for f in self._pending
                            if 10 < ((fid - f) & 0xFFFF) < 0x8000]:
                    del self._pending[old]
            bucket["chunks"][idx] = data[HEADER_LEN:HEADER_LEN + dlen]

            if len(bucket["chunks"]) == total:
                del self._pending[fid]
                if self._last_done is not None and 0 < ((self._last_done - fid) & 0xFFFF) < 0x8000:
                    continue                        # older than what we already showed
                self._last_done = fid
                jpeg = b"".join(bucket["chunks"][i] for i in range(total))
                self._store(jpeg)
        sock.close()

    def _store(self, jpeg: bytes):
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return
        with self._lock:
            self._frame = frame
            self._seq  += 1
            self._ts    = time.perf_counter()
        self._arrivals.append(time.monotonic())
