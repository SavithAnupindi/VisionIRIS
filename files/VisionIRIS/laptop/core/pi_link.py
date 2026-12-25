"""
pi_link.py — TCP client that streams LED commands to the Raspberry Pi.

Wire format: one JSON object per line
  {"left":100,"centre":30,"right":100,"threat":"WARNING","seq":42}
The Pi answers {"ack":42}. Reconnects automatically. If this program (or the
network) dies, the Pi's own watchdog restores its safe levels.
"""
import json
import select
import socket
import threading
import time

import config as cfg


class PiLink(threading.Thread):
    def __init__(self, host: str):
        super().__init__(daemon=True, name="pi-link")
        self.host = host
        self.status = "off" if not host else "connecting"   # off | connecting | connected
        self.rtt_ms = None
        self._cmd = {"left": 100, "centre": 100, "right": 100, "threat": "NONE"}
        self._lock = threading.Lock()
        self._halt = threading.Event()
        self._seq = 0
        self._sent = {}

    def set_command(self, levels, threat="NONE"):
        with self._lock:
            self._cmd = {"left": int(levels[0]), "centre": int(levels[1]),
                         "right": int(levels[2]), "threat": threat}

    def close(self):
        self.set_command([100, 100, 100], "NONE")
        time.sleep(0.15)                                    # let the final command go out
        self._halt.set()

    # ── thread ────────────────────────────────────────────────────────────────
    def run(self):
        if not self.host:
            return
        while not self._halt.is_set():
            try:
                sock = socket.create_connection((self.host, cfg.PI_LED_PORT), timeout=2.0)
            except OSError:
                self.status = "connecting"
                self._halt.wait(1.0)
                continue
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.status = "connected"
            try:
                self._session(sock)
            except OSError:
                pass
            finally:
                sock.close()
                self.rtt_ms = None
                if not self._halt.is_set():
                    self.status = "connecting"

    def _session(self, sock):
        period, buf = 1.0 / cfg.LINK_SEND_HZ, b""
        while not self._halt.is_set():
            with self._lock:
                cmd = dict(self._cmd)
            self._seq += 1
            cmd["seq"] = self._seq
            self._sent[self._seq] = time.monotonic()
            if len(self._sent) > 100:
                self._sent.pop(min(self._sent))
            sock.sendall((json.dumps(cmd) + "\n").encode())

            deadline = time.monotonic() + period
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                ready, _, _ = select.select([sock], [], [], left)
                if ready:
                    data = sock.recv(1024)
                    if not data:
                        raise OSError("Pi closed the connection")
                    buf += data
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        self._on_ack(line)

    def _on_ack(self, line):
        try:
            seq = json.loads(line).get("ack")
        except (ValueError, AttributeError):
            return
        t0 = self._sent.pop(seq, None)
        if t0 is not None:
            self.rtt_ms = round((time.monotonic() - t0) * 1000, 1)
