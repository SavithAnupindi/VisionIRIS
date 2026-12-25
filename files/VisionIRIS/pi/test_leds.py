"""
test_leds.py — run FIRST on the Pi after wiring, before anything else.
Each LED fades up/down alone, then all three together. Ctrl+C to stop.
    python3 test_leds.py
"""
import time

import pi_config as pc
from leds import LedDriver, ORDER

d = LedDriver()
try:
    for name in ORDER:
        print(f"{name}: GPIO{pc.LED_PINS[name]}")
        for pct in list(range(0, 101, 10)) + list(range(100, -1, -10)):
            lv = {"left": 0, "centre": 0, "right": 0}
            lv[name] = pct
            d.set_levels(lv["left"], lv["centre"], lv["right"])
            time.sleep(0.15)
    print("all three")
    for pct in (100, 50, 10, 0, 100):
        d.set_levels(pct, pct, pct)
        time.sleep(0.8)
except KeyboardInterrupt:
    pass
finally:
    d.close()
    print("done")
