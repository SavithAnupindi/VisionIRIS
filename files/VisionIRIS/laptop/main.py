"""
VisionIRIS — laptop entry point.

  python main.py --pi 192.168.1.50                 # normal: Pi video in, Pi LEDs out
  python main.py --source camera                   # laptop webcam, on-screen headlights only
  python main.py --source camera --pi 192.168.1.50 # webcam drives the real Pi LEDs
  python main.py --source video --video clip.mp4   # repeatable test clip
"""
import argparse
import tkinter as tk

import config as cfg


def main():
    p = argparse.ArgumentParser(description="VisionIRIS laptop application")
    p.add_argument("--source", choices=["pi", "camera", "video"], default="pi")
    p.add_argument("--pi", default="", help="Raspberry Pi IP/hostname (LED control link)")
    p.add_argument("--video", default="", help="video file for --source video")
    p.add_argument("--camera", type=int, default=0, help="webcam index for --source camera")
    p.add_argument("--profile", choices=["miniature", "real"], default=cfg.PROFILE)
    p.add_argument("--conf", type=float, help="override detection confidence")
    p.add_argument("--focal", type=float, help="override calibrated focal length (px @ 640 wide)")
    p.add_argument("--no-speech", action="store_true", help="disable spoken alerts")
    a = p.parse_args()

    if a.source == "video" and not a.video:
        p.error("--source video needs --video <file>")
    cfg.apply_profile(a.profile)
    if a.conf:  cfg.DETECTION_CONF = a.conf
    if a.focal: cfg.FOCAL_LENGTH_PX = a.focal

    from core.pipeline import Pipeline
    from ui.dashboard import Dashboard

    pipe = Pipeline(a.source, a.pi, a.video, a.camera, speech=not a.no_speech)
    root = tk.Tk()
    Dashboard(root, pipe, a.source)
    pipe.start()
    root.mainloop()


if __name__ == "__main__":
    main()
