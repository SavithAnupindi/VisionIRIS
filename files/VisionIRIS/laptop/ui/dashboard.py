"""
dashboard.py — VisionIRIS cockpit (Tkinter + Pillow), Adrenox-style dark HMI.

Left  : top-down drive scene — the car's three headlight segments (L/C/R) glow
        according to the live PWM level, beams fan out over the road, tracked
        vehicles appear at their real lateral position / distance, and the
        car's own screen shows Time-To-Contact.
Right : annotated camera feed, segment bars, ranked threats, alert log.
The dashboard only READS pipeline snapshots; it never touches detection.
"""
import platform
import time
import tkinter as tk

import cv2
from PIL import Image, ImageTk

import config as cfg

# ── palette ──────────────────────────────────────────────────────────────────
BG, PANEL, CARD, BORDER = "#05070B", "#0B0F17", "#111827", "#1F2A3C"
ACCENT, AMBER, RED, GREEN = "#38BDF8", "#F59E0B", "#EF4444", "#22C55E"
TEXT, MUTED, WHITE = "#CBD5E1", "#64748B", "#F8FAFC"
ROAD, BEAM, DARK_SEG = "#0A0F18", "#FFE9A8", "#1B2536"
TIER_COL = {"DANGER": RED, "WARNING": AMBER, "INFO": GREEN}

_win = platform.system() == "Windows"
SANS = "Segoe UI" if _win else "Helvetica"
MONO = "Consolas" if _win else "Courier"


def blend(c1, c2, t):
    """Linear mix of two #rrggbb colours (t=0 -> c1, t=1 -> c2)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * max(0.0, min(1.0, t))) for x, y in zip(a, b))


class Dashboard:
    SW, SH = 700, 640            # scene canvas size
    CX, NOSE = 350, 430          # car centre x / nose y
    FW, FH = 480, 360            # camera feed size

    def __init__(self, root, pipe, source="pi"):
        self.root, self.pipe, self.source = root, pipe, source
        self._last_key, self._imgtk = None, None
        root.title("VisionIRIS — IRIS · VisionAssist")
        root.configure(bg=BG)
        root.geometry("1240x790")
        root.minsize(1100, 700)
        self._build()
        root.bind("<m>", lambda e: self._toggle_mute())
        root.bind("<q>", lambda e: self._quit())
        root.bind("<Escape>", lambda e: self._quit())
        root.protocol("WM_DELETE_WINDOW", self._quit)
        root.after(100, self._tick)

    # ═══════════════════════════ BUILD ════════════════════════════════════════
    def _build(self):
        hdr = tk.Frame(self.root, bg=BG)
        hdr.pack(fill="x", padx=16, pady=(10, 6))
        tk.Label(hdr, text="◉", font=(SANS, 20, "bold"), fg=ACCENT, bg=BG).pack(side="left")
        tk.Label(hdr, text=" VisionIRIS", font=(SANS, 18, "bold"), fg=WHITE, bg=BG).pack(side="left")
        tk.Label(hdr, text=f"   IRIS · VisionAssist   |   {cfg.PROFILE.upper()} profile   |   "
                           f"source: {self.source}", font=(SANS, 9), fg=MUTED, bg=BG).pack(side="left", pady=6)
        self.btn_mute = tk.Button(hdr, text="🔊 Voice on", font=(SANS, 9, "bold"), bg=CARD, fg=TEXT,
                                  relief="flat", padx=10, pady=4, command=self._toggle_mute)
        self.btn_mute.pack(side="right")
        self.chip_fps   = self._chip(hdr, "AI —")
        self.chip_leds  = self._chip(hdr, "PI LEDS —")
        self.chip_video = self._chip(hdr, "VIDEO —")
        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x")

        self.flash = tk.Label(self.root, text="", font=(SANS, 12, "bold"), bg=BG, fg=BG, height=1)
        self.flash.pack(fill="x", side="bottom")          # packed before body so it is never clipped

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        # left: scene
        self.cv = tk.Canvas(body, width=self.SW, height=self.SH, bg=BG, highlightthickness=1,
                            highlightbackground=BORDER)
        self.cv.pack(side="left", anchor="n")
        self._build_scene()

        # right column
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        box = tk.Frame(right, bg="#000", width=self.FW, height=self.FH,
                       highlightbackground=BORDER, highlightthickness=1)
        box.pack(anchor="n")
        box.pack_propagate(False)
        self.feed = tk.Label(box, bg="#000", fg=MUTED, font=(SANS, 10), justify="center",
                             text="Starting…", wraplength=self.FW - 40)
        self.feed.pack(fill="both", expand=True)

        self.seg = tk.Canvas(right, width=self.FW, height=64, bg=PANEL, highlightthickness=1,
                             highlightbackground=BORDER)
        self.seg.pack(anchor="n", pady=(8, 0))
        self.thr = tk.Canvas(right, width=self.FW, height=150, bg=PANEL, highlightthickness=1,
                             highlightbackground=BORDER)
        self.thr.pack(anchor="n", pady=(8, 0))
        self.log = tk.Text(right, height=6, bg=PANEL, fg=TEXT, font=(MONO, 9), relief="flat",
                           state="disabled", wrap="word", highlightthickness=1,
                           highlightbackground=BORDER)
        self.log.pack(anchor="n", fill="x", pady=(8, 0))
        for tag, col in TIER_COL.items():
            self.log.tag_configure(tag, foreground=col)
        self.log.tag_configure("TIME", foreground=MUTED)


    def _chip(self, parent, text):
        l = tk.Label(parent, text=text, font=(MONO, 9, "bold"), bg=CARD, fg=MUTED, padx=10, pady=4,
                     highlightbackground=BORDER, highlightthickness=1)
        l.pack(side="right", padx=4)
        return l

    # ── static scene ──────────────────────────────────────────────────────────
    def _ydist(self, d):
        return (self.NOSE - 14) - min(d / cfg.FAR_DIST, 1.0) * (self.NOSE - 14 - 60)

    def _hw(self, y):                                   # road half-width at y
        return 140 + (y - 20) / 620.0 * 170

    def _build_scene(self):
        c, cx = self.cv, self.CX
        c.create_polygon(cx - 140, 20, cx + 140, 20, cx + 310, self.SH, cx - 310, self.SH, fill=ROAD, outline="")
        c.create_line(cx - 140, 20, cx - 310, self.SH, fill=BORDER, width=2)
        c.create_line(cx + 140, 20, cx + 310, self.SH, fill=BORDER, width=2)
        c.create_line(cx, 20, cx, self.NOSE, fill="#223048", width=2, dash=(12, 14))

        for dist, col, name in ((cfg.DANGER_DIST, RED, "DANGER"), (cfg.WARNING_DIST, AMBER, "WARNING")):
            y = self._ydist(dist)
            c.create_line(cx - self._hw(y), y, cx + self._hw(y), y, fill=blend(ROAD, col, 0.45), dash=(4, 6))
            c.create_text(cx + self._hw(y) + 6, y, text=f"{name} {dist:g} m", anchor="w",
                          fill=blend(ROAD, col, 0.8), font=(MONO, 8))

        # beams: 3 segments × 3 soft layers (wide first)
        self.beams = []
        for i in range(3):
            bx, tx = 266 + 56 * i + 28, cx + (i - 1) * 170
            layers = []
            for k in (2, 1, 0):
                thw, bhw = 60 + 40 * k, 22 + 4 * k
                layers.append(c.create_polygon(bx - bhw, self.NOSE - 4, bx + bhw, self.NOSE - 4,
                                               tx + thw, 40, tx - thw, 40, fill=ROAD, outline=""))
            self.beams.append(layers)

        # car (top-down)
        n = self.NOSE
        c.create_polygon(270, n + 40, 280, n + 10, 300, n + 2, 400, n + 2, 420, n + 10, 430, n + 40,
                         434, n + 170, 420, n + 192, 280, n + 192, 266, n + 170,
                         fill="#0E1626", outline="#2A3A55", width=2)
        for wx, wy in ((258, n + 25), (432, n + 25), (258, n + 130), (432, n + 130)):
            c.create_rectangle(wx, wy, wx + 10, wy + 42, fill="#000", outline="#1B2536")
        c.create_rectangle(292, n + 140, 408, n + 166, fill="#0A1120", outline="#1B2536")      # rear glass
        c.create_rectangle(288, n + 34, 412, n + 122, fill="#04070C", outline=ACCENT, width=1)  # car screen
        c.create_text(cx, n + 48, text="TIME TO CONTACT", fill=MUTED, font=(MONO, 8, "bold"))
        self.t_ttc = c.create_text(cx, n + 80, text="—", fill=MUTED, font=(SANS, 30, "bold"))
        self.t_sub = c.create_text(cx, n + 110, text="", fill=MUTED, font=(MONO, 8))

        # headlight segments + labels
        self.seg_glow, self.seg_box, self.seg_txt = [], [], []
        for i, name in enumerate("LCR"):
            x0 = 266 + 56 * i
            self.seg_glow.append(c.create_rectangle(x0 - 1, n - 4, x0 + 57, n + 12, fill=ROAD, outline=""))
            self.seg_box.append(c.create_rectangle(x0 + 3, n, x0 + 53, n + 8, fill=DARK_SEG, outline="#334155"))
            self.seg_txt.append(c.create_text(x0 + 28, n + 22, text=f"{name} 100%", fill=TEXT, font=(MONO, 8, "bold")))
        self.t_scene = c.create_text(14, 14, anchor="nw", text="", fill=MUTED, font=(MONO, 9))

    # ═══════════════════════════ UPDATE LOOP ══════════════════════════════════
    def _tick(self):
        s = self.pipe.snapshot()
        self._update_chips(s)
        key = (s.seq, s.status, s.video_ok)
        if key != self._last_key:
            self._last_key = key
            self._render_feed(s)
            self._render_scene(s)
            self._render_segments(s)
            self._render_threats(s)
            self._render_flash(s)
        for a in self.pipe.pop_alerts():
            self._log(a["tier"], a["text"])
        self.root.after(50, self._tick)

    def _update_chips(self, s):
        if self.source == "pi":
            ok = s.video_ok
            self.chip_video.config(text=f"VIDEO {s.rx_fps:.0f} fps" if ok else "VIDEO LOST",
                                   fg=GREEN if ok else RED)
        else:
            self.chip_video.config(text=f"VIDEO {self.source.upper()}", fg=GREEN if s.video_ok else AMBER)
        col = {"connected": GREEN, "connecting": AMBER, "off": MUTED}[s.link]
        rtt = f" {s.rtt_ms:.0f} ms" if (s.rtt_ms is not None and s.link == "connected") else ""
        self.chip_leds.config(text=f"PI LEDS {s.link.upper()}{rtt}", fg=col)
        self.chip_fps.config(text=f"AI {s.fps:.0f} fps", fg=ACCENT if s.video_ok else MUTED)

    def _render_feed(self, s):
        if s.frame is None:
            self.feed.config(image="", text=s.status)
            self._imgtk = None
            return
        img = cv2.cvtColor(cv2.resize(s.frame, (self.FW, self.FH)), cv2.COLOR_BGR2RGB)
        self._imgtk = ImageTk.PhotoImage(Image.fromarray(img))
        self.feed.config(image=self._imgtk, text="")

    def _render_scene(self, s):
        c = self.cv
        # beams follow the live PWM levels
        for i, lvl in enumerate(s.levels):
            k = lvl / 100.0
            for layer, a in zip(self.beams[i], (0.14, 0.24, 0.34)):
                c.itemconfig(layer, fill=blend(ROAD, BEAM, k * a))
            c.itemconfig(self.seg_box[i], fill=blend(DARK_SEG, BEAM, k))
            c.itemconfig(self.seg_glow[i], fill=blend(ROAD, BEAM, k * 0.35))
            c.itemconfig(self.seg_txt[i], text=f"{'LCR'[i]} {lvl}%",
                         fill=AMBER if lvl < 100 else TEXT)

        # TTC on the car's screen
        if s.ttc is not None:
            col = RED if s.ttc <= cfg.TTC_DANGER else (AMBER if s.ttc <= cfg.TTC_WARNING else GREEN)
            c.itemconfig(self.t_ttc, text=f"{s.ttc:.1f}s", fill=col)
            c.itemconfig(self.t_sub, text=s.ttc_label.upper(), fill=col)
        else:
            c.itemconfig(self.t_ttc, text="—", fill=MUTED)
            c.itemconfig(self.t_sub, text="NO CLOSING OBJECT" if s.video_ok else "NO VIDEO", fill=MUTED)
        c.itemconfig(self.t_scene, text=f"SCENE {s.density} · θ {s.threshold:.2f} · {len(s.objects)} obj")

        # tracked objects
        c.delete("obj")
        for o in s.objects[:8]:
            d = o["distance"]
            y = self._ydist(d) if d is not None else 70
            x = self.CX + o["lat"] * self._hw(y) * 0.85
            col = TIER_COL[o["tier"]]
            c.create_rectangle(x - 15, y - 24, x + 15, y + 24, fill=blend(ROAD, col, 0.25),
                               outline=col, width=2, tags="obj")
            c.create_rectangle(x - 9, y - 14, x + 9, y - 2, fill=blend(ROAD, col, 0.6), outline="", tags="obj")
            c.create_text(x, y + 36, text=f"{o['label']} {d:.2f} m" if d is not None else o["label"],
                          fill=col, font=(MONO, 8, "bold"), tags="obj")

    def _render_segments(self, s):
        c = self.seg
        c.delete("all")
        w = (self.FW - 40) / 3
        for i, lvl in enumerate(s.levels):
            x = 10 + i * (w + 10)
            col = AMBER if lvl < 100 else ACCENT
            c.create_text(x, 8, anchor="nw", text=f"{['LEFT','CENTRE','RIGHT'][i]}", fill=MUTED, font=(MONO, 8, "bold"))
            c.create_text(x + w, 8, anchor="ne", text=f"{lvl}%", fill=col, font=(MONO, 9, "bold"))
            c.create_rectangle(x, 30, x + w, 46, fill=BG, outline=BORDER)
            c.create_rectangle(x, 30, x + max(2, w * lvl / 100.0), 46, fill=col, outline="")

    def _render_threats(self, s):
        c = self.thr
        c.delete("all")
        if not s.objects:
            c.create_text(self.FW / 2, 75, text="No road objects tracked", fill=MUTED, font=(SANS, 10))
            return
        for i, o in enumerate(s.objects[:5]):
            y, col = 6 + i * 29, TIER_COL[o["tier"]]
            c.create_rectangle(8, y, 12, y + 22, fill=col, outline="")
            tid = f" #{o['track_id']}" if o["track_id"] >= 0 else ""
            c.create_text(20, y + 2, anchor="nw", text=f"{o['label'].upper()}{tid}", fill=WHITE,
                          font=(SANS, 9, "bold"))
            d = f"{o['distance']:.2f} m" if o["distance"] is not None else "—"
            t = f"TTC {o['ttc']:.1f}s" if o["ttc"] is not None else "TTC —"
            v = f"{o['approach_rate']:+.2f} m/s"
            c.create_text(190, y + 3, anchor="nw", text=f"{d}   {v}   {t}", fill=TEXT, font=(MONO, 8))
            c.create_text(self.FW - 10, y + 2, anchor="ne", text=f"{int(o['threat_score'] * 100)}%",
                          fill=col, font=(MONO, 10, "bold"))
            c.create_rectangle(20, y + 19, self.FW - 60, y + 22, fill=BG, outline="")
            c.create_rectangle(20, y + 19, 20 + (self.FW - 80) * o["threat_score"], y + 22, fill=col, outline="")

    def _render_flash(self, s):
        tiers = {o["tier"] for o in s.objects}
        if "DANGER" in tiers:
            self.flash.config(text="⚠  DANGER — HEADLIGHT SEGMENT AT MINIMUM  ⚠", bg=RED, fg="#FFF")
        elif "WARNING" in tiers:
            self.flash.config(text="⚡  WARNING — DIMMING OPPOSING GLARE  ⚡", bg=AMBER, fg="#1A0E00")
        else:
            self.flash.config(text="", bg=BG, fg=BG)

    # ═══════════════════════════ ACTIONS ══════════════════════════════════════
    def _log(self, tag, msg):
        self.log.config(state="normal")
        self.log.insert("end", time.strftime("[%H:%M:%S] "), "TIME")
        self.log.insert("end", f"{tag:<8}", tag)
        self.log.insert("end", f" {msg}\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _toggle_mute(self):
        self.pipe.muted = not self.pipe.muted
        self.btn_mute.config(text="🔇 Voice off" if self.pipe.muted else "🔊 Voice on")

    def _quit(self):
        self.pipe.stop()
        self.root.destroy()
