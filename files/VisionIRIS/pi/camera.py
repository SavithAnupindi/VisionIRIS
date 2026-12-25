"""camera.py — opens a CSI camera (Picamera2) or a USB camera (OpenCV)."""
import cv2

import pi_config as pc


class _PiCam:
    def __init__(self):
        from picamera2 import Picamera2
        self.cam = Picamera2()
        self.cam.configure(self.cam.create_video_configuration(
            main={"size": (pc.FRAME_W, pc.FRAME_H), "format": "RGB888"},
            controls={"FrameRate": pc.TARGET_FPS}))
        self.cam.start()
        self.name = "CSI (Picamera2)"

    def read(self):
        try:
            return True, self.cam.capture_array()      # "RGB888" arrays are already BGR-ordered
        except Exception:
            return False, None

    def release(self):
        try:
            self.cam.stop()
            self.cam.close()
        except Exception:
            pass


class _UsbCam:
    def __init__(self):
        for idx in range(4):
            for backend in (cv2.CAP_V4L2, cv2.CAP_ANY):
                cap = cv2.VideoCapture(idx, backend)
                if not cap.isOpened():
                    cap.release()
                    continue
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, pc.FRAME_W)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, pc.FRAME_H)
                cap.set(cv2.CAP_PROP_FPS, pc.TARGET_FPS)
                try:
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:
                    pass
                for _ in range(5):
                    ok, _f = cap.read()
                    if ok:
                        self.cap, self.name = cap, f"USB (index {idx})"
                        return
                cap.release()
        raise RuntimeError("no USB camera found on indices 0-3")

    def read(self):
        return self.cap.read()

    def release(self):
        self.cap.release()


def open_camera():
    """Returns an object with read() -> (ok, BGR frame) and release()."""
    errors = []
    if pc.CAMERA_BACKEND in ("auto", "picamera2"):
        try:
            return _PiCam()
        except Exception as e:
            errors.append(f"CSI: {e}")
            if pc.CAMERA_BACKEND == "picamera2":
                raise RuntimeError("; ".join(errors))
    try:
        return _UsbCam()
    except Exception as e:
        errors.append(f"USB: {e}")
    raise RuntimeError("no camera available — " + "; ".join(errors))
