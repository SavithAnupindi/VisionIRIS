"""overlay.py — draws boxes / labels on the camera frame (ASCII only, OpenCV fonts)."""
import cv2

TIER_BGR = {"DANGER": (60, 60, 239), "WARNING": (11, 158, 245), "INFO": (94, 197, 34)}


def annotate(frame, objects):
    for o in objects:
        x1, y1, x2, y2 = o["bbox"]
        col = TIER_BGR[o["tier"]]
        cv2.rectangle(frame, (x1, y1), (x2, y2), col, 3 if o["tier"] == "DANGER" else 2, cv2.LINE_AA)
        bw = max(2, int((x2 - x1) * o["threat_score"]))
        cv2.rectangle(frame, (x1, y2 - 4), (x2, y2), (25, 25, 35), -1)
        cv2.rectangle(frame, (x1, y2 - 4), (x1 + bw, y2), col, -1)

        d = f"{o['distance']:.2f}m" if o["distance"] is not None else "?"
        t = f" T{o['ttc']:.1f}s" if o["ttc"] is not None else ""
        tid = f"#{o['track_id']} " if o["track_id"] >= 0 else ""
        txt = f" {tid}{o['label']} {d}{t} "
        (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_DUPLEX, 0.42, 1)
        y = max(y1, th + 8)
        cv2.rectangle(frame, (x1, y - th - 6), (x1 + tw, y + 2), col, -1)
        cv2.putText(frame, txt, (x1, y - 2), cv2.FONT_HERSHEY_DUPLEX, 0.42, (8, 8, 12), 1, cv2.LINE_AA)
    return frame
