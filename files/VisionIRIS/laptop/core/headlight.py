"""
headlight.py — turns assessed objects into three segment brightness levels (IRIS).

Segment order is image order: left, centre, right. Dimming is instant (glare
protection first); recovery waits HOLD_S then ramps at RELEASE_PER_S.
"""
import config as cfg

SEG  = {"left": 0, "centre": 1, "right": 2}
RANK = {"NONE": 0, "INFO": 1, "WARNING": 2, "DANGER": 3}


class HeadlightLogic:
    def __init__(self):
        self.reset()

    def reset(self):
        self.levels = [100.0, 100.0, 100.0]
        self._hold  = [0.0, 0.0, 0.0]
        self._t     = None

    def target(self, objects):
        tgt, worst = [100.0] * 3, "NONE"
        for o in objects:
            if o["label"] not in cfg.DIM_CLASSES or o["frames_seen"] < cfg.CONFIRM_FRAMES:
                continue
            lvl = cfg.DIM_LEVELS.get(o["tier"], 100)
            if lvl >= 100:
                continue
            i = SEG[o["position"]]
            tgt[i] = min(tgt[i], lvl)
            for j in (i - 1, i + 1):                      # soft spill onto neighbours
                if 0 <= j < 3:
                    tgt[j] = min(tgt[j], 100 - (100 - lvl) * cfg.SPILL)
            if RANK[o["tier"]] > RANK[worst]:
                worst = o["tier"]
        return tgt, worst

    def update(self, objects, now):
        """-> ([left, centre, right] ints 0..100, worst tier among dimming objects)"""
        tgt, worst = self.target(objects)
        dt, self._t = (0.0 if self._t is None else now - self._t), now
        for i in range(3):
            if tgt[i] <= self.levels[i]:
                self.levels[i] = tgt[i]
                if tgt[i] < 100:
                    self._hold[i] = now + cfg.HOLD_S
            elif now >= self._hold[i]:
                self.levels[i] = min(tgt[i], self.levels[i] + cfg.RELEASE_PER_S * dt)
        return [int(round(v)) for v in self.levels], worst
