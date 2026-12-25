"""
link_test.py — test the laptop -> Pi LED link with no camera or AI.
    python tools/link_test.py --pi 192.168.1.50
Sweeps each headlight segment down to 10% and back, then all three. Ctrl+C to stop.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.pi_link import PiLink


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pi", required=True)
    link = PiLink(ap.parse_args().pi)
    link.start()
    print("connecting…")
    t0 = time.time()
    while link.status != "connected":
        if time.time() - t0 > 15:
            sys.exit("could not connect — is pi_main.py running? firewall? same Wi-Fi?")
        time.sleep(0.2)
    print("connected")
    try:
        while True:
            for i, name in enumerate(("LEFT", "CENTRE", "RIGHT")):
                lv = [100, 100, 100]
                lv[i] = 10
                print(f"dim {name} -> {lv}   rtt={link.rtt_ms} ms")
                link.set_command(lv, "TEST")
                time.sleep(1.5)
            print("all dim 40%")
            link.set_command([40, 40, 40], "TEST")
            time.sleep(1.5)
            link.set_command([100, 100, 100], "NONE")
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        link.close()


if __name__ == "__main__":
    main()
