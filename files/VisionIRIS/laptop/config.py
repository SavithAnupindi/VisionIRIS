"""
config.py — every tunable value for VisionIRIS (LAPTOP side).

Edit values here only. Two scale profiles are provided:
  "miniature" — toy cars on a 90x60 cm road (default for the EL demo)
  "real"      — presentation reference values for full-size vehicles
Switch with  `python main.py --profile real`  or by editing PROFILE below.
"""

# ── Network ──────────────────────────────────────────────────────────────────
UDP_PORT         = 5000      # Pi -> laptop video (laptop listens)
STREAM_TIMEOUT_S = 5.0       # no packet for this long = video lost
PI_LED_PORT      = 5001      # laptop -> Pi LED commands (TCP, Pi listens)
LINK_SEND_HZ     = 20        # LED command rate (also acts as keep-alive)

# ── Frame ────────────────────────────────────────────────────────────────────
FRAME_W    = 640
FRAME_H    = 480
TARGET_FPS = 20

# ── Detection ────────────────────────────────────────────────────────────────
MODEL_NAME      = "yolov8n.pt"   # n = CPU friendly. Use yolov8s/m only with a GPU.
DETECTION_CONF  = 0.40           # lower to ~0.25 if toy cars are missed
ROAD_CLASSES    = ("person", "bicycle", "car", "motorcycle", "bus", "truck",
                   "traffic light", "stop sign", "dog", "horse", "sheep", "cow")
OBJECT_PRIORITY = {"person": 1, "car": 1, "truck": 1, "bus": 1, "motorcycle": 1,
                   "bicycle": 2, "traffic light": 2, "stop sign": 2,
                   "dog": 3, "horse": 3, "cow": 3, "sheep": 3}

# ── Monocular distance:  D = (H_real * f) / (h_px * 100) ─────────────────────
FOCAL_LENGTH_PX = 615.0   # at 640 px width. MUST be calibrated: tools/calibrate.py
BOX_MIN_PX      = 6       # boxes shorter than this give no distance
EMA_ALPHA       = 0.35    # distance smoothing
HISTORY_LEN     = 12      # samples kept per track
MIN_SAMPLES     = 4       # samples needed before a closing speed is reported

# ── Scale profiles ───────────────────────────────────────────────────────────
PROFILE = "miniature"
_PROFILES = {
    "real": dict(
        HEIGHTS_CM={"person": 170, "bicycle": 100, "motorcycle": 120, "car": 150,
                    "bus": 300, "truck": 250, "traffic light": 250, "stop sign": 90,
                    "dog": 55, "horse": 160, "sheep": 80, "cow": 130},
        DEFAULT_HEIGHT_CM=100,
        DANGER_DIST=12.0, WARNING_DIST=30.0, FAR_DIST=60.0,   # metres
        MIN_APPROACH_RATE=0.5,                                # m/s counted as "closing"
        APPROACH_FULL=15.0,                                   # m/s = full approach score
    ),
    "miniature": dict(
        # MEASURE YOUR OWN TOY CARS (cm, wheel-bottom to roof) and edit these.
        HEIGHTS_CM={"car": 4.5, "truck": 6.0, "bus": 6.5, "motorcycle": 4.0,
                    "bicycle": 4.0, "person": 6.0},
        DEFAULT_HEIGHT_CM=5.0,
        DANGER_DIST=0.30, WARNING_DIST=0.60, FAR_DIST=1.20,   # metres
        MIN_APPROACH_RATE=0.04,
        APPROACH_FULL=0.5,
    ),
}


def apply_profile(name: str) -> None:
    globals().update(_PROFILES[name])
    globals()["PROFILE"] = name


# ── Threat engine (same for both profiles) ───────────────────────────────────
TTC_DANGER             = 2.5     # s
TTC_WARNING            = 6.0     # s
CONFIRM_FRAMES         = 3       # frames above threshold before an alert fires
SCORE_AVG_FRAMES       = 4       # threat score averaged over this many frames
THREAT_SCORE_THRESHOLD = 0.55
ADAPTIVE_ENABLED       = True    # theta = clip(base + K ln(1+n), MIN, MAX)
ADAPTIVE_K             = 0.08
ADAPTIVE_MIN           = 0.35
ADAPTIVE_MAX           = 0.75
CROWD_THRESHOLD        = 3       # objects for "CROWDED"
OCCLUSION_IOU          = 0.30

# ── Headlight (IRIS) logic ───────────────────────────────────────────────────
DIM_CLASSES   = ("car", "truck", "bus", "motorcycle", "bicycle", "person")
DIM_LEVELS    = {"INFO": 100, "WARNING": 40, "DANGER": 10}   # % brightness of the hit segment
SPILL         = 0.25     # neighbouring segment dims by this fraction of the main dip
HOLD_S        = 0.8      # keep dimmed this long after the threat disappears
RELEASE_PER_S = 80.0     # % per second the beam recovers after the hold

apply_profile(PROFILE)
