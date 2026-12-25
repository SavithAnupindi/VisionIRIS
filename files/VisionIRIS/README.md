# VisionIRIS — laptop does the thinking, Raspberry Pi does the lighting

```
 Raspberry Pi 3B+ (pi/)                                  Windows laptop (laptop/)
 ┌───────────────────────────┐   UDP 5000  JPEG frames   ┌────────────────────────────────────┐
 │ camera (CSI or USB)       │ ────────────────────────► │ receiver → YOLOv8n + ByteTrack     │
 │ streamer                  │                           │ distance / closing speed / TTC     │
 │                           │   TCP 5001  LED levels    │ threat score → INFO/WARNING/DANGER │
 │ LED server → 3× PWM → MOSFET ◄──────────────────────── │ headlight logic (L/C/R %)          │
 │ watchdog: no command → 100%│   {"left":100,"centre":10…}│ Tkinter cockpit + spoken alerts    │
 └───────────────────────────┘                           └────────────────────────────────────┘
```

## Folder layout

```
VisionIRIS/
├── pi/                      ← COPY THIS FOLDER TO THE RASPBERRY PI (and nothing else)
│   ├── pi_main.py           the only program you run on the Pi
│   ├── pi_config.py         ports, pins, PWM, failsafe
│   ├── camera.py            CSI (Picamera2) or USB camera
│   ├── streamer.py          JPEG → chunked UDP
│   ├── leds.py              PWM driver + TCP command server + watchdog
│   ├── test_leds.py         wiring test (run first)
│   └── requirements.txt     (apt packages, see SETUP)
├── laptop/                  ← STAYS ON THE WINDOWS LAPTOP
│   ├── main.py              entry point
│   ├── config.py            ALL tunables (profile, thresholds, dimming levels, focal length)
│   ├── requirements.txt
│   ├── core/                receiver, detector, decision, headlight, pi_link, pipeline, audio, overlay
│   ├── ui/dashboard.py      cockpit (car with 3 headlight segments, TTC screen, feed, threats)
│   └── tools/               calibrate.py (focal length), link_test.py (LED link test)
├── tests/                   offline tests + end-to-end simulation (laptop only, no hardware)
└── docs/                    SETUP.md  HARDWARE.md
```

Start with `docs/SETUP.md`. Hardware list and wiring: `docs/HARDWARE.md`.

**Research prototype — not a certified automotive safety system. C-V2X is not implemented.**
