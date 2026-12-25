"""
decision.py — threat scoring, Time-To-Contact, alert tiers, adaptive threshold.

assess(detections, now) -> Assessment
  objects : detections + threat_score, tier (INFO/WARNING/DANGER), ttc, occluded
  alerts  : [{"tier", "text", "speak"}]   (only DANGER alerts are spoken)
  ttc     : smallest TTC in the scene (seconds) or None, ttc_label its object
"""
import math
from dataclasses import dataclass, field

import config as cfg

CLASS_DANGER = {
    "car": 0.95, "truck": 0.95, "bus": 0.95, "motorcycle": 0.90, "bicycle": 0.75,
    "person": 0.80, "traffic light": 0.40, "stop sign": 0.35,
    "dog": 0.55, "horse": 0.60, "cow": 0.60, "sheep": 0.45,
}
DEFAULT_DANGER = 0.35
RANK = {"INFO": 1, "WARNING": 2, "DANGER": 3}


@dataclass
class _State:
    scores: list = field(default_factory=list)
    high: int = 0
    last_tier: str = ""
    last_time: float = 0.0
    last_seen: float = 0.0


@dataclass
class Assessment:
    objects: list
    alerts: list
    density: str
    threshold: float
    ttc: float = None
    ttc_label: str = ""


def ttc_of(dist, rate):
    """Time-to-contact = distance / closing speed; None unless clearly closing."""
    if dist is None or rate <= cfg.MIN_APPROACH_RATE:
        return None
    return round(dist / rate, 1)


class DecisionEngine:
    def __init__(self):
        self._states = {}

    def assess(self, dets: list, now: float) -> Assessment:
        n = len(dets)
        thr = self._threshold(n)
        density = "SPARSE" if n == 0 else ("CROWDED" if n >= cfg.CROWD_THRESHOLD else "NORMAL")
        occluded = self._occluded(dets)

        objs, alerts = [], []
        for d in dets:
            occ = d["key"] in occluded
            ttc = ttc_of(d["distance"], d["approach_rate"])
            tier = self._tier(d["label"], d["distance"], ttc)
            st = self._states.setdefault(d["key"], _State())
            st.last_seen = now
            st.scores.append(self._score(d, ttc, occ))
            st.scores = st.scores[-cfg.SCORE_AVG_FRAMES:]
            smooth = sum(st.scores) / len(st.scores)

            o = {**d, "threat_score": round(smooth, 3), "tier": tier, "ttc": ttc, "occluded": occ}
            objs.append(o)
            alert = self._gate(st, o, thr, now)
            if alert:
                alerts.append(alert)

        for k in [k for k, s in self._states.items() if now - s.last_seen > 3.0]:
            del self._states[k]

        objs.sort(key=lambda o: (-RANK[o["tier"]], -o["threat_score"]))
        alerts.sort(key=lambda a: -RANK[a["tier"]])
        with_ttc = [o for o in objs if o["ttc"] is not None]
        nearest = min(with_ttc, key=lambda o: o["ttc"]) if with_ttc else None
        return Assessment(objs, alerts, density, thr,
                          nearest["ttc"] if nearest else None,
                          nearest["label"] if nearest else "")

    # ── alert gate ────────────────────────────────────────────────────────────
    def _gate(self, st, o, thr, now):
        if o["threat_score"] < thr:
            st.high = 0
            return None
        st.high += 1
        tier, since = o["tier"], now - st.last_time
        if st.last_tier and RANK[tier] < RANK[st.last_tier]:
            st.last_tier = tier                     # de-escalated: allow re-escalation alert
        if not st.last_tier:
            fire = st.high >= cfg.CONFIRM_FRAMES
        elif RANK[tier] > RANK[st.last_tier]:
            fire = True
        elif tier == "DANGER":
            fire = since >= 2.0
        elif tier == "WARNING":
            fire = since >= 5.0
        else:
            fire = False
        if not fire:
            return None
        st.last_tier, st.last_time = tier, now
        return {"tier": tier, "text": self._message(o), "speak": tier == "DANGER"}

    # ── scoring ───────────────────────────────────────────────────────────────
    def _score(self, d, ttc, occluded):
        dist, rate = d["distance"], d["approach_rate"]
        closing = rate > cfg.MIN_APPROACH_RATE
        dd, wd, fd = cfg.DANGER_DIST, cfg.WARNING_DIST, cfg.FAR_DIST

        if dist is None:       s_dist = 0.2
        elif dist <= dd:       s_dist = 1.0
        elif dist <= wd:       s_dist = 0.5 + 0.5 * (wd - dist) / (wd - dd)
        elif dist <= fd:       s_dist = 0.5 * (1 - (dist - wd) / (fd - wd))
        else:                  s_dist = 0.0
        s_appr = min(1.0, max(0.0, rate) / cfg.APPROACH_FULL)
        s_ttc  = min(1.0, cfg.TTC_DANGER / max(ttc, 0.1)) if ttc is not None else 0.0
        s_pers = min(1.0, d["frames_seen"] / 8.0)
        s_cls  = CLASS_DANGER.get(d["label"], DEFAULT_DANGER)
        s_pos  = {"centre": 1.0, "left": 0.65, "right": 0.65}[d["position"]]

        if closing:
            w_dist, w_appr, w_ttc, pen = 0.25, 0.22, 0.10, 1.0
        else:
            w_dist, w_appr, w_ttc = 0.40, 0.0, 0.0
            pen = 0.60 if (dist is not None and dist > dd) else 1.0
        raw = (w_dist * s_dist + w_appr * s_appr + w_ttc * s_ttc + 0.11 * s_pers +
               0.13 * s_cls + 0.08 * s_pos + 0.06 * d["confidence"])
        return min(1.0, raw * pen * (0.75 if occluded else 1.0))

    def _tier(self, label, dist, ttc):
        if ttc is not None:
            if ttc <= cfg.TTC_DANGER:  return "DANGER"
            if ttc <= cfg.TTC_WARNING: return "WARNING"
        if dist is None:
            return "INFO"
        hi = CLASS_DANGER.get(label, DEFAULT_DANGER) >= 0.75     # x1.3 / x1.2 margin
        if dist <= cfg.DANGER_DIST * (1.3 if hi else 1.0):  return "DANGER"
        if dist <= cfg.WARNING_DIST * (1.2 if hi else 1.0): return "WARNING"
        return "INFO"

    # ── scene helpers ─────────────────────────────────────────────────────────
    def _threshold(self, n):
        if not cfg.ADAPTIVE_ENABLED:
            return cfg.THREAT_SCORE_THRESHOLD
        t = cfg.THREAT_SCORE_THRESHOLD + cfg.ADAPTIVE_K * math.log(1 + n)
        return round(max(cfg.ADAPTIVE_MIN, min(cfg.ADAPTIVE_MAX, t)), 3)

    @staticmethod
    def _iou(a, b):
        ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = ix * iy
        if not inter:
            return 0.0
        return inter / ((a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter)

    def _occluded(self, dets):
        """A lower-priority object overlapped by a higher-priority one is 'occluded'."""
        out = set()
        for i, a in enumerate(dets):
            for j, b in enumerate(dets):
                if i != j and b["priority"] < a["priority"] and \
                        self._iou(a["bbox"], b["bbox"]) > cfg.OCCLUSION_IOU:
                    out.add(a["key"])
        return out

    @staticmethod
    def _message(o):
        ds = f"{o['distance']:.2f} metres" if o["distance"] is not None else "nearby"
        tc = f", contact in {o['ttc']:.0f} seconds" if o["ttc"] is not None and o["ttc"] < cfg.TTC_WARNING else ""
        if o["tier"] == "DANGER":
            return f"Danger. {o['label']} {o['position']}, {ds}{tc}."
        return f"Warning. {o['label']} {o['position']}, {ds}{tc}."
