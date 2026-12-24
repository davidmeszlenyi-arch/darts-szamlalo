"""Dobásfelismerés: képkülönbség kameránként -> nyíl tengelye -> metszéspont a tábla síkján."""
import math
import threading
import time
from collections import deque
from itertools import combinations, product
import cv2
import numpy as np
from . import board as B
from .calibration import drift


# a sötét árnyalatok széthúzása: fekete mezőn is látszódjon a sötét nyíl
_GAMMA = np.array([255 * (i / 255) ** 0.6 for i in range(256)]).round().astype(np.uint8)


def prep(frame):
    return cv2.LUT(cv2.GaussianBlur(frame, (5, 5), 0), _GAMMA)


def diff_mask(ref, cur, thr):
    """Színes különbség, a globális fényerő-ingadozás kiegyenlítésével."""
    mr, mc = np.median(ref[::16, ::16]), np.median(cur[::16, ::16])
    if mc > 0 and abs(mr / mc - 1) > 0.02:
        cur = cv2.convertScaleAbs(cur, alpha=float(np.clip(mr / mc, 0.7, 1.4)))
    d = cv2.absdiff(ref, cur)
    d = cv2.max(cv2.max(d[:, :, 0], d[:, :, 1]), d[:, :, 2])
    return cv2.threshold(d, thr, 255, cv2.THRESH_BINARY)[1]


def find_axes(mask, cal, limit=3):
    """Egymás után legfeljebb három nyíl ugyanazon a különbségképen (gyors dobásoknál összeérhetnek)."""
    out, m = [], mask.copy()
    for _ in range(limit):
        o = find_axis(m, cal)
        if not o:
            break
        out.append(o)
        cv2.line(m, o["p0"], o["p1"], 0, o["width"])
    return out


def find_axis(mask, cal):
    """Az új nyíl tengelye és hegye egy kamera különbségképén. -> dict vagy None"""
    h, w = mask.shape
    u = w / 1280
    k = lambda s: np.ones((max(1, round(s * u)),) * 2, np.uint8)
    m = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_OPEN, k(2)), cv2.MORPH_CLOSE, k(9))
    n, lb, st, _ = cv2.connectedComponentsWithStats(m)
    ids = [i for i in range(1, n) if st[i, 4] > 60 * u * u]
    if not ids:
        return None
    ids = sorted(ids, key=lambda i: -st[i, 4])[:10]
    parts = []
    for i in ids:
        x, y, ww, hh = st[i, :4]
        ys, xs = np.nonzero(lb[y:y + hh, x:x + ww] == i)
        q = np.c_[xs + x, ys + y].astype(np.float64)
        ev, V = np.linalg.eigh(np.cov((q - q.mean(0)).T) + 1e-6 * np.eye(2))
        parts.append(dict(q=q, c=q.mean(0), dir=V[:, 1], long=4 * math.sqrt(ev[1]), wide=4 * math.sqrt(ev[0])))
    # A nyíl gyakran szétesik (toll, szár, test, hegy). Azt a tengelyt keressük, amire a legtöbb darab felfűzhető.
    hyp = [(p["c"], p["dir"]) for p in parts if p["long"] > 2.5 * p["wide"] and p["long"] > 18 * u]
    for p, q in combinations(parts[:6], 2):
        v = q["c"] - p["c"]
        if 12 * u < np.linalg.norm(v) < 330 * u:
            hyp.append((p["c"], v / np.linalg.norm(v)))
    best = None
    for o, v in hyp:
        nv = np.array([-v[1], v[0]])
        on = []
        for p in parts:
            off = abs((p["c"] - o) @ nv)
            slim = p["long"] > 2.5 * p["wide"] and p["long"] > 18 * u
            if off < 4 * u + 0.12 * p["wide"] and (not slim or abs(p["dir"] @ nv) < 0.17):
                t = (p["q"] - o) @ v
                on.append((t.min(), t.max(), p, slim))
        on.sort(key=lambda t: t[0])
        run, runs = [], []
        for e in on:                            # nagy rés = már nem ugyanaz a nyíl
            if run and e[0] - max(r[1] for r in run) > 75 * u:
                runs.append(run); run = []
            run.append(e)
        if run:
            runs.append(run)
        for run in runs:
            size = sum(len(e[2]["q"]) for e in run) + 25 * u * sum(e[2]["long"] for e in run if e[3])
            if best is None or size > best[0]:
                best = (size, [e[2]["q"] for e in run])
    if best is None:
        return None
    main = np.vstack(best[1])
    if len(main) < 250 * u * u:
        return None
    ctr = main.mean(0)
    axis = np.linalg.eigh(np.cov((main - ctr).T))[1][:, 1]
    for _ in range(3):
        r = main - ctr
        side = np.array([-axis[1], axis[0]])
        t, s = r @ axis, r @ side
        length = np.ptp(t)
        if length < 35 * u:
            return None
        step = max(2.0, 4 * u)
        b = ((t - t.min()) / step).astype(int)
        bt, bs, bw = [], [], []
        for i in range(b.max() + 1):
            q = s[b == i]
            if len(q) >= 2:
                lo, hi = np.percentile(q, [4, 96])
                bt.append(t.min() + (i + .5) * step); bs.append((lo + hi) / 2); bw.append(hi - lo + 1)
        bt, bs, bw = map(np.array, (bt, bs, bw))
        narrow = bw <= max(1.9 * np.percentile(bw, 30), 6 * u)
        if narrow.sum() < 5:
            return None
        c = ctr + bt[:, None] * axis + bs[:, None] * side
        vx, vy, x0, y0 = cv2.fitLine(c[narrow].astype(np.float32), cv2.DIST_HUBER, 0, .001, .001).ravel()
        v = np.array([vx, vy], float)
        axis, ctr = v if v @ axis > 0 else -v, np.array([x0, y0], float)
    if np.ptp(bt[narrow]) < 1.5 * np.percentile(bw, 90) or np.ptp(bt[narrow]) < 25 * u:
        return None                             # csak egy folt (pl. toll), nincs megbízható iránya
    und = cal.undistort(c)
    lx, ly, ax, ay = (float(f) for f in cv2.fitLine((und[narrow] * cal.s).astype(np.float32), cv2.DIST_HUBER, 0, .001, .001).ravel())
    ax, ay = ax / cal.s, ay / cal.s
    line = np.array([-ly, lx, ly * ax - lx * ay])
    wide_t = np.average(bt, weights=bw ** 2)
    ends = [bt[narrow].min(), bt[narrow].max()]
    tip_i = int(np.argmax([abs(e - wide_t) for e in ends]))
    ti = np.argmin(np.abs(bt - ends[tip_i]))
    tu = und[ti] - (line[:2] @ und[ti] + line[2]) * line[:2]
    q = cal.Hi @ np.append(tu, 1)
    nrm, d = cal.line_to_board(line)
    e0, e1 = ctr + axis * (t.min() - 12 * u), ctr + axis * (t.max() + 12 * u)
    return dict(p0=tuple(int(v) for v in e0), p1=tuple(int(v) for v in e1), width=int(max(np.percentile(bw, 98) * 1.35, 14 * u)), n=nrm, d=float(d), tip=q[:2] / q[2] * B.R_DOUBLE_OUT, length=float(length / u))


def _solve(obs, tip_sigma):
    A, y = [], []
    for o in obs:
        A.append(o["n"]); y.append(o["d"])
        if tip_sigma:
            A += [[1 / tip_sigma, 0], [0, 1 / tip_sigma]]
            y += list(o["tip"] / tip_sigma)
    p = np.linalg.lstsq(np.array(A), np.array(y), rcond=None)[0]
    return p, max(abs(o["n"] @ p - o["d"]) for o in obs)


def fuse(obs):
    """Kamerák egyesítése. -> (x, y, bizonytalan)"""
    if len(obs) == 1:
        return (*obs[0]["tip"], True)
    good = lambda g: abs(np.cross(np.append(g[0]["n"], 0), np.append(g[1]["n"], 0))[2])
    tipdist = lambda p, g: float(np.median([np.linalg.norm(o["tip"] - p) for o in g]))
    p, res = _solve(obs, 25)
    low = False
    if len(obs) >= 3 and res > 2.5:         # egy kamera téved: a legkövetkezetesebb pár dönt
        c = []
        for g in combinations(obs, 2):
            if good(g) > 0.25:
                q, r = _solve(g, 25)
                c.append((tipdist(q, g) + 2 * r, q))
        if c:
            p = min(c, key=lambda t: t[0])[1]
        low = True
    elif len(obs) == 2:
        low = good(obs) < 0.25 or res > 2.5
    if tipdist(p, obs) > (6 if len(obs) == 2 else 12):
        low = True
    return float(p[0]), float(p[1]), low


def assign(axes, ncams):
    """axes: kameránként a talált tengelyek. -> [(x, y, bizonytalan, kameraszám)] az összetartozó nyilak"""
    if max((len(a) for a in axes), default=0) <= 1:
        obs = [a[0] for a in axes if a]
        return [(*fuse(obs), len(obs))] if obs else []
    left, out = [list(a) for a in axes], []
    while sum(bool(a) for a in left) >= 2:
        best = None
        for combo in product(*[[None] + a for a in left]):
            obs = [o for o in combo if o]
            if len(obs) < 2:
                continue
            p, res = _solve(obs, 25)
            td = max(np.linalg.norm(o["tip"] - p) for o in obs)
            if res > 4 or td > 25 or math.hypot(*p) > 260:
                continue
            c = res + td / 6 - 4 * len(obs)
            if best is None or c < best[0]:
                best = (c, combo, obs)
        if best is None:
            break
        x, y, low = fuse(best[2])
        out.append((x, y, low or len(best[2]) < min(3, ncams), len(best[2])))
        for a, o in zip(left, best[1]):
            if o:
                a[:] = [q for q in a if q is not o]
    if not out:
        obs = [a[0] for a in axes if a]
        out = [(*fuse(obs)[:2], True, len(obs))]
    return out[:3]


class _View:
    """Egy kamera állapota a felismerőben."""

    def __init__(self, cam, cal, region):
        self.cam, self.cal, (self.mask, self.area) = cam, cal, region
        self.wide = cv2.dilate(self.mask, np.ones((41, 41), np.uint8))
        self.fid, self.half, self.full = -1, None, None
        self.motion, self.hist, self.noise = 0.0, deque(maxlen=90), deque(maxlen=60)
        self.calm, self.since, self.seen = 0, None, 0.0
        self.ref = self.empty = None

    def thr(self, base):
        """Zajos vagy villódzó képnél magasabb a képpontonkénti küszöb."""
        n = float(np.median(self.noise)) if self.noise else 0.0
        return int(min(60, max(base, 2.2 * n + 6)))

    def limit(self):
        """Mekkora mozgás számít nyugalomnak: a kamera saját alapzajához igazodik."""
        floor = float(np.percentile(self.hist, 25)) if len(self.hist) >= 10 else 0.0
        return min(0.02, max(0.0015, 2.5 * floor + 0.0008))

    def update(self, base, now):
        f = self.cam.frame
        if f is None or self.cam.fid == self.fid:
            return False
        if self.seen and now - self.seen > 0.7:         # kiesett egy időre: a régi viszonyítási kép már nem érvényes
            self.ref, self.half, self.calm, self.since = None, None, 0, None
        self.fid, self.seen = self.cam.fid, now
        half = prep(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))
        if self.half is not None and self.half.shape == half.shape == (*self.mask.shape, 3):
            d = cv2.absdiff(self.half, half)
            d = cv2.max(cv2.max(d[:, :, 0], d[:, :, 1]), d[:, :, 2])
            t = self.thr(base)
            self.motion = cv2.countNonZero(cv2.bitwise_and(cv2.threshold(d, t, 255, cv2.THRESH_BINARY)[1], self.mask)) / self.area
            calm = self.motion <= self.limit()
            self.hist.append(self.motion)
            if self.motion < 0.05:          # zajmérés csak nagy mozgás nélkül
                h = np.bincount(d[::4, ::4][self.mask[::4, ::4] > 0], minlength=256).cumsum()
                self.noise.append(int(np.searchsorted(h, 0.995 * h[-1])))
            if calm:
                self.calm += 1
                self.since = self.since or now
            else:
                self.calm, self.since = 0, None
        if self.half is not None and self.half.shape != half.shape:
            self.ref = self.empty = None
        self.half, self.full = half, f
        return True

    def still(self, settle, now):
        return self.calm >= 2 and now - self.since >= settle

    def changed(self, a, base):
        return cv2.countNonZero(cv2.bitwise_and(diff_mask(a, self.half, self.thr(base)), self.mask)) / self.area


class Detector(threading.Thread):
    """Állapotok: off (nincs kalibráció) / ready / hand (kéz vagy kiszedés a táblánál)."""
    MOVED = 2.0     # mm

    def __init__(self, get_cams, settings, on_event):
        super().__init__(daemon=True)
        self.get_cams, self.settings, self.on_event = get_cams, settings, on_event
        self.state, self.count, self.enabled = "off", 0, True
        self._reset = threading.Event(); self._reset.set()
        self.debug = {}
        self.log, self.shots = deque(maxlen=900), deque(maxlen=8)       # hibajelentéshez

    def reset(self):
        """Az aktuális képet veszi üres táblának."""
        self._reset.set()

    def _set(self, s):
        if s != self.state:
            self.state = s
            self.on_event("state", None)

    def note(self, what, V=None, **k):
        """Esemény feljegyzése; V megadásakor az előtte-utána képekkel együtt."""
        self.log.append((round(time.time(), 2), what, k))
        if V:
            self.shots.append((round(time.time(), 2), what, k, {s: (v.ref[0], v.full) for s, v in V.items() if v.ref}))

    def run(self):
        while True:
            try:
                self._loop()
            except Exception as e:      # a felismerés hibája ne állítsa le a számlálót
                import traceback; traceback.print_exc()
                self.on_event("error", str(e))
                self.note("hiba", error=traceback.format_exc()[-1500:])
                self._reset.set()
                time.sleep(1)

    def _watch(self, s, mm, suspect):
        if mm is None:
            return
        suspect[s] = suspect.get(s, 0) + 1 if mm > self.MOVED else 0
        if suspect[s] == 0 or suspect[s] == 2:                           # két egymás utáni mérés kell a riasztáshoz
            self.on_event("moved", dict(cam=s, mm=round(mm, 1) if suspect[s] else None))

    def _region(self, cal, shape):
        """A tábla területe, fél felbontáson."""
        m = np.zeros((shape[0] // 2, shape[1] // 2), np.uint8)
        p = cal.project(B.polar(np.full(72, 205.0), np.arange(72) * 5.0)) / 2
        cv2.fillPoly(m, [p.astype(np.int32)], 255)
        return m, float(cv2.countNonZero(m)) or 1.0

    def _spread(self, v, base):
        """A változás hány szektorra terjed ki a 12-ből? Nyílnál kevés, meglökött kameránál szinte mind."""
        ys, xs = np.nonzero(cv2.bitwise_and(diff_mask(v.ref[1], v.half, v.thr(base)), v.mask)[::3, ::3])
        if len(xs) < 30:
            return 0
        q = v.cal.unproject(np.c_[xs, ys] * 6.0)
        n = np.bincount(((np.degrees(np.arctan2(q[:, 0], -q[:, 1])) % 360) // 30).astype(int), minlength=12)
        return int((n > 0.02 * len(xs)).sum())

    def _loop(self):
        V, key, hand_since, last_check, suspect, last_log, ms = {}, None, 0, 0, {}, 0, 0.0
        while True:
            cams = {c.slot: (c, c.calib) for c in self.get_cams() if c.calib is not None}
            if not self.enabled or not any(c.frame is not None for c, _ in cams.values()):
                self._set("off")
                time.sleep(0.2)
                continue
            nk = tuple((s, id(c), id(cal)) for s, (c, cal) in sorted(cams.items()))
            if nk != key or self._reset.is_set():
                self._reset.clear()
                key, self.count, suspect = nk, 0, {}
                V = {}
            for s, (c, cal) in cams.items():                             # a később éledő kamera menet közben csatlakozik
                f = c.frame
                if s not in V and f is not None:
                    V[s] = _View(c, cal, self._region(cal, f.shape))
            if self.state == "off":
                self._set("ready")
            st, now = self.settings, time.time()
            base = int(st["threshold"])
            if not any([v.update(base, now) for v in V.values()]):
                time.sleep(0.004)
                continue
            # egy lassú vagy elakadt kamera nem tarthatja fel a többit
            live = {s: v for s, v in V.items() if v.half is not None and now - v.seen < 0.7}
            if not live:
                continue
            for s, v in list(live.items()):                              # új vagy visszatért kamera: előbb viszonyítási kép kell
                if v.ref is None:
                    if v.still(st["settle"], now):
                        v.ref = (v.full, v.half)
                        v.empty = v.empty or v.ref
                        self.note("kamera bekapcsolódott", cam=s + 1)
                    del live[s]
            if not live:
                last_check = 0
                continue
            still = all(v.still(st["settle"], now) for v in live.values())
            vs = {s: v.changed(v.ref[1], base) for s, v in live.items()}
            arr = np.array(list(vs.values()))
            ms = 0.9 * ms + 0.1 * (time.time() - now) * 1000
            self.debug = dict(motion=round(max(v.motion for v in live.values()), 4), limit=round(max(v.limit() for v in live.values()), 4),
                              change=[round(float(a), 4) for a in arr], still=still, ms=round(ms, 1))
            if now - last_log > 0.1:
                last_log = now
                self.log.append((round(now, 2), self.state, dict(n=self.count, still=still, ms=round(ms, 1), cams={s: (round(v.motion, 4), round(v.limit(), 4), v.thr(base), round(float(vs[s]), 4), v.fid) for s, v in live.items()})))
            if np.median(arr) > st["hand"]:
                if self.state != "hand":
                    hand_since = now
                self._set("hand")
            if not still:
                continue
            mn, need = st["min_change"], min(2, len(live))

            def take():
                for v in live.values():
                    v.ref = (v.full, v.half)

            if self.count:
                vs_empty = np.array([v.changed(v.empty[1], base) for v in live.values()])
                if (vs_empty < mn).all():                                # kiszedték a nyilakat
                    take()
                    for v in live.values():
                        v.empty = v.ref
                    self.count = 0
                    self._set("ready")
                    self.note("kiszedve")
                    self.on_event("cleared", None)
                    continue
            if (arr > mn).sum() < need and arr.max() < 4 * mn:
                if self.state == "hand":                                 # a kéz elment, semmi sem változott
                    self._set("ready")
                if (arr < mn / 3).all():                                 # lassú fényváltozás követése
                    for v in live.values():
                        g = cv2.addWeighted(v.ref[1], .95, v.half, .05, 0)
                        v.ref = (v.ref[0], g)
                        if not self.count:
                            v.empty = v.ref
                    if not self.count and self.state == "ready" and now - last_check > 4:
                        last_check = now                                 # üres tábla: a helyén van-e még minden kamera?
                        for s, v in live.items():
                            self._watch(s, drift(v.full, v.cal), suspect)
                continue
            if self.count:
                was = np.median([cv2.countNonZero(cv2.bitwise_and(diff_mask(v.empty[1], v.ref[1], v.thr(base)), v.mask)) / v.area for v in live.values()])
                if np.median(vs_empty) < 0.8 * was:                      # csak egy részét szedték ki
                    if self.state != "hand":
                        hand_since = now
                    self._set("hand")
                    self.note("részben kiszedve", V)
                    take()
                    continue
            if self.state == "hand" and self.count:                      # kiszedés közben, üres tábláig nem számolunk dobást
                if now - hand_since > 20:
                    take(); self._set("ready")
                continue
            if np.median(arr) > st["hand"]:
                if now - hand_since > 8:                                 # tartósan megváltozott a kép
                    self.note("tartós változás", V)
                    take()
                    for v in live.values():
                        v.empty = v.ref
                    self._set("ready")
                continue
            bumped = False
            for s, v in live.items():                                    # meglökött kamera: az egész képen változás
                if vs[s] > 2 * mn and self._spread(v, base) >= 9:
                    mm = drift(v.full, v.cal)
                    if mm is not None and mm > self.MOVED:
                        bumped = True
                        self.on_event("moved", dict(cam=s, mm=round(mm, 1)))
            if bumped:
                self.note("elmozdult kamera", V)
                take()
                if not self.count:
                    for v in live.values():
                        v.empty = v.ref
                self._set("ready")
                continue
            axes = []
            for s, v in live.items():
                m = diff_mask(prep(v.ref[0]), prep(v.full), v.thr(base))
                axes.append(find_axes(cv2.bitwise_and(m, cv2.resize(v.wide, (m.shape[1], m.shape[0]), interpolation=cv2.INTER_NEAREST)), v.cal))
            axes = [[o for o in a if np.linalg.norm(o["tip"]) < 400] for a in axes]
            found = [d for d in assign(axes, len(live)) if math.hypot(d[0], d[1]) <= 300]
            seen = [len(a) for a in axes]
            if len(live) > 1 and sum(map(bool, axes)) == 1 and max(o["length"] for a in axes for o in a) < 60:
                found = []
            if not found:
                if arr.max() > 4 * mn:                                   # volt dobás, de nem mérhető: jelöljük, hogy kézzel pótolható legyen
                    self.count += 1
                    self.note("nem mérhető", V, axes=seen, change=self.debug["change"])
                    self.on_event("dart", dict(n=0, m=0, x=None, y=None, low=True, cams=sum(map(bool, axes))))
                else:
                    self.note("kihagyva", V, axes=seen, change=self.debug["change"])
                take(); self._set("ready")
                continue
            hits = []
            for x, y, low, k in found:
                n, mul = B.score_at(x, y)
                low = bool(low or (len(live) > 1 and k < 2) or B.wire_distance(x, y) < 0.7)
                hits.append(dict(n=n, m=mul, x=round(x, 1), y=round(y, 1), low=low, cams=k))
            self.note("dobás", V, hits=hits, axes=seen, change=self.debug["change"])
            take(); self._set("ready")
            for h in hits:
                self.count += 1
                self.on_event("dart", h)
