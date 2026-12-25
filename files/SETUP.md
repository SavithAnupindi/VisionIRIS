# VisionIRIS — Complete setup guide

Work through the stages **in order**. Each stage has a pass/fail check; don't move on until it passes.

## 0. What goes where

| Copy to the **Raspberry Pi** | Keep on the **laptop** only |
|---|---|
| the whole `pi/` folder (`pi_main.py`, `pi_config.py`, `camera.py`, `streamer.py`, `leds.py`, `test_leds.py`) | `laptop/`, `tests/`, `docs/`, `README.md` |

Do **not** put YOLO, `ultralytics`, `torch`, the Tkinter dashboard or anything from `laptop/` on the Pi. The Pi never runs AI.

---

## 1. Laptop (Windows) — software

1. Install **Python 3.10–3.12** from python.org (tick *Add to PATH*; keep the *tcl/tk* option ticked).
2. In PowerShell:
```powershell
cd VisionIRIS\laptop
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
3. First launch downloads `yolov8n.pt` (needs internet once).
4. When Windows Firewall asks, allow Python on **Private** networks (needed for UDP 5000 inbound).

**Check (no Pi needed):** hold a toy car / phone picture of a car in front of the webcam:
```powershell
python main.py --source camera --no-speech
```
You should see the cockpit, boxes on the feed, and headlight segments dim in the scene. If the toy isn't detected, try `--conf 0.25`.
Offline logic tests: `cd ..; python -m unittest discover tests -v` and `python tests\e2e_sim.py`.

---

## 2. Raspberry Pi — OS & network

1. Flash **Raspberry Pi OS Lite** (Bookworm; 32- or 64-bit) with *Raspberry Pi Imager*. In the settings (⚙) set: hostname `visioniris-pi`, enable **SSH**, username/password, your **Wi-Fi** (same network as the laptop).
2. Insert the card, connect the 5 V 2.5 A supply, wait ~90 s.
3. From PowerShell:
```powershell
ssh <username>@visioniris-pi.local
```
(if `.local` doesn't resolve, find the Pi's IP on your router page and use `ssh user@192.168.x.x`).
4. On the Pi:
```bash
hostname -I                       # note the Pi IP
python3 --version
free -h
vcgencmd measure_temp
vcgencmd get_throttled            # must print throttled=0x0 (otherwise your power supply is weak)
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y python3-picamera2 python3-opencv python3-numpy python3-gpiozero python3-lgpio
```
**Check:** SSH works and `get_throttled` is `0x0`.

## 3. Copy the Pi files

From PowerShell on the laptop (folder containing `VisionIRIS`):
```powershell
scp -r VisionIRIS\pi <username>@visioniris-pi.local:~/visioniris
```

## 4. Camera (Pi)

Power off, fit the ribbon (see HARDWARE §4), power on, then:
```bash
rpicam-hello --list-cameras       # (older OS: libcamera-hello)
rpicam-still -o test.jpg
```
**Check:** the camera is listed and `test.jpg` exists. USB webcam instead? `ls /dev/video*` should show a device; no other change needed.

## 5. LEDs (Pi) — wire per HARDWARE §3, then
```bash
cd ~/visioniris
python3 test_leds.py
```
**Check:** left → centre → right each fade up/down alone, then all three. If nothing lights: check common ground, MOSFET orientation (G-D-S), LED polarity. Nothing from the laptop is involved yet.

## 6. Laptop ↔ Pi LED link (no camera, no AI)

Pi:
```bash
python3 pi_main.py --no-video
```
Laptop:
```powershell
python tools\link_test.py --pi <PI_IP>
```
**Check:** each segment dims to 10 % in turn; the Pi prints "laptop connected". Unplug the laptop's Wi-Fi or Ctrl+C: after ~1.5 s the Pi prints `safe levels` and all LEDs go to 100 %.

## 7. Live video + full system

Pi:
```bash
python3 pi_main.py              # streams video to whoever connects to the LED port
```
Laptop (start after the Pi is running):
```powershell
python main.py --pi <PI_IP>
```
The Pi learns the laptop's IP from the LED connection and starts sending video to UDP 5000. Header chips should read **VIDEO ~20 fps** and **PI LEDS CONNECTED**.
(Alternative: `python3 pi_main.py --laptop <LAPTOP_IP>` sends video to a fixed IP immediately.)

## 8. Calibrate distance (mandatory for correct TTC)

1. Measure the toy car height in cm → edit `laptop/config.py` → `_PROFILES["miniature"]["HEIGHTS_CM"]["car"]`.
2. Fix the camera in its final position. Put the car exactly 50 cm in front of the lens, facing it.
3. ```powershell
   python tools\calibrate.py --source pi --height-cm 4.5 --distance-cm 50
   ```
   Press SPACE 5 times, Q. Copy the printed `FOCAL_LENGTH_PX` into `config.py`.
4. Validate at 30 / 60 / 90 cm against a ruler. Error above ~10 % → recalibrate or check the car height.

## 9. Tune the demo (all in `laptop/config.py`)

| Symptom | Change |
|---|---|
| Toy car not detected | `DETECTION_CONF` 0.25–0.30; better lighting; more realistic toy |
| Too many/too few warnings | `DANGER_DIST`, `WARNING_DIST`, `MIN_APPROACH_RATE`, `THREAT_SCORE_THRESHOLD` |
| TTC never shows | car approaches slower than `MIN_APPROACH_RATE` (m/s) — move it faster or lower the value |
| Dimming too aggressive/weak | `DIM_LEVELS`, `SPILL`, `HOLD_S` |
| Distance jitters | camera not rigid; raise `EMA_ALPHA` smoothing (lower value = smoother) |

## 10. Optional — start the Pi program on boot
```bash
sudo tee /etc/systemd/system/visioniris.service >/dev/null <<'UNIT'
[Unit]
Description=VisionIRIS Pi
After=network-online.target
Wants=network-online.target
[Service]
User=<username>
WorkingDirectory=/home/<username>/visioniris
ExecStart=/usr/bin/python3 pi_main.py
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl enable --now visioniris
journalctl -u visioniris -f        # live log
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `VIDEO LOST` / "Waiting for Raspberry Pi video" | Pi program running? same Wi-Fi? Windows Firewall allows Python (Private)? Laptop must connect (`--pi`) or Pi started with `--laptop IP` |
| `PI LEDS CONNECTING` forever | wrong Pi IP, `pi_main.py` not running, or TCP 5001 blocked |
| Video choppy | use 5 GHz/router instead of phone hotspot; lower `JPEG_QUALITY` or `TARGET_FPS` in `pi_config.py` |
| Pi freezes / camera drops | check `vcgencmd get_throttled`; use a proper 2.5 A supply |
| `Bind failed` on laptop | another program uses UDP 5000; close it |
| LEDs flicker in the feed | raise `PWM_HZ`, shield the lens from direct LED light |
| Ports changed | must be identical in `laptop/config.py` and `pi/pi_config.py` |

## Safety behaviour (what happens when things break)

* Laptop crash / Wi-Fi loss → Pi watchdog restores **100 % all segments** after 1.5 s.
* Camera video lost → laptop commands 100 % and shows `VIDEO LOST`.
* Pi program stops → LEDs release to safe level on exit.
