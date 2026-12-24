"""Kamera <-> tábla leképezés: homográfia + egy sugárirányú lencsetorzítási tag.
Automatikus kalibráció a piros/zöld gyűrűk alapján, kézi kalibráció négy pontból."""
import math
import cv2
import numpy as np
from . import board as B


class CalibrationError(Exception):
    pass


class Calib:
    """H: tábla (mm/170) -> normalizált, torzításmentes kép. k: torzítás."""

    base = None        # a kalibráláskor mért gyűrűhelyzet: ehhez képest figyeljük az elmozdulást

    def __init__(self, H, k, size):
        self.H = np.asarray(H, float) / H[2][2]
        self.k = float(k)
        self.size = tuple(size)
        self.c = np.array([size[0] / 2, size[1] / 2])
        self.s = math.hypot(*size) / 2
        self.Hi = np.linalg.inv(self.H)

    def project(self, pts):
        p = np.atleast_2d(np.asarray(pts, float)) / B.R_DOUBLE_OUT
        q = np.c_[p, np.ones(len(p))] @ self.H.T
        u = q[:, :2] / q[:, 2:]
        return u * (1 + self.k * (u ** 2).sum(1, keepdims=True)) * self.s + self.c

    def undistort(self, px):
        d = (np.atleast_2d(np.asarray(px, float)) - self.c) / self.s
        u = d.copy()
        for _ in range(8):
            u = d / (1 + self.k * (u ** 2).sum(1, keepdims=True))
        return u

    def unproject(self, px):
        u = self.undistort(px)
        q = np.c_[u, np.ones(len(u))] @ self.Hi.T
        return q[:, :2] / q[:, 2:] * B.R_DOUBLE_OUT

    def line_to_board(self, l):
        """Torzításmentes képi egyenes -> táblasík egyenese (n·x = d, mm, |n|=1)."""
        b = self.H.T @ np.asarray(l, float)
        n = math.hypot(b[0], b[1])
        return b[:2] / n, -b[2] / n * B.R_DOUBLE_OUT

    def rotated(self, sectors):
        a = math.radians(18 * sectors)
        R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        return Calib(self.H @ R, self.k, self.size)

    def cal_points(self):
        return self.project(B.CAL_POINTS)

    def scaled(self, size):
        """Másik felbontásra (azonos képarány esetén pontos)."""
        return self if tuple(size) == self.size else Calib(self.H, self.k, size)

    def to_json(self):
        d = dict(H=self.H.tolist(), k=self.k, size=list(self.size))
        if self.base:
            d["base"] = self.base.to_json()
        return d

    @staticmethod
    def from_json(d):
        if not d:
            return None
        c = Calib(np.array(d["H"]), d["k"], d["size"])
        c.base = Calib.from_json(d.get("base"))
        return c


def _red_green(img):
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (3, 3), 0), cv2.COLOR_BGR2LAB)
    return lab[:, :, 1].astype(np.float32) - 128


def _sample(a, pts):
    p = pts.astype(np.float32).reshape(-1, 1, 2)
    return cv2.remap(a, p[:, :, 0], p[:, :, 1], cv2.INTER_LINEAR, borderValue=0).ravel()


def from_points(pts, size, img=None, refine=True):
    """Kézi kalibráció: 4 képpont a CAL_NAMES sorrendjében."""
    pts = np.asarray(pts, float)
    if pts.shape != (4, 2) or not cv2.isContourConvex(pts.astype(np.float32).reshape(-1, 1, 2)):
        raise CalibrationError("A négy pont nem jó sorrendben van. Ellenőrizd, melyik pont melyik határra kerül.")
    if cv2.contourArea(pts.astype(np.float32), oriented=True) < 0:
        raise CalibrationError("A pontok fordított körüljárásúak – két pont fel van cserélve.")
    c, s = np.array(size) / 2, math.hypot(*size) / 2
    H = cv2.getPerspectiveTransform((B.CAL_POINTS / B.R_DOUBLE_OUT).astype(np.float32), ((pts - c) / s).astype(np.float32))
    cal = Calib(H, 0, size)
    if refine and img is not None:
        try:
            new, _ = _refine(_red_green(img), cal)
            moved = np.linalg.norm(new.cal_points() - pts, axis=1).max()
            if moved < 0.04 * s:
                return new, True
        except (CalibrationError, np.linalg.LinAlgError):
            pass
    return cal, False


def _refine(a, cal, rounds=7):
    """A modell drótvonalait a képen talált színhatárokhoz illeszti (Gauss-Newton)."""
    sec = np.arange(20)
    sign = np.where(sec % 2 == 0, 1.0, -1.0)
    P, N, S = [], [], []
    for r, d in ((B.R_DOUBLE_OUT, -1), (B.R_DOUBLE_IN, 1), (B.R_TRIPLE_OUT, -1), (B.R_TRIPLE_IN, 1)):
        for off in (-5, 0, 5):                     # gyűrűhatárok, sugárirányban
            ang = sec * 18.0 + off
            P.append(B.polar(r, ang)); N.append(B.polar(1.0, ang)); S.append(sign * d)
    for r in (103.0, 164.5, 167.5):                # piros/zöld szektorhatárok, érintőirányban
        ang = sec * 18.0 + 9
        P.append(B.polar(r, ang)); N.append(B.polar(1.0, ang + 90)); S.append(-sign)
    P, N, S = np.vstack(P), np.vstack(N), np.concatenate(S)
    steps = np.linspace(-1, 1, 41)
    rms = None
    for it in range(rounds):
        reach = [10, 7, 5, 4, 3.5, 3.5, 3.5][min(it, 6)]
        o = steps * reach
        grid = (P[:, None] + N[:, None] * o[None, :, None]).reshape(-1, 2)
        v = _sample(a, cal.project(grid)).reshape(len(P), -1) * S[:, None]
        v = cv2.GaussianBlur(v.astype(np.float32), (7, 1), 0)
        g = np.gradient(v, axis=1) * (1 - 0.5 * np.abs(steps))
        j = g[:, 2:-2].argmax(1) + 2
        peak = g[np.arange(len(P)), j]
        rng = np.ptp(v, axis=1)
        good = (peak > 0) & (rng > max(8.0, 0.3 * np.median(rng)))
        if good.sum() < 60:
            raise CalibrationError("Kevés gyűrűhatár látszik a képen.")
        # a célpont képi helye; a hiba a képi normális mentén értendő
        tgt = cal.project(P[good] + N[good] * o[j[good], None])

        def resid(q):
            c2 = Calib(np.append(q[:8], 1).reshape(3, 3), q[8], cal.size)
            p0 = c2.project(P[good]); p1 = c2.project(P[good] + N[good])
            n = p1 - p0
            mm = np.linalg.norm(n, axis=1, keepdims=True)
            return ((tgt - p0) * n / mm).sum(1), mm[:, 0]
        q = np.append(cal.H.ravel()[:8], cal.k)
        for _ in range(4):
            r0, mm = resid(q)
            sc = max(0.3, 1.5 * np.median(np.abs(r0)))
            w = 1 / (1 + (r0 / sc) ** 2)
            J = np.empty((len(r0), 9))
            for i in range(9):
                dq = q.copy(); dq[i] += 1e-6
                J[:, i] = (resid(dq)[0] - r0) / 1e-6
            A = J.T @ (J * w[:, None]); A[8, 8] += 1e-1
            q = q - np.linalg.solve(A + 1e-9 * np.eye(9), J.T @ (w * r0) + np.append(np.zeros(8), 1e-1 * q[8]))
            q[8] = np.clip(q[8], -0.6, 0.6)
        cal = Calib(np.append(q[:8], 1).reshape(3, 3), q[8], cal.size)
        r0, mm = resid(q)
        rms = float(np.median(np.abs(r0 / mm)) * 1.48)
    if rms > 2.0:
        raise CalibrationError("Az illesztés pontatlan maradt.")
    return cal, rms


def fit(img, cal):
    """A gyűrűk pontos helyzete a képen a megadott kalibrációból indulva."""
    return _refine(_red_green(img), cal)[0]


def drift(img, cal):
    """Mennyit mozdult el a kamera a kalibrálás óta (mm)? None: nem mérhető; 99: nagyon."""
    base = cal.base
    if base is None or tuple(base.size) != (img.shape[1], img.shape[0]):
        return None
    g = B.polar(np.repeat([103.0, 166.0], 12), np.tile(np.arange(12) * 30.0, 2))
    try:
        now = fit(img, base)
    except (CalibrationError, np.linalg.LinAlgError):
        return 99.0
    return min(99.0, float(np.median(np.linalg.norm(base.unproject(now.project(g)) - g, axis=1))))


def follow(img, cal):
    """A kalibráció utánaigazítása a kissé elmozdult táblához vagy kamerához. None: nem sikerült."""
    try:
        now = fit(img, cal.base)
    except (CalibrationError, np.linalg.LinAlgError):
        return None
    new = Calib(now.H @ cal.base.Hi @ cal.H, now.k + cal.k - cal.base.k, cal.size)
    new.base = now
    return new


def _digit_template(n, w=64, h=40):
    t = np.zeros((h, w), np.uint8)
    (tw, th), _ = cv2.getTextSize(str(n), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 5)
    cv2.putText(t, str(n), ((w - tw) // 2, (h + th) // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 255, 5, cv2.LINE_AA)
    return cv2.GaussianBlur(t, (5, 5), 0).astype(np.float32)


def _number_scores(img, cal):
    """Mind a 10 lehetséges forgatás (36 fokos lépések) pontszáma a számgyűrű alapján, vagy None."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W, m = 40, 64, 6
    ph, pw = H + 2 * m, W + 2 * m
    patches, ink = [], []
    for i in range(20):
        r = 199 + (0.5 - (np.arange(ph) + .5) / ph) * 40
        ang = i * 18 + ((np.arange(pw) + .5) / pw - .5) * 21
        rr, aa = np.meshgrid(r, ang, indexing="ij")
        q = cal.project(B.polar(rr.ravel(), aa.ravel()))
        p = _sample(gray.astype(np.float32), q).reshape(ph, pw)
        inside = ((q >= 0) & (q < np.array([gray.shape[1], gray.shape[0]]))).all(1).mean()
        p = p - np.median(p)
        patches.append(p.astype(np.float32) if inside > .8 and p.std() > 4 else None)
        ink.append(np.clip(p, 0, None).sum() if inside > .8 else np.nan)
    if sum(p is not None for p in patches) < 8:
        return None
    M = np.full((20, 20), np.nan)
    for j, n in enumerate(B.ORDER):
        t = _digit_template(n)
        for i, p in enumerate(patches):
            if p is not None:
                M[i, j] = max(cv2.matchTemplate(p, t, cv2.TM_CCOEFF_NORMED).max(),
                              cv2.matchTemplate(p, t[::-1, ::-1].copy(), cv2.TM_CCOEFF_NORMED).max())
    M = M - np.nanmean(M, axis=1, keepdims=True)
    sc = [np.nanmean([M[(j + 2 * s) % 20, j] for j in range(20)]) for s in range(10)]
    # egy- és kétjegyű számok mintázata: betűtípustól független támpont
    x = np.arange(pw) - (pw - 1) / 2
    wide = np.array([np.nan if p is None else np.sqrt((np.clip(p, 0, None).sum(0) * x ** 2).sum() / (np.clip(p, 0, None).sum() + 1e-6)) for p in patches])
    ok = ~np.isnan(wide)
    two = np.array([1.0 if n >= 10 else 0.0 for n in B.ORDER])
    for s in range(10):
        a, b = wide[ok], np.roll(two, 2 * s)[ok]
        if a.std() > 1e-6 and b.std() > 1e-6:
            sc[s] += 0.12 * float(np.corrcoef(a, b)[0, 1])
    return np.nan_to_num(np.array(sc))


def _decide(sc):
    o = np.argsort(sc)[::-1]
    return int(o[0]) * 2, bool(sc[o[0]] > 0.14 and sc[o[0]] - sc[o[1]] > 0.09)


def _strip(img, cal):
    """A számgyűrű kiterítve (sugár x szög), helyi kontrasztra normálva. A képen kívüli rész NaN."""
    g = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0).astype(np.float32)
    rr, aa = np.meshgrid(np.linspace(180, 218, 12), np.arange(720) * 0.5, indexing="ij")
    q = cal.project(B.polar(rr.ravel(), aa.ravel()))
    p = _sample(g, q).reshape(12, 720)
    out = ((q < 1) | (q > np.array([g.shape[1] - 2, g.shape[0] - 2]))).any(1).reshape(12, 720)
    pad = np.c_[p[:, -60:], p, p[:, :60]]
    m = cv2.blur(pad, (61, 12)); d = np.sqrt(np.maximum(cv2.blur(pad * pad, (61, 12)) - m * m, 9))
    z = cv2.GaussianBlur(((pad - m) / d).astype(np.float32), (7, 3), 0)[:, 60:-60]
    z[out] = np.nan
    return z


def _match(a, b):
    """b melyik 36 fokos elforgatása illik a-ra? -> 10 korreláció"""
    res = []
    for k in range(10):
        c = np.roll(b, -72 * k, axis=1)
        ok = ~(np.isnan(a) | np.isnan(c))
        x, y = a[ok], c[ok]
        res.append(float(np.corrcoef(x, y)[0, 1]) if ok.mean() > 0.4 else 0.0)
    return np.array(res)


def align_numbers(shots, fixed=None):
    """A kamerák számozásának egyeztetése. shots: {kamera: (kép, Calib)}. fixed: olyan kamera, amelyik biztosan jó.
    -> ({kamera: Calib}, biztos-e)"""
    ids = list(shots)
    first = fixed if fixed in shots else ids[0]
    st = {i: _strip(*shots[i]) for i in ids}
    rel, linked = {first: 0}, {first: True}
    for i in ids:
        if i != first:
            c = _match(st[first], st[i])
            o = np.argsort(c)[::-1]
            rel[i], linked[i] = int(o[0]), bool(c[o[0]] > 0.25 and c[o[0]] - c[o[1]] > 0.12)
    step, sure = 0, fixed in shots
    if not sure:
        total, n = np.zeros(10), 0
        for i in ids:
            sc = _number_scores(*shots[i]) if linked[i] else None
            if sc is not None:
                total += np.roll(sc, -rel[i]); n += 1
        if n:
            step, sure = _decide(total / n)
    out = {}
    for i in ids:
        k = step + 2 * rel[i]
        if not linked[i]:
            sc = _number_scores(*shots[i])
            k, own = _decide(sc) if sc is not None else (0, False)
            sure = sure and own
        new = shots[i][1].rotated(k)
        new.base = shots[i][1].base
        out[i] = new
    return out, sure


def upright(img, cal, size=420, reach=232.0):
    """A tábla szemből nézve, a 20-as felül, ahogy a program hiszi."""
    g = (np.arange(size) + 0.5) / size * 2 * reach - reach
    x, y = np.meshgrid(g, g)
    q = cal.project(np.c_[x.ravel(), y.ravel()]).astype(np.float32).reshape(size, size, 2)
    return cv2.remap(img, q[:, :, 0], q[:, :, 1], cv2.INTER_LINEAR, borderValue=(40, 40, 40))


def auto_calibrate(img, previous=None):
    """-> (Calib, hiba_mm, forgatás_biztos). Üres táblát vár."""
    h, w = img.shape[:2]
    a = _red_green(img)
    mag = np.clip(np.abs(a) * 3, 0, 255).astype(np.uint8)
    otsu, _ = cv2.threshold(mag, 0, 255, cv2.THRESH_OTSU)
    err = "Nem találom a táblát. Legyen üres, jól megvilágított, és férjen bele egészben a képbe – vagy kalibrálj kézzel."
    best = None
    for f in (1.0, 0.7, 1.35):
        m = (mag > max(24, otsu * f)).astype(np.uint8)
        for ks in (max(3, w // 160) | 1, max(5, w // 80) | 1, max(9, w // 45) | 1):
            mc = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks)))
            for cnt in cv2.findContours(mc, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
                hull = cv2.convexHull(cnt)
                area = cv2.contourArea(hull)
                if area < 0.04 * w * h or len(hull) < 12:
                    continue
                el = cv2.fitEllipse(hull)
                (cx, cy), (d1, d2), th = el
                if min(d1, d2) < 0.15 * max(d1, d2):
                    continue
                t = math.radians(th)
                R = np.array([[math.cos(t), math.sin(t)], [-math.sin(t), math.cos(t)]])
                A = np.diag([2 / d1, 2 / d2]) @ R
                e = np.abs(np.linalg.norm((hull[:, 0] - [cx, cy]) @ A.T, axis=1) - 1)
                fit = float(np.percentile(e, 90))
                if fit < 0.06:
                    cand = (fit - 0.1 * area / (w * h), A, np.array([cx, cy]), m)
                    if best is None or cand[0] < best[0]:
                        best = cand
    if best is None:
        raise CalibrationError(err)
    _, A, c, m = best
    # bull: a középhez közeli színes folt
    n, lb, st, cen = cv2.connectedComponentsWithStats(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
    centre = []
    ell_area = math.pi / abs(np.linalg.det(A))
    for i in range(1, n):
        u = A @ (cen[i] - c)
        if np.linalg.norm(u) < 0.45 and 0.002 * ell_area < st[i, 4] < 0.03 * ell_area:
            bw, bh = st[i, 2], st[i, 3]
            if st[i, 4] > 0.4 * bw * bh:
                centre.append((np.linalg.norm(u) - 20 * st[i, 4] / ell_area, u))
    starts = [min(centre, key=lambda t: t[0])[1]] if centre else []
    starts += [np.zeros(2)] + [0.2 * np.array([math.sin(x), math.cos(x)]) for x in np.arange(0, 6.28, 0.785)]
    s, ic = math.hypot(w, h) / 2, np.array([w / 2, h / 2])
    A3 = np.eye(3); A3[:2, :2] = A; A3[:2, 2] = -A @ c
    to_norm = np.array([[1 / s, 0, -ic[0] / s], [0, 1 / s, -ic[1] / s], [0, 0, 1]])
    result = None
    for u in starts:
        # körtartó projektív leképezés, ami az origót u-ba viszi (Lorentz-boost)
        v2 = float(u @ u)
        g = 1 / math.sqrt(1 - v2)
        L = np.eye(3); L[2, 2] = g; L[:2, 2] = g * u; L[2, :2] = g * u
        if v2 > 1e-12:
            L[:2, :2] += (g - 1) * np.outer(u, u) / v2
        base = Calib(to_norm @ np.linalg.inv(A3) @ L, 0, (w, h))
        ang = np.arange(720) * 0.5
        prof = sum(_sample(a, base.project(B.polar(np.full(720, r), ang))) for r in (103.0, 164.5, 166.0))
        sq = np.where((np.floor((ang + 9) / 18) % 2) == 0, 1.0, -1.0)
        cor = [float(prof @ np.roll(sq, k)) for k in range(72)]
        k = int(np.argmax(cor))
        try:
            cal, rms = _refine(a, base.rotated(k * 0.5 / 18))
        except (CalibrationError, np.linalg.LinAlgError):
            continue
        if result is None or rms < result[1]:
            result = (cal, rms)
        if rms < 0.8:
            break
    if result is None:
        raise CalibrationError(err)
    cal, rms = result
    sc = _number_scores(img, cal)
    step, sure = _decide(sc) if sc is not None else (0, False)
    if previous is not None:                             # a korábbi, ellenőrzött számozás erősebb, mint a számfelismerés
        prev = previous.scaled((w, h)).cal_points()
        gap = [np.linalg.norm(cal.rotated(q).cal_points() - prev, axis=1).mean() for q in range(0, 20, 2)]
        k = int(np.argmin(gap))
        if gap[k] < 0.35 * sorted(gap)[1]:
            step, sure = 2 * k, True
    return cal.rotated(step), rms, sure


def overlay(img, cal, color=(80, 255, 120)):
    ang = np.arange(0, 361, 4.0)
    t = max(1, img.shape[1] // 900)
    for r in (B.R_BULL, B.R_OUTER_BULL, B.R_TRIPLE_IN, B.R_TRIPLE_OUT, B.R_DOUBLE_IN, B.R_DOUBLE_OUT):
        p = cal.project(B.polar(np.full(len(ang), r), ang))
        cv2.polylines(img, [np.round(p * 8).astype(np.int32)], True, color, t, cv2.LINE_AA, 3)
    for i in range(20):
        p = cal.project(B.polar(np.linspace(B.R_OUTER_BULL, B.R_DOUBLE_OUT, 8), np.full(8, i * 18 + 9.0)))
        cv2.polylines(img, [np.round(p * 8).astype(np.int32)], False, color, t, cv2.LINE_AA, 3)
        x, y = cal.project(B.polar(np.array([182.0]), np.array([i * 18.0])))[0]
        if 0 <= x < img.shape[1] and 0 <= y < img.shape[0]:
            fs = img.shape[1] / 1600
            col = (60, 200, 255) if i == 0 else color
            cv2.putText(img, str(B.ORDER[i]), (int(x - 12 * fs), int(y + 10 * fs)), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), t + 3, cv2.LINE_AA)
            cv2.putText(img, str(B.ORDER[i]), (int(x - 12 * fs), int(y + 10 * fs)), cv2.FONT_HERSHEY_SIMPLEX, fs, col, t + 1, cv2.LINE_AA)
    return img
