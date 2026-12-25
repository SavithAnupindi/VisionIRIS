"""
streamer.py — JPEG-encodes frames and sends them as chunked UDP packets.

Packet (big-endian): "VAPI" | frame_id u16 | chunk_idx u16 | total_chunks u16 | data_len u16 | payload
total_chunks == 0 marks a heartbeat. Must match laptop/core/receiver.py.
"""
import socket
import struct
import threading

import cv2

import pi_config as pc

MAGIC = b"VAPI"


class FrameStreamer:
    def __init__(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 2 * 1024 * 1024)
        except OSError:
            pass
        self._dst = None
        self._lock = threading.Lock()
        self._frame_id = 0
        self._params = [int(cv2.IMWRITE_JPEG_QUALITY), pc.JPEG_QUALITY]

    def set_destination(self, host: str, port: int = None):
        """Resolve once (numeric IP or hostname) and start sending there."""
        port = port or pc.VIDEO_PORT
        info = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
        with self._lock:
            self._dst = info[0][4]
        print(f"[pi] video destination -> {self._dst[0]}:{self._dst[1]}")

    @property
    def destination(self):
        with self._lock:
            return self._dst

    def send_frame(self, frame) -> bool:
        dst = self.destination
        if dst is None:
            return False
        ok, buf = cv2.imencode(".jpg", frame, self._params)
        if not ok:
            return False
        data = buf.tobytes()
        total = (len(data) + pc.CHUNK_SIZE - 1) // pc.CHUNK_SIZE
        fid = self._frame_id & 0xFFFF
        try:
            for i in range(total):
                chunk = data[i * pc.CHUNK_SIZE:(i + 1) * pc.CHUNK_SIZE]
                self._sock.sendto(MAGIC + struct.pack(">HHHH", fid, i, total, len(chunk)) + chunk, dst)
        except OSError as e:
            print(f"[pi] send error: {e}")
            return False
        self._frame_id += 1
        return True

    def send_heartbeat(self):
        dst = self.destination
        if dst is not None:
            try:
                self._sock.sendto(MAGIC + struct.pack(">HHHH", 0xFFFF, 0, 0, 0), dst)
            except OSError:
                pass

    def close(self):
        self._sock.close()
