"""
calibrate.py — find your camera's focal length (pixels) for monocular distance.

1. Measure the real height of ONE toy car (cm, wheels to roof).
2. Put it exactly D cm in front of the camera lens (tape measure, car facing the camera).
3. Run:   python tools/calibrate.py --source pi --height-cm 4.5 --distance-cm 50
4. Wait until the box is stable, press SPACE ~5 times, press Q.
   It prints the focal length: put it in config.py (FOCAL_LENGTH_PX) or use --focal.

focal = (box_height_px * distance_cm) / real_height_cm
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np

import config as cfg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["pi", "camera"], default="pi")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--height-cm", type=float, required=True)
    ap.add_argument("--distance-cm", type=float, required=True)
    ap.add_argument("--label", default="car")
    a = ap.parse_args()

    from core.detector import Detector
    det = Detector()
    rx = cap = None
    if a.source == "pi":
        from core.receiver import FrameReceiver
        rx = FrameReceiver(cfg.UDP_PORT)
        rx.start()
    else:
        cap = cv2.VideoCapture(a.camera)

    samples, seq = [], 0
    print("SPACE = record sample, Q = finish")
    while True:
        if rx:
            got = rx.latest(seq)
            if got is None:
                time.sleep(0.01)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
                continue
            frame, seq, ts = got
            frame = frame.copy()
        else:
            ok, frame = cap.read()
            if not ok:
                break
            ts = time.perf_counter()

        h_px = None
        boxes = [d for d in det.detect(frame, ts) if d["label"] == a.label]
        if boxes:
            big = max(boxes, key=lambda d: d["bbox"][3] - d["bbox"][1])
            x1, y1, x2, y2 = big["bbox"]
            h_px = y2 - y1
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            f = h_px * a.distance_cm / a.height_cm
            cv2.putText(frame, f"h={h_px}px  focal={f:.0f}px", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        else:
            cv2.putText(frame, f"no '{a.label}' found", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        cv2.putText(frame, f"samples: {len(samples)}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        cv2.imshow("calibrate", frame)
        k = cv2.waitKey(1) & 0xFF
        if k == ord("q"):
            break
        if k == ord(" ") and h_px:
            samples.append(h_px * a.distance_cm / a.height_cm)
            print(f"sample {len(samples)}: focal = {samples[-1]:.1f}")

    cv2.destroyAllWindows()
    if samples:
        print(f"\nFOCAL_LENGTH_PX = {np.median(samples):.0f}   (median of {len(samples)} samples, at 640 px width)")
        print("Validate: place the car at 30 / 60 / 90 cm and compare the dashboard distance with a ruler.")


if __name__ == "__main__":
    main()
