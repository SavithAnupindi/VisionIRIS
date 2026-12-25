# VisionIRIS — Hardware list & wiring

Prices are rough Indian-market guesses for budgeting only; check local shops.

## 1. Already have
| Item | Note |
|---|---|
| Raspberry Pi 3 Model B+ | Runs camera streaming + LED PWM only. No fan needed. |
| microSD card with Raspberry Pi OS | Reflash if it will not boot (SETUP §3). |
| Windows laptop | Runs all AI. Python 3.10–3.12. |

## 2. Must buy / confirm
| # | Item | Qty | Why / spec | ≈ ₹ |
|---|---|---|---|---|
| 1 | **Official-grade 5 V 2.5 A micro-USB supply** for the Pi | 1 | Weak chargers cause under-voltage → random freezes/camera drops | 400–700 |
| 2 | **Camera**: Pi Camera Module V2 (or V3) **+ 15-pin ribbon** *or* any USB webcam | 1 | CSI camera is lighter/lower latency; a USB webcam also works unchanged | 500–2,200 (webcam from 700) |
| 3 | **Logic-level N-MOSFET** — IRLZ44N (TO-220) or equivalent | 3 (buy 5) | One per LED segment. **Do not use IRF520 modules** — they don't switch fully at 3.3 V | 60–120 |
| 4 | White LEDs 5 mm (or small 5 V white LED modules) | 6–9 | 2–3 per segment; look better with a small reflector/lens | 30–80 |
| 5 | Resistors: **100 Ω ×(one per LED)**, **100–220 Ω ×3** (gate), **10 kΩ ×3** (gate pull-down) | assorted | see wiring | 30–60 |
| 6 | **Separate 5 V supply for the LEDs** (USB power bank + cable, or 5 V 1 A adapter) | 1 | LEDs must never run from GPIO; common ground with Pi | 0–400 |
| 7 | Breadboard + male-female and male-male jumpers | 1 set | Mini breadboard is enough | 150–300 |
| 8 | 2 miniature cars (realistic shape, ~4–7 cm tall, car-like silhouette) | 2 | YOLO is trained on real photos; boxy/realistic models detect better | 200–600 |
| 9 | Road board ≈ 90 × 60 cm (foam board/chart paper) + lane markings | 1 | Fixed ego car, other car moved by hand | 150–400 |
| 10 | Camera mount (double-sided tape / 3D print / small bracket) | 1 | Camera must NOT move between calibration and demo | 50–200 |
| 11 | Ruler/tape measure | 1 | Calibration & validation | 50 |
| 12 | Wi-Fi router or phone hotspot (2.4/5 GHz) | 1 | Pi and laptop on the **same** network. Router is more stable than a hotspot | — |
| 13 | Optional: small heatsink for the Pi, USB-LAN cable for debugging | – | | 50–150 |

Not used: the TCS3200 colour-sensor module, the loose fan (a 3B+ doesn't need one; if you do fit one, power it from 5 V pin 4 + a GND pin — never a GPIO).

## 3. Wiring (3 identical channels)

BCM GPIO → physical pin: **Left GPIO18 → pin 12**, **Centre GPIO19 → pin 35**, **Right GPIO13 → pin 33**, **GND → pin 34** (any GND pin works).

```
                         +5 V (external supply +)
                              │
                      [R_led 100 Ω]   (one per LED; for 2 LEDs in parallel use 2 resistors)
                              │
                          LED anode (+)
                          LED cathode (−)
                              │
                           DRAIN ┐
 Pi GPIO ──[100–220 Ω]──── GATE  │ IRLZ44N  (TO-220, label facing you: G | D | S)
                │          SOURCE┘
             [10 kΩ]          │
                │             │
                └───────┬─────┘
                        │
        Pi GND (pin 34) ═══ external supply GND (−)     ← MUST be joined
```

* R_led = (5 V − 3.1 V) / 0.020 A ≈ 95 Ω → 100 Ω for typical white LEDs. If your LED modules already contain resistors, wire them directly (anode to +5 V, cathode to drain) and check the current stays within the module rating.
* Never connect an LED or module directly to a GPIO pin. Never power LEDs from the Pi's 3.3 V pin.
* Left segment = leftmost LEDs *as seen by the camera* (camera and headlights face the same way).
* PWM is 1 kHz (software-timed). If you see rolling dark bands in the camera feed, raise `PWM_HZ` in `pi/pi_config.py` or mount the LEDs so they don't light the camera lens directly.

## 4. Camera ribbon (Pi 3B+)
Power the Pi **off**. Lift the CSI connector latch (between HDMI and audio jack), insert the ribbon with the **metal contacts facing the HDMI port**, push the latch down.

## 5. Physical model
* Ego car: Pi + camera (front, fixed) + 3 LED segments across the front + power. Camera and LEDs face forward.
* Second car: moved by hand toward the ego car, entering from the left, centre and right zones in turn.
* Measure your toy car's height (cm, wheels to roof) and put it in `laptop/config.py → "miniature" → HEIGHTS_CM`.
