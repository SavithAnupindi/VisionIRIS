"""
leds.py — three PWM LED channels + the TCP server that receives brightness commands.

Safety: if no valid command arrives for COMMAND_TIMEOUT_S, or the laptop
disconnects, the LEDs go to SAFE_LEVELS (full normal beam).
"""
import json
import socket
import threading
import time

import pi_config as pc

ORDER = ("left", "centre", "right")


class LedDriver:
    """gpiozero PWMLED when available; otherwise prints levels (so you can test off-Pi)."""

    def __init__(self):
        self._leds, self.simulated = {}, False
        try:
            from gpiozero import PWMLED
            for name in ORDER:
                self._leds[name] = PWMLED(pc.LED_PINS[name], frequency=pc.PWM_HZ, initial_value=0)
        except Exception as e:
            self.simulated = True
            print(f"[leds] GPIO unavailable ({e}) — SIMULATION mode")
        self.levels = (0, 0, 0)

    def set_levels(self, left, centre, right):
        lv = tuple(max(0, min(100, int(v))) for v in (left, centre, right))
        if lv == self.levels:
            return
        self.levels = lv
        if self.simulated:
            print(f"[leds] L={lv[0]:3d}%  C={lv[1]:3d}%  R={lv[2]:3d}%")
            return
        for name, pct in zip(ORDER, lv):
            self._leds[name].value = (pct / 100.0) ** pc.GAMMA

    def close(self):
        self.set_levels(*pc.SAFE_LEVELS)
        for led in self._leds.values():
            led.close()


class LedServer(threading.Thread):
    """One laptop at a time. Newline-delimited JSON in, {"ack": seq} out."""

    def __init__(self, driver: LedDriver, on_client=None):
        super().__init__(daemon=True, name="led-server")
        self.driver, self.on_client = driver, on_client
        self._halt = threading.Event()
        self._srv = None

    def stop(self):
        self._halt.set()
        if self._srv:
            self._srv.close()

    def run(self):
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("0.0.0.0", pc.LED_PORT))
        self._srv.listen(1)
        self._srv.settimeout(0.5)
        print(f"[leds] listening on TCP {pc.LED_PORT}")
        self.driver.set_levels(*pc.SAFE_LEVELS)
        while not self._halt.is_set():
            try:
                conn, addr = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            print(f"[leds] laptop connected from {addr[0]}")
            if self.on_client:
                try:
                    self.on_client(addr[0])
                except Exception as e:
                    print(f"[leds] on_client failed: {e}")
            try:
                self._serve(conn)
            except OSError:
                pass
            finally:
                conn.close()
                self.driver.set_levels(*pc.SAFE_LEVELS)
                print("[leds] laptop disconnected -> safe levels")

    def _serve(self, conn):
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.settimeout(0.2)
        buf, last_ok, safe_applied = b"", time.monotonic(), False
        while not self._halt.is_set():
            try:
                data = conn.recv(1024)
                if not data:
                    return
                buf += data
                if len(buf) > 8192:                      # garbage guard
                    buf = b""
            except socket.timeout:
                pass
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    cmd = json.loads(line)
                    self.driver.set_levels(cmd["left"], cmd["centre"], cmd["right"])
                except (ValueError, KeyError, TypeError):
                    continue                             # ignore malformed command
                last_ok, safe_applied = time.monotonic(), False
                try:
                    conn.sendall((json.dumps({"ack": cmd.get("seq")}) + "\n").encode())
                except OSError:
                    return
            if not safe_applied and time.monotonic() - last_ok > pc.COMMAND_TIMEOUT_S:
                self.driver.set_levels(*pc.SAFE_LEVELS)
                safe_applied = True
                print("[leds] command timeout -> safe levels")
