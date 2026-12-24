"""Dobásfelismerés: képkülönbség kameránként -> nyíl tengelye -> metszéspont a tábla síkján."""
import math
import threading
import time
from collections import deque
from itertools import combinations, product
import cv2
import numpy as np
from . import board as B
from .calibration import drift, follow


# a sötét árnyalatok széthúzása: fekete mezőn is látszódjon a sötét nyíl
_GAMMA = np.array([255 * (i / 255) ** 0.6 for i in range(256)]).round().astype(np.uint8)


TIPLEN = 24     # a hegy hossza a képen (px, 1280 széles képnél)


def prep(frame):
    return cv2.LUT(cv2.GaussianBlur(frame, (5, 5), 0), _GAMMA)


_XY = np.stack(np.meshgrid(np.linspace(-1, 1, 32), np.linspace(-1, 1, 18)), -1).reshape(-1, 2)
_PLANE = np.c_[np.ones(len(_XY)), _XY]


def light(ref, cur):
    """A megvilágítás lassan változó különbsége (sík), kiugró értékek - nyíl, kéz - nélkül becsülve. None: nincs érdemi eltérés."""
    a = cv2.resize(ref, (32, 18), interpolation=cv2.INTER_AREA).reshape(-1, 3).mean(1)
    b = cv2.resize(cur, (32, 18), interpolation=cv2.INTER_AREA).reshape(-1, 3).mean(1)
    ok = (a > 25) & (b > 5)
    if ok.sum() < 100:
        return None
    y, X = np.log(a[ok] / b[ok]), _PLANE[ok]
    p = np.array([np.median(y), 0.0, 0.0])
    for _ in range(5):
        e = np.abs(y - X @ p)
        w = 1 / (1 + (e / max(0.006, 1.5 * np.median(e))) ** 2) ** 2
        p = np.linalg.solve((X * w[:, None]).T @ X + 1e-6 * np.eye(3), (X * w[:, None]).T @ y)
    if np.abs(p).sum() < 0.012 or np.abs(p).sum() > 0.5:
        return None
    return p


def diff_mask(ref, cur, thr, plane=False):
    """Színes különbség. Friss viszonyítási képnél elég az egyszerű fényerő-kiegyenlítés;
    plane: régebbi (üres tábla) képnél a megvilágítás térbeli eltérését is kiegyenlíti."""
    if not plane:
        mr, mc = np.median(ref[::16, ::16]), np.median(cur[::16, ::16])
        p = np.array([math.log(np.clip(mr / mc, 0.7, 1.4)), 0.0, 0.0]) if mr > 0 and mc > 0 and abs(mr / mc - 1) > 0.02 else None
    else:
        p = light(ref, cur)
    if p is not None:
        if np.abs(p[1:]).sum() < 0.01:
            cur = cv2.convertScaleAbs(cur, alpha=float(math.exp(p[0])))
        else:
            g = cv2.resize(np.exp(_PLANE @ p).reshape(18, 32).astype(np.float32), (cur.shape[1], cur.shape[0]), interpolation=cv2.INTER_LINEAR)
            cur = cv2.multiply(cur, cv2.merge([g, g, g]), dtype=cv2.CV_8U)
    d = cv2.absdiff(ref, cur)
    d = cv2.max(cv2.max(d[:, :, 0], d[:, :, 1]), d[:, :, 2])
    return cv2.threshold(d, thr, 255, cv2.THRESH_BINARY)[1]


def align(ref, cur):
    """A néhány képpontnyit elmozdult kép visszaigazítása a viszonyítási képhez."""
    a, b = (cv2.cvtColor(i, cv2.COLOR_BGR2GRAY).astype(np.float32) for i in (ref, cur))
    (dx, dy), conf = cv2.phaseCorrelate(a, b, cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F))
    if conf < 0.1 or max(abs(dx), abs(dy)) > 12 or max(abs(dx), abs(dy)) < 0.15:
        return cur
    return cv2.warpAffine(cur, np.float32([[1, 0, -dx], [0, 1, -dy]]), (cur.shape[1], cur.shape[0]), borderMode=cv2.BORDER_REPLICATE)


def find_axes(mask, cal, limit=3, wide=1.35):
    """Egymás után legfeljebb három nyíl ugyanazon a különbségképen (gyors dobásoknál összeérhetnek)."""
    out, m = [], mask.copy()
    for _ in range(limit):
        o = find_axis(m, cal)
        if not o:
            break
        out.append(o)
        cv2.line(m, o["p0"], o["p1"], 0, max(1, int(o["width"] * wide)))
    return out


def all_axes(mask, cal, limit=4):
    """Több, egymást takaró nyíl: többféle szétválasztás minden eltérő tengelye. A kamerák összevetése választ közülük."""
    out = []
    for wide in (1.35, 0.8, 0.5):
        for o in find_axes(mask, cal, limit, wide):
            if not any(abs(o["n"] @ q["n"]) > 0.996 and np.linalg.norm(o["tip"] - q["tip"]) < 9 for q in out):
                out.append(o)
    return out[:7]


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
    # a tengely a hegy látható végén menjen át: takart nyílnál a test egyik széle elhúzná
    near = narrow & (np.abs(bt - ends[tip_i]) <= TIPLEN * u)
    if near.sum() >= 2:
        line[2] -= float(np.median(und[near] @ line[:2] + line[2]))
    tu = und[ti] - (line[:2] @ und[ti] + line[2]) * line[:2]
    q = cal.Hi @ np.append(tu, 1)
    nrm, d = cal.line_to_board(line)
    e0, e1 = ctr + axis * (t.min() - 12 * u), ctr + axis * (t.max() + 12 * u)
    nt = bt[narrow]
    return dict(cal=cal, mid=ctr + axis * nt.mean(), span=float(max(np.ptp(nt), 20 * u)), p0=tuple(int(v) for v in e0), p1=tuple(int(v) for v in e1), width=int(max(np.percentile(bw, 98) * 1.0, 14 * u)), n=nrm, d=float(d), tip=q[:2] / q[2] * B.R_DOUBLE_OUT, length=float(length / u))


def _solve(obs, tip_sigma):
    """Súlyozott metszéspont. Minél rövidebb és minél távolabbi darabot látunk a nyílból, annál bizonytalanabb a tengelye a hegynél."""
    w = np.ones(len(obs))
    for it in range(3):
        A, y = [], []
        for o, k in zip(obs, w):
            A.append(o["n"] * k); y.append(o["d"] * k)
            A += [[1 / tip_sigma, 0], [0, 1 / tip_sigma]]
            y += list(o["tip"] / tip_sigma)
        p = np.linalg.lstsq(np.array(A), np.array(y), rcond=None)[0]
        if it < 2 and np.abs(p).max() < 400:
            w = np.array([1 / math.sqrt(1 + 12 * (np.linalg.norm(o["cal"].project([p])[0] - o["mid"]) / o["span"]) ** 2) for o in obs])
            w = w / w.max()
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
        if any(math.hypot(x - q[0], y - q[1]) < 5 for q in out):        # ugyanaz a nyíl még egyszer
            for a, o in zip(left, best[1]):
                if o:
                    a[:] = [q for q in a if q is not o]
            continue
        out.append((x, y, low or len(best[2]) < min(3, ncams), len(best[2])))
        for a, o in zip(left, best[1]):
            if o:
                a[:] = [q for q in a if q is not o]
    if not out:
        obs = [a[0] for a in axes if a]
        out = [(*fuse(obs)[:2], True, len(obs))]
    return out[:3]


_K3 = np.ones((3, 3), np.uint8)


class Deflicker:
    """Villódzó lámpa és ugráló expozíció kiegyenlítése. A redőnyzár miatt a villódzás vízszintes sávokban vonul végig a képen,
    ezért soronként hasonlítjuk a fényerőt a nyugalmi átlaghoz. A tábla sorainak mediánja számít: egy nyíl nem torzítja."""
    W, H = 64, 90

    def __init__(self, mask):
        self.mask = cv2.resize(mask, (self.W, self.H), interpolation=cv2.INTER_NEAREST) > 0
        self.anchor, self.gain, self.lost = None, np.ones(self.H, np.float32), 0
        self.amount = deque(maxlen=60)

    def level(self):
        """A villódzás mértéke: ennyit ugrál a fényerő két kép között (0.05 = 5%)."""
        return float(np.median(self.amount)) if len(self.amount) >= 20 else 0.0

    def __call__(self, f):
        t = cv2.cvtColor(cv2.resize(f, (self.W, self.H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        if self.anchor is None:
            self.anchor = t
            return None
        ok = self.mask & (self.anchor > 14) & (t > 8) & (t < 250) & (self.anchor < 250)
        if ok.sum() < 200:
            return None
        r = np.where(ok, np.log(self.anchor / np.maximum(t, 1)), np.nan)
        whole = float(np.nanmedian(r))
        rows = np.nonzero(ok.sum(1) >= 10)[0]
        m = np.nanmedian(r[rows], 1)
        # Fényváltozásnál egy soron belül minden mező ugyanannyival világosabb; kéznél, elmozdult képnél nem: azt a sort kihagyjuk.
        good = np.nanmedian(np.abs(r[rows] - m[:, None]), 1) < 0.05
        if good.mean() < 0.6:
            self.lost += 1
            if self.lost > 90:
                self.anchor, self.lost = t, 0
            return None
        if abs(whole) > 0.80:                                           # fel- vagy lekapcsolt lámpa: új alap
            self.anchor = t
            return None
        g = np.interp(np.arange(self.H), rows[good], m[good]).astype(np.float32)
        g = cv2.GaussianBlur(np.pad(g, 4, mode="edge").reshape(-1, 1), (1, 7), 0).ravel()[4:-4]
        if good.mean() < 0.97:
            return self._use(np.clip(g, -.9, .9))
        self.lost = 0
        self.anchor += 0.003 * (t - self.anchor)
        self.amount.append(float(np.abs(g - np.log(self.gain)).max()))
        return self._use(np.clip(g, -.9, .9))

    def _use(self, g):
        self.gain = np.exp(g)
        return self.gain if np.abs(g).max() > 0.006 else None

    @staticmethod
    def apply(f, gain):
        if gain is None:
            return f
        g = cv2.resize(gain.reshape(-1, 1), (1, f.shape[0]), interpolation=cv2.INTER_LINEAR)
        return cv2.multiply(f, cv2.merge([cv2.repeat(g, 1, f.shape[1])] * 3), dtype=cv2.CV_8U)


class _View:
    """Egy kamera állapota a felismerőben."""

    def __init__(self, cam, cal, region):
        self.cam, self.cal, (self.mask, self.area) = cam, cal, region
        self.wide = cv2.dilate(self.mask, np.ones((41, 41), np.uint8))
        self.fid, self.half, self._raw, self._gain = -1, None, None, None
        self.flick = Deflicker(self.mask)
        self.motion, self.hist, self.noise = 0.0, deque(maxlen=90), deque(maxlen=60)
        self.calm, self.since, self.seen = 0, None, 0.0
        self.ref = self.empty = None
        self.wait = None
        self.vals = deque(maxlen=12)           # (idő, változás a viszonyítási képhez képest)
        self.gap, self.seq = False, 0          # seq: melyik közös állapothoz tartozik a viszonyítási kép

    @property
    def full(self):
        """A teljes felbontású kép, kiegyenlített fénnyel (csak akkor számoljuk ki, ha kell)."""
        if self._gain is not None:
            self._raw, self._gain = Deflicker.apply(self._raw, self._gain), None
        return self._raw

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
            self.gap, self.half, self.calm, self.since = True, None, 0, None
        self.fid, self.seen = self.cam.fid, now
        gain = self.flick(f)
        half = prep(Deflicker.apply(cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), gain))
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
        self.half, self._raw, self._gain = half, f, gain
        return True

    def still(self, settle, now):
        return self.calm >= 3 and now - self.since >= settle

    def changed(self, a, base):
        return cv2.countNonZero(cv2.bitwise_and(diff_mask(a, self.half, self.thr(base)), self.mask)) / self.area

    def solid(self, a, b, base):
        """A változás területe. A hajszálvékony csíkok (picit elmozdult tábla vagy kamera élei) nem számítanak."""
        m = cv2.bitwise_and(diff_mask(a, b, self.thr(base), True), self.mask)
        m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_CLOSE, _K3), cv2.MORPH_OPEN, _K3)
        return cv2.countNonZero(m) / self.area

    def steady(self, settle, mn, now):
        """Zajos kameránál is nyugalom: a változás mértéke egy ideje állandó."""
        h = [x for t, x in self.vals if now - t <= max(0.3, 2 * settle)]
        return len(h) >= 4 and self.motion < 0.03 and max(h) - min(h) <= max(mn / 2, 0.2 * max(h))


class Detector(threading.Thread):
    """Állapotok: off (nincs kalibráció) / ready / hand (kéz vagy kiszedés a táblánál)."""
    MOVED = 2.0     # mm

    def __init__(self, get_cams, settings, on_event):
        super().__init__(daemon=True)
        self.get_cams, self.settings, self.on_event = get_cams, settings, on_event
        self.state, self.count, self.enabled = "off", 0, True
        self._reset = threading.Event(); self._reset.set()
        self.debug, self._sync, self.flicker, self.flickers = {}, None, {}, set()
        self.full = False       # a játék szerint megvan a kör mindhárom nyila: csak a kiszedést figyeljük
        self.missed, self.turns = 0, {}         # turns: {(kamera, elforgatás): hány dobás utal rá}
        self._game, self.skip = None, False     # skip: a játék már továbblépett, a kiszedés nem léptet még egyet
        self.why, self.failed = None, None      # miért nem mér (a kijelzőnek)
        self.fallen = 0         # a körben kiesett nyilak
        self.touched = False    # járt-e kéz a táblánál a legutóbbi üres tábla óta
        self.seq, self.unsure = 0, False        # unsure: lehet a táblán be nem számolt nyíl
        self.board = []         # a legutóbbi üres tábla óta mért nyilak helye
        self.log, self.shots = deque(maxlen=900), deque(maxlen=8)       # hibajelentéshez

    def reset(self):
        """Az aktuális képet veszi üres táblának."""
        self._reset.set()

    def sync(self, n, moved_on=False):
        """A játék állása kézzel változott: ennyi nyíl van a mostani körben. moved_on: már a következő játékos jön."""
        self._game = (n, moved_on)

    def resync(self, known):
        """Rendezés kérése. known: a mostani körben már beírt dobások (lista vagy azt adó függvény)."""
        self._sync = (time.time(), known if callable(known) else lambda: known)

    @staticmethod
    def _vs_empty(live, base):
        return np.array([v.solid(v.empty[1], align(v.empty[1], v.half), base) if v.empty[1].shape == v.half.shape else 1.0 for v in live.values()])

    def _axes(self, live, a, b, base, find=find_axes):
        """Nyíltengelyek kameránként az a -> b képpár (függvények: nézet -> (teljes, fél) kép) különbségén."""
        out = []
        for v in live.values():
            m = diff_mask(prep(a(v)[0]), prep(b(v)[0]), v.thr(base), a(v) is v.empty)
            m = cv2.bitwise_and(m, cv2.resize(v.wide, (m.shape[1], m.shape[0]), interpolation=cv2.INTER_NEAREST))
            out.append([o for o in find(m, v.cal) if np.linalg.norm(o["tip"]) < 400])
        return out

    def _is_empty(self, live, ve, base):
        """Üres-e a tábla? Kis eltérés (elmozdult tábla, más fény) megengedett, ha nyíl sehol nem látszik."""
        mn = self.settings["min_change"]
        if np.median(ve) < mn and ve.max() < 4 * mn:
            return True
        if any(v.empty[0].shape != v.full.shape for v in live.values()):
            return False
        found = assign(self._axes(live, lambda v: v.empty, lambda v: (align(v.empty[0], v.full), None), base), len(live))
        return not any(k >= min(2, len(live)) and math.hypot(x, y) <= 230 for x, y, _, k in found)

    def _resync(self, live, known, base, total):
        """A tábla mostani képe az üres táblához mérve: üres-e, és van-e rajta még be nem írt nyíl?"""
        mn = self.settings["min_change"]
        ve = self._vs_empty(live, base)
        self.note("rendezés", {s: v for s, v in live.items() if v.ref}, known=len(known), change=ve.round(4).tolist())
        res = dict(added=0, empty=False, unclear=False, cams=len(live), total=total)
        self.seq += 1
        for v in live.values():
            v.ref, v.seq = (v.full, v.half), self.seq
        self.count, was_unsure = len(known), self.unsure
        if self._is_empty(live, ve, base):
            res["empty"] = True
            self.count, self.board, self.unsure, self.fallen = 0, [], False, 0
            for v in live.values():
                v.empty = v.ref
            force, self.touched, self.skip = (self.touched or was_unsure) and not self.skip, False, False
            self.on_event("cleared", dict(force=force))
        elif len(known) < 3:
            axes = []
            for v in live.values():
                m = diff_mask(prep(v.empty[0]), prep(v.full), v.thr(base))
                a = all_axes(cv2.bitwise_and(m, cv2.resize(v.wide, (m.shape[1], m.shape[0]), interpolation=cv2.INTER_NEAREST)), v.cal, 4)
                axes.append([o for o in a if np.linalg.norm(o["tip"]) < 400])
            found = [f for f in assign(axes, len(live)) if math.hypot(f[0], f[1]) <= 230 and (f[3] >= 2 or len(live) == 1)]
            for d in known:                                              # a már beírtak kipárosítása: hely szerint, kézzel beírtnál mező szerint
                if not found:
                    break
                if d.get("x") is not None:
                    k = min(range(len(found)), key=lambda i: math.hypot(found[i][0] - d["x"], found[i][1] - d["y"]))
                else:
                    k = next((i for i, f in enumerate(found) if B.score_at(f[0], f[1]) == (d["n"], d["m"])), None)
                    k = 0 if k is None else k
                found.pop(k)
            # amit korábban mértünk, de nincs beírva: csak akkor pótoljuk, ha a helyén most is van valami
            seen = list(self.board)
            for d in known:
                if seen:
                    if d.get("x") is not None:
                        k = min(range(len(seen)), key=lambda i: math.hypot(seen[i][0] - d["x"], seen[i][1] - d["y"]))
                        if math.hypot(seen[k][0] - d["x"], seen[k][1] - d["y"]) > 8:
                            continue
                    else:
                        k = next((i for i, f in enumerate(seen) if B.score_at(f[0], f[1]) == (d["n"], d["m"])), None)
                        if k is None:
                            continue
                    seen.pop(k)
            for q in seen:
                k = next((i for i, f in enumerate(found) if math.hypot(q[0] - f[0], q[1] - f[1]) < 8), None)
                if k is not None:                                        # a dobáskori mérés pontosabb
                    found[k] = (*q[:2], *found[k][2:])
                    continue
                hit = 0
                for v in live.values():
                    px = v.cal.project([q[:2]])[0] / 2
                    m = np.zeros(v.half.shape[:2], np.uint8)
                    cv2.circle(m, (int(px[0]), int(px[1])), 7, 255, -1)
                    hit += cv2.countNonZero(cv2.bitwise_and(diff_mask(v.empty[1], v.half, v.thr(base)), m)) >= 6
                if hit >= min(2, len(live)):
                    found.append((q[0], q[1], True, hit))
            if self.board:                                               # ha van dobáskori mérés, csak az számít; különben a képen talált jelölt
                sure = [f for f in found if any(math.hypot(f[0] - q[0], f[1] - q[1]) < 1 for q in self.board)]
                found = sure or [f for f in found if all(math.hypot(f[0] - q[0], f[1] - q[1]) > 15 for q in self.board)][:1]
            for x, y, _, c in found[:3 - len(known)]:
                if not any(math.hypot(x - q[0], y - q[1]) < 8 for q in self.board):
                    self.board.append((x, y, None))
                n, mul = B.score_at(x, y)
                self.count += 1
                res["added"] += 1
                self.on_event("dart", dict(n=n, m=mul, x=round(x, 1), y=round(y, 1), low=True, cams=c))
        self._set("ready")
        self.on_event("synced", res)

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
                self.failed = (time.time(), f"{type(e).__name__}: {e}")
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
        q = q[np.hypot(q[:, 0], q[:, 1]) > 90]                           # középen egyetlen nyíl is sok szektort érint
        if len(q) < 30:
            return 0
        n = np.bincount(((np.degrees(np.arctan2(q[:, 0], -q[:, 1])) % 360) // 30).astype(int), minlength=12)
        return int((n > 0.02 * len(q)).sum())

    def _loop(self):
        V, key, hand_since, last_check, suspect, last_log, ms = {}, None, 0, 0, {}, 0, 0.0
        hist, last_hist, pend, major, shift = deque(maxlen=14), 0, None, None, {}
        busy0, peak, fall, trial = None, 0.0, None, None
        while True:
            cams = {c.slot: (c, c.calib) for c in self.get_cams() if c.calib is not None}
            if not self.enabled or not any(c.frame is not None for c, _ in cams.values()):
                self._set("off")
                time.sleep(0.2)
                continue
            nk = tuple((s, cal.H.tobytes(), cal.k) for s, (c, cal) in sorted(cams.items()))
            if nk != key or self._reset.is_set():
                self._reset.clear()
                key, self.count, suspect = nk, 0, {}
                V, self.board, self.unsure, self.touched, self.fallen, self.skip = {}, [], False, False, 0, False
                hist.clear()
            for s, (c, _) in cams.items():                               # újranyitott kamera: a korábbi üres tábla képe érvényes marad
                if s in V and V[s].cam is not c:
                    V[s].cam, V[s].fid = c, -1
            for s, (c, cal) in cams.items():                             # a később éledő kamera menet közben csatlakozik
                f = c.frame
                if s not in V and f is not None:
                    V[s] = _View(c, cal, self._region(cal, f.shape))
            if self.state == "off":
                self._set("ready")
            if self._game:
                (n, moved_on), self._game = self._game, None
                if n < self.count:
                    self.unsure, self.count = True, n                    # a táblában maradhatott nyíl
                    if moved_on:
                        self.skip = True
                    if not n:
                        self.board, self.fallen = [], 0
            st, now = self.settings, time.time()
            base = int(st["threshold"])
            if not any([v.update(base, now) for v in V.values()]):
                time.sleep(0.004)
                continue
            # egy lassú vagy elakadt kamera nem tarthatja fel a többit
            live = {s: v for s, v in V.items() if v.half is not None and now - v.seen < 0.7}
            if not live:
                continue
            for s, v in live.items():                                    # akadozás után: ha közben nem történt semmi, a régi kép még jó
                if v.gap:
                    v.gap = False
                    if v.ref and v.seq != self.seq:
                        v.ref = None
            for s, v in list(live.items()):                              # új vagy visszatért kamera: előbb viszonyítási kép kell
                if v.ref is None:
                    v.wait = v.wait or now
                    if v.still(st["settle"], now) or (now - v.wait > 2.5 and v.motion < 0.1):     # nyugtalan képnél sem várunk örökké
                        v.wait = None
                        v.ref, v.seq = (v.full, v.half), self.seq
                        if v.empty is None:
                            v.empty = v.ref
                        elif not self.count and v.empty[1].shape == v.half.shape and v.changed(v.empty[1], base) > 2 * st["min_change"]:
                            self.unsure = True
                        self.note("kamera bekapcsolódott", cam=s + 1)
                    del live[s]
            if not live:
                last_check = 0
                continue
            mn, need = st["min_change"], min(2, len(live))
            vs = {s: v.changed(v.ref[1], base) for s, v in live.items()}
            arr = np.array(list(vs.values()))
            for s, v in live.items():
                v.vals.append((now, vs[s]))
            late = bool(pend and now - pend > 1.2) or self.state == "hand"          # sokáig nincs nyugalom: engedékenyebb mérce
            restless = {s for s, v in live.items() if not (v.still(st["settle"], now) or (late and v.steady(st["settle"], mn, now)))}
            calm = [s not in restless for s in live]
            major = (major or now) if sum(calm) >= need else None
            still = all(calm) or (late and major is not None and now - major >= 0.5)
            forced = not still and self.state == "measure" and pend and now - pend > 1.8 and np.median([v.motion for v in live.values()]) < 0.08
            if forced:                                                   # egyik kép sem nyugszik meg (villódzó fény): így is mérünk
                still, restless = True, set()
            noisy = float(np.median([v.thr(base) for v in live.values()]))
            self.why = "Kevés a fény, vagy villódzik: a kamerák képe nagyon zajos." if noisy >= 45 and self.state != "hand" and not self.touched and self.count < 3 else None
            everyone = live
            if still and restless and not self._sync:                    # egyetlen nyugtalan kamera nem tarthatja fel a mérést: most kimarad
                live = {s: v for s, v in live.items() if s not in restless}
                arr = np.array([vs[s] for s in live])
            if self._sync:
                t0, known = self._sync
                if (still and len(live) == len(cams)) or now - t0 > 5:
                    self._sync = None
                    self._resync(live, list(known()), base, len(cams))
                    hist.clear()
                continue
            self.flicker = {s: round(v.flick.level(), 3) for s, v in live.items()}
            self.flickers = {s for s, x in self.flicker.items() if x >= (0.025 if s in self.flickers else 0.04)}
            ms = 0.9 * ms + 0.1 * (time.time() - now) * 1000
            self.debug = dict(motion=round(max(v.motion for v in live.values()), 4), limit=round(max(v.limit() for v in live.values()), 4),
                              change=[round(float(a), 4) for a in arr], still=still, ms=round(ms, 1))
            if now - last_log > 0.1:
                last_log = now
                self.log.append((round(now, 2), self.state, dict(n=self.count, still=still, ms=round(ms, 1), cams={s: (round(v.motion, 4), round(v.limit(), 4), v.thr(base), round(float(vs[s]), 4), v.fid) for s, v in live.items()})))

            def take():
                self.seq += 1
                hist.clear()
                for s, v in everyone.items():
                    v.ref, v.seq = (v.full, v.half) if s in live or v.motion < 0.03 else None, self.seq      # a kimaradónak új viszonyítási kép kell majd
                    v.vals.clear()
            dartlike = (arr > mn).sum() >= need or arr.max() >= 4 * mn
            if np.median(arr) > st["hand"]:
                if self.state != "hand":
                    hand_since = now
                    self._before_hand(hist, live, base, now)             # ami a kéz előtt már a táblában volt, de még nem számoltuk be
                self.touched = True
                self._set("hand")
            elif self.state != "hand" and now - last_hist > 0.12:
                last_hist = now
                hist.append((now, arr, {s: (v.full, v.half) for s, v in live.items()}))
            if not still:
                busy0 = busy0 or now
                peak = max(peak, float(np.median(arr)))
                if now - busy0 > 1.2:
                    peak = 1.0                                           # ilyen sokáig csak kéz mozog
                if self.state in ("ready", "measure") and dartlike:
                    pend = pend or now
                    if now - pend > 0.4:
                        self._set("measure")
                elif not dartlike and self.state != "hand":
                    pend = None
                continue
            busy0 = None
            if not dartlike or self.state == "hand":
                pend = trial = None
            if self.state == "measure" and not dartlike:
                self._set("ready")
            by_hand = self.touched or self.state == "hand" or peak > 0.08
            if self.board and not by_hand and dartlike:                  # kéz nélkül tűnt el nyíl: kiesett
                gone = [q for q in self.board if self._gone(live, q[2])]
                if len(gone) >= 2:
                    self.touched = by_hand = True
                elif gone:
                    fall = fall or now
                    if now - fall < 2.0:                                 # ráérünk: lehet, hogy csak kiszedés kezdődik
                        continue
                    fall, q = None, gone[0]
                    axes = self._axes(live, lambda v: v.ref, lambda v: (v.full, v.half), base)
                    fresh = [f for f in assign(axes, len(live)) if math.hypot(f[0], f[1]) <= 300 and math.hypot(f[0] - q[0], f[1] - q[1]) > 12
                             and not any(math.hypot(f[0] - b[0], f[1] - b[1]) < 6 for b in self.board)][:max(0, 3 - self.count)]
                    if fresh and len(gone) == 1 and max(len(a) for a in axes) < 2:
                        fresh = []
                    self.note("kiesett", live, x=q[0], y=q[1], uj=len(fresh))
                    self.board = [b for b in self.board if b is not q]
                    self.fallen += 1
                    self.on_event("fell", dict(x=q[0], y=q[1]))
                    take()
                    for x, y, _, k in fresh:                             # az új nyíl lökte ki a régit
                        n, mul = B.score_at(x, y)
                        self.count += 1
                        self.board.append((x, y, None))
                        self.on_event("dart", dict(n=n, m=mul, x=round(x, 1), y=round(y, 1), low=True, cams=k))
                    continue
                else:
                    fall = None
            elif not dartlike:
                fall = None
                if self.state != "hand":
                    peak = 0.0

            if self.full and self.count < 3 and (self.count or (still and self.state != "hand" and np.median(self._vs_empty(live, base)) >= mn)):
                self.count = 3                                           # üres táblánál (visszavonás, javítás kiszedés után) nem lépünk tovább
            if self.count or self.unsure or self.state == "hand":
                ve = self._vs_empty(live, base)
                if self.fallen and not self.board and not by_hand and self.count < 3 and np.median(ve) < mn:
                    pass                                                 # minden eddigi nyíl kiesett, de a kör még tart
                elif (np.median(ve) < mn and ve.max() < 4 * mn) or (self.state == "hand" and arr.max() < st["hand"] and ve.max() < st["hand"] and self._is_empty(live, ve, base)):
                    had = self.count or self.unsure                      # kiszedték a nyilakat
                    force = bool(self.touched and had and not self.skip)
                    self.skip = False
                    take()
                    for v in live.values():
                        v.empty = v.ref
                    self.count, self.board, self.unsure, self.touched, self.fallen, peak = 0, [], False, False, 0, 0.0
                    self.full = False
                    self._set("ready")
                    if had:
                        self.note("kiszedve", change=ve.round(4).tolist())
                        self.on_event("cleared", dict(force=force))
                    continue
            if not dartlike:
                if self.state == "hand":                                 # a kéz elment, semmi sem változott
                    self._set("ready")
                if (arr < mn / 3).all():                                 # lassú fényváltozás követése
                    for v in live.values():
                        g = cv2.addWeighted(v.ref[1], .95, v.half, .05, 0)
                        v.ref = (v.ref[0], g)
                        if not self.count and not self.unsure:
                            v.empty = v.ref
                    if not self.count and not self.unsure and self.state == "ready" and now - last_check > 2:
                        last_check = now                                 # üres tábla: a helyén van-e még minden kamera?
                        for s, v in live.items():
                            mm = drift(v.full, v.cal)
                            h = shift.setdefault(s, deque(maxlen=4))
                            h.append(mm if mm is not None else 99.0)
                            if len(h) == 4 and 0.8 < min(h) and max(h) < 4 and max(h) - min(h) < 0.4:
                                new = follow(v.full, v.cal)              # négy egybevágó mérés: a tábla vagy a kamera tényleg elmozdult
                                h.clear()
                                if new is not None:
                                    v.cal = v.cam.calib = new
                                    self.note("utánaigazítva", cam=s + 1, mm=round(mm, 2))
                                    self.on_event("refit", dict(cam=s))
                                    mm = 0.0
                            self._watch(s, mm, suspect)
                        key = tuple((s, V[s].cal.H.tobytes(), V[s].cal.k) if s in V else k for s, k in ((k[0], k) for k in key))
                continue
            if np.median(arr) > st["hand"]:
                if now - hand_since > 8:                                 # tartósan megváltozott a kép
                    self.note("tartós változás", V)
                    take()
                    for v in live.values():
                        v.empty = v.ref
                    self._set("ready")
                continue
            if self.state == "hand":                                     # kéz után sosem számolunk dobást: üres tábláig várunk
                if not self.count:
                    self.unsure = True
                    take(); self._set("ready")
                elif now - hand_since > 5:                               # rég nincs ott kéz, de a kép más, mint az üres tábla
                    found = assign(self._axes(live, lambda v: v.empty, lambda v: (align(v.empty[0], v.full), None), base), len(live)) if all(v.empty[0].shape == v.full.shape for v in live.values()) else []
                    take()
                    if not any(k >= need and not low and math.hypot(x, y) <= 200 for x, y, low, k in found):
                        for v in live.values():                          # nyíl nem látszik: csak a fény változott
                            v.empty = v.ref
                        force, self.skip = not self.skip, False
                        self.count, self.board, self.unsure, self.touched, self.fallen, peak = 0, [], False, False, 0, 0.0
                        self.full = False
                        self.note("kiszedve (más fény)")
                        self.on_event("cleared", dict(force=force))
                    self._set("ready")
                continue
            if self.count:
                was = np.median([v.solid(v.empty[1], v.ref[1], base) for v in live.values()])
                if np.median(ve) < 0.8 * was:                            # csak egy részét szedték ki
                    hand_since, self.touched = now, True
                    self._set("hand")
                    self.note("részben kiszedve", V)
                    take()
                    continue
            bumped = False
            for s, v in live.items():                                    # meglökött kamera: az egész képen változás
                if vs[s] > 2 * mn and self._spread(v, base) >= 10:
                    mm = drift(v.full, v.cal)
                    if mm is not None and self.MOVED < mm < 99:          # 99: nem mérhető, ilyenkor nyílként próbáljuk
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
            axes = self._axes(live, lambda v: v.ref, lambda v: (v.full, v.half), base)
            first = assign(axes, len(live))
            if self.count < 3 and (not first or first[0][2] or first[0][3] < len(live)):      # kétes mérés: várunk, és újra próbáljuk
                trial = trial or now
                if now - trial < 0.7 and not forced:
                    self._set("measure")
                    time.sleep(0.05)
                    continue
            pend = trial = None
            self._judge(live, {s: (v.full, v.half) for s, v in live.items()}, arr, base, axes)
            take(); self._set("ready")

    def _before_hand(self, hist, live, base, now):
        """A kéz megjelenése előtti utolsó nyugodt kép: volt-e rajta még be nem számolt nyíl?"""
        mn = self.settings["min_change"]
        old = [h for h in hist if 0.25 <= now - h[0] <= 2.0 and set(live) <= set(h[2])]
        for a, b in zip(reversed(old[:-1]), reversed(old[1:])):
            n = min(len(a[1]), len(b[1]))
            if n < len(live) or np.median(b[1]) > self.settings["hand"] / 2:
                continue
            if ((b[1] > mn).sum() >= min(2, n) or b[1].max() >= 4 * mn) and np.abs(a[1] - b[1]).max() < max(mn, 0.25 * b[1].max()):
                self.note("kéz előtt pótolva", change=b[1].round(4).tolist())
                self._judge(live, b[2], b[1], base)
                self.seq += 1
                for s, v in live.items():
                    v.ref, v.seq = b[2][s], self.seq
                return

    @staticmethod
    def _gone(live, sig):
        """Eltűnt-e egy korábban mért nyíl: a helyén újra az látszik-e, ami előtte volt?"""
        back = []
        for s, (m, before, after) in (sig or {}).items():
            if s in live and live[s].half.shape[:2] == m.shape:
                now = live[s].half[m].astype(np.int16)
                back.append(float((np.abs(now - after).sum(1) < np.abs(now - before).sum(1)).mean()))
        return len(back) >= min(2, len(live)) and np.median(back) < 0.2 and sum(b < 0.25 for b in back) >= min(2, len(live))

    def _check_turn(self, live, axes):
        """Ha két kamera egyetért, a harmadik pedig csak elforgatva illik hozzájuk, annak rossz a számozása."""
        if len(live) != 3 or any(len(a) != 1 for a in axes):
            return
        obs = [a[0] for a in axes]
        whole, res = _solve(obs, 25)
        if res < 3 and max(np.linalg.norm(o["tip"] - whole) for o in obs) < 15:
            self.turns = {}
            return
        best = None
        for i, s in enumerate(live):
            pair = [o for k, o in enumerate(obs) if k != i]
            p, pr = _solve(pair, 25)
            if pr > 2 or max(np.linalg.norm(o["tip"] - p) for o in pair) > 12 or math.hypot(*p) < 30:
                continue
            for by in range(2, 20, 2):
                a = math.radians(18 * by); R = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
                e = abs((R @ obs[i]["n"]) @ p - obs[i]["d"]) + np.linalg.norm(R @ obs[i]["tip"] - p) / 4
                if e < 5 and (best is None or e < best[0]):
                    best = (e, s, by)
        if best:
            k = best[1:]
            self.turns[k] = self.turns.get(k, 0) + 1
            self.note("elfordult számozás gyanúja", cam=k[0] + 1, by=k[1], n=self.turns[k])
            if self.turns[k] >= 3:
                self.turns = {}
                self.on_event("turned", dict(cam=k[0], by=k[1]))

    def _judge(self, live, now_im, arr, base, axes=None):
        """Új nyíl (vagy nyilak) mérése a viszonyítási kép és a megadott kép között."""
        mn, by = self.settings["min_change"], {id(v): s for s, v in live.items()}
        axes = axes or self._axes(live, lambda v: v.ref, lambda v: now_im[by[id(v)]], base)
        self._check_turn(live, axes)
        found = [d for d in assign(axes, len(live)) if math.hypot(d[0], d[1]) <= 300][:max(0, 3 - self.count)]
        info = dict(axes=[len(a) for a in axes], change=[round(float(a), 4) for a in arr])
        if len(live) > 1 and sum(map(bool, axes)) == 1 and max(o["length"] for a in axes for o in a) < 60:
            found = []
        if not found and self.count < 3:                                 # alaposabb szétválasztás, ha elsőre nem megy
            more = self._axes(live, lambda v: v.ref, lambda v: now_im[by[id(v)]], base, all_axes)
            found = [(x, y, True, k) for x, y, _, k in assign(more, len(live)) if k >= min(2, len(live)) and math.hypot(x, y) <= 230][:1]
        if self.count >= 3:                                              # három nyíl után már csak kiszedés jöhet
            all_new = [d for d in assign(axes, len(live)) if d[3] >= 2 and not d[2] and math.hypot(d[0], d[1]) <= 200]
            self.missed += 1
            self.note("negyedik változás", live, n=self.missed, **info)
            if not all_new or not self.board or not all(self._gone(live, q[2]) for q in self.board):
                return
            # új, biztos nyíl jött: a kiszedést nem vettük észre, innen a következő kör megy
            self.count, self.board, self.unsure, self.touched, self.fallen, self.full = 0, [], False, False, 0, False
            self.on_event("cleared", dict(force=not self.skip))
            self.skip, found = False, all_new[:1]
        self.missed = 0
        if not found:
            if (arr > mn).sum() >= 2:                                    # volt dobás, de nem mérhető: jelöljük, hogy kézzel pótolható legyen
                self.count += 1
                self.note("nem mérhető", live, **info)
                self.on_event("dart", dict(n=0, m=0, x=None, y=None, low=True, unknown=True, cams=sum(map(bool, axes))))
            else:
                self.unsure = True
                self.note("kihagyva", live, **info)
            return
        self.failed = None
        hits = []
        for x, y, low, k in found:
            n, mul = B.score_at(x, y)
            low = bool(low or (len(live) > 1 and k < 2) or B.wire_distance(x, y) < 0.7)
            hits.append(dict(n=n, m=mul, x=round(x, 1), y=round(y, 1), low=low, cams=k))
        # hogyan nézett ki a nyíl helye előtte és utána: ebből vesszük észre, ha később kiesik
        sig = {}
        for s, v in live.items():
            m = cv2.bitwise_and(diff_mask(v.ref[1], now_im[s][1], v.thr(base)), v.wide)
            m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_CLOSE, _K3), cv2.MORPH_OPEN, _K3) > 0
            if m.sum() >= 80:
                sig[s] = (m, v.ref[1][m].astype(np.int16), now_im[s][1][m].astype(np.int16))
        self.note("dobás", live, hits=hits, **info)
        for h in hits:
            self.count += 1
            self.board.append((h["x"], h["y"], sig if len(hits) == 1 else None))
            self.on_event("dart", h)
