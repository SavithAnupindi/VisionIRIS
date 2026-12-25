"""
pi_main.py — the ONLY program you run on the Raspberry Pi.

  python3 pi_main.py                 # laptop IP is learned when the laptop connects
  python3 pi_main.py --laptop 192.168.1.42   # or send video to a fixed IP right away

It (1) streams camera video to the laptop over UDP and (2) drives the three LED
segments from brightness commands the laptop sends over TCP. No AI runs here.
"""
import argparse
import signal
import sys
import time

import pi_config as pc
from camera import open_camera
from leds import LedDriver, LedServer
from streamer import FrameStreamer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--laptop", default="", help="laptop IP/hostname for video (optional)")
    ap.add_argument("--no-video", action="store_true", help="LED control only")
    args = ap.parse_args()

    stop = {"flag": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))

    driver = LedDriver()
    streamer = FrameStreamer()
    if args.laptop:
        streamer.set_destination(args.laptop)

    def on_client(ip):                                   # learn laptop IP from the LED link
        if not args.laptop:
            streamer.set_destination(ip)

    server = LedServer(driver, on_client)
    server.start()

    cam = None
    try:
        if args.no_video:
            print("[pi] LED-only mode. Ctrl+C to stop.")
            while not stop["flag"]:
                time.sleep(0.5)
            return

        interval, last_hb, last_report, frames = 1.0 / pc.TARGET_FPS, 0.0, time.time(), 0
        while not stop["flag"]:
            if cam is None:
                try:
                    cam = open_camera()
                    print(f"[pi] camera ready: {cam.name}  {pc.FRAME_W}x{pc.FRAME_H} @ {pc.TARGET_FPS} fps")
                except RuntimeError as e:
                    print(f"[pi] {e} — retrying in 3 s (LEDs still work)")
                    time.sleep(3)
                    continue

            t0 = time.perf_counter()
            ok, frame = cam.read()
            if not ok or frame is None:
                print("[pi] camera read failed — reopening")
                cam.release()
                cam = None
                time.sleep(1)
                continue
            if frame.shape[:2] != (pc.FRAME_H, pc.FRAME_W):
                import cv2
                frame = cv2.resize(frame, (pc.FRAME_W, pc.FRAME_H))

            if streamer.send_frame(frame):
                frames += 1
            now = time.time()
            if now - last_hb >= pc.HEARTBEAT_S:
                streamer.send_heartbeat()
                last_hb = now
            if now - last_report >= 5.0:
                print(f"[pi] stream {frames / (now - last_report):.1f} fps -> {streamer.destination}")
                frames, last_report = 0, now

            sleep = interval - (time.perf_counter() - t0)
            if sleep > 0:
                time.sleep(sleep)
    except KeyboardInterrupt:
        print("\n[pi] stopping")
    finally:
        server.stop()
        if cam:
            cam.release()
        streamer.close()
        driver.close()
        print("[pi] released")


if __name__ == "__main__":
    sys.exit(main())
