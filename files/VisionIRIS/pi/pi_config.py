"""pi_config.py — all settings for the Raspberry Pi side."""

# ── Network ──────────────────────────────────────────────────────────────────
VIDEO_PORT   = 5000        # UDP: Pi -> laptop (must match laptop config UDP_PORT)
LED_PORT     = 5001        # TCP: laptop -> Pi (must match laptop config PI_LED_PORT)

# ── Camera / stream ──────────────────────────────────────────────────────────
CAMERA_BACKEND = "auto"    # "auto" (CSI first, then USB) | "picamera2" | "usb"
FRAME_W        = 640
FRAME_H        = 480
TARGET_FPS     = 20
JPEG_QUALITY   = 70
# 1400 B keeps every UDP packet below the Wi-Fi MTU, so one lost fragment can no
# longer destroy a whole frame (60 000 B chunks fragment into ~40 IP packets).
CHUNK_SIZE     = 1400
HEARTBEAT_S    = 2.0

# ── LEDs (BCM numbering) ─────────────────────────────────────────────────────
LED_PINS       = {"left": 18, "centre": 19, "right": 13}   # physical pins 12, 35, 33
PWM_HZ         = 1000      # >=1 kHz avoids visible flicker; camera banding is rare at this rate
GAMMA          = 2.0       # perceived brightness ~ duty^(1/gamma); 2.0 makes 50% look half as bright
COMMAND_TIMEOUT_S = 1.5    # no valid command for this long -> SAFE_LEVELS
SAFE_LEVELS    = (100, 100, 100)   # fail-safe = normal full beam (never leave the road dark)
