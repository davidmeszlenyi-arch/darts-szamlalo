"""Három virtuális kamera virtuális táblával: kamera nélküli kipróbáláshoz és teszteléshez."""
import math
import threading
import cv2
import numpy as np
from . import board as B

TEX, MM = 1400, 1400 / 520  # textúra, px/mm


def board_texture():
    t = np.full((TEX, TEX, 3), (52, 48, 46), np.uint8)
    c = (TEX // 2, TEX // 2)
    cv2.circle(t, c, int(B.R_BOARD * MM), (24, 22, 22), -1, cv2.LINE_AA)
    red, green, black, cream = (42, 36, 190), (62, 120, 28), (30, 30, 32), (168, 208, 222)

    def wedge(r0, r1, i, col):
        a = np.linspace(i * 18 - 9, i * 18 + 9, 12)
        p = np.vstack([B.polar(np.full(12, r1), a), B.polar(np.full(12, r0), a[::-1])]) * MM + c
        cv2.fillPoly(t, [np.round(p * 8).astype(np.int32)], col, cv2.LINE_AA, 3)
    for i in range(20):
        e = i % 2 == 0
        wedge(15.9, 162, i, black if e else cream)
        wedge(99, 107, i, red if e else green)
        wedge(162, 170, i, red if e else green)
    cv2.circle(t, c, int(15.9 * MM), green, -1, cv2.LINE_AA)
    cv2.circle(t, c, int(6.35 * MM), red, -1, cv2.LINE_AA)
    wire = (170, 172, 175)
    for r in (6.35, 15.9, 99, 107, 162, 170):
        cv2.circle(t, c, int(r * MM), wire, 2, cv2.LINE_AA)
    for i in range(20):
        p = B.polar(np.array([15.9, 170.0]), np.array([i * 18 + 9.0] * 2)) * MM + c
        cv2.line(t, tuple(p[0].astype(int)), tuple(p[1].astype(int)), wire, 2, cv2.LINE_AA)
        s = np.zeros((140, 140), np.uint8)
        (tw, th), _ = cv2.getTextSize(str(B.ORDER[i]), cv2.FONT_HERSHEY_DUPLEX, 2.3, 6)
        cv2.putText(s, str(B.ORDER[i]), ((140 - tw) // 2, (140 + th) // 2), cv2.FONT_HERSHEY_DUPLEX, 2.3, 255, 6, cv2.LINE_AA)
        M = cv2.getRotationMatrix2D((70, 70), -i * 18, 1)
        q = B.polar(np.array([199.0]), np.array([i * 18.0]))[0] * MM + c
        M[:, 2] += q - 70
        s = cv2.warpAffine(s, M, (TEX, TEX))[:, :, None] / 255.0
        t = (t * (1 - s) + np.array([225, 228, 230]) * s).astype(np.uint8)
    return t


class SimWorld:
    def __init__(self):
        self.darts, self.hand, self.lock = [], False, threading.Lock()
        self.light, self.flick = 1.0, 0.0       # megvilágítás, villódzás
        self.dark = False        # sötét nyilak (nehezebb felismerni a fekete mezőkön)
        self.tex = board_texture()

    def throw(self, x, y, tilt=None):
        tilt = tilt if tilt is not None else (np.random.normal(0, .1), np.random.normal(.12, .08))
        d = np.array([tilt[0], tilt[1], -1.0])
        with self.lock:
            self.darts.append((float(x), float(y), d / np.linalg.norm(d), np.random.uniform(0, 1.5), len(self.darts) % 3))

    def fall(self, i):
        """Egy nyíl kiesik a táblából."""
        with self.lock:
            self.darts.pop(i)

    def takeout(self):
        with self.lock:
            self.hand = True

        def done():
            with self.lock:
                self.darts, self.hand = [], False
        threading.Timer(1.2, done).start()


class SimCamera:
    """OpenCV VideoCapture-szerű virtuális kamera."""

    def __init__(self, world, angle, size=(1280, 720), k=-0.05, radius=330, height=300, fov=82, noise=2.0):
        self.w, self.size, self.k, self.noise = world, size, k, noise
        self.args = dict(angle=angle, size=size, k=k, radius=radius, height=height, fov=fov, noise=noise)
        pos = np.append(B.polar(radius, float(angle)), -height)
        z = np.append(B.polar(20.0, float(angle)), 0) - pos; z /= np.linalg.norm(z)
        x = np.cross(-np.array([0, 0, -1.0]), z); x /= np.linalg.norm(x)
        self.R, self.pos = np.array([x, np.cross(z, x), z]), pos
        self.s = math.hypot(*size) / 2
        self.f = size[0] / 2 / math.tan(math.radians(fov / 2)) / self.s
        H = np.c_[self.R[:, 0], self.R[:, 1], -self.R @ pos]
        H = np.diag([self.f, self.f, 1]) @ H
        # háttér: minden kimeneti képponthoz a tábla pontja
        gx, gy = np.meshgrid(np.arange(size[0]), np.arange(size[1]))
        d = np.stack([(gx - size[0] / 2) / self.s, (gy - size[1] / 2) / self.s], -1).reshape(-1, 2)
        u = d.copy()
        for _ in range(8):
            u = d / (1 + k * (u ** 2).sum(1, keepdims=True))
        q = np.c_[u, np.ones(len(u))] @ np.linalg.inv(H).T
        m = (q[:, :2] / q[:, 2:] * MM + TEX / 2).astype(np.float32).reshape(size[1], size[0], 2)
        self.bg = cv2.remap(world.tex, m[:, :, 0], m[:, :, 1], cv2.INTER_AREA, borderValue=(50, 50, 52))
        self.bg = cv2.GaussianBlur(self.bg, (3, 3), 0)

    def bump(self, deg=1.0, mm=3.0):
        """Meglökött kamera."""
        a = dict(self.args); a["angle"] += deg; a["height"] += mm
        self.__init__(self.w, **a)

    def proj(self, P):
        q = (np.atleast_2d(P) - self.pos) @ self.R.T
        u = q[:, :2] / q[:, 2:] * self.f
        return u * (1 + self.k * (u ** 2).sum(1, keepdims=True)) * self.s + np.array(self.size) / 2

    def _tube(self, img, a, b, dia, col):
        p = self.proj(np.array([a, b]))
        depth = ((a + b) / 2 - self.pos) @ self.R[2]
        th = max(1, int(round(dia * self.f * self.s / depth)))
        cv2.line(img, *[tuple(int(v) for v in np.round(q * 16)) for q in p], col, th, cv2.LINE_AA, 4)

    def read(self):
        img = self.bg.copy()
        with self.w.lock:
            darts, hand = list(self.w.darts), self.w.hand
        for x, y, d, roll, ci in darts:
            t = np.array([x, y, 0.0])
            dk = self.w.dark
            self._tube(img, t, t + d * 28, 2.2, (60, 60, 62) if dk else (150, 150, 155))
            self._tube(img, t + d * 26, t + d * 76, 7, (48, 46, 46) if dk else (95, 92, 90))
            self._tube(img, t + d * 76, t + d * 118, 4.5, (30, 30, 30))
            e1 = np.cross(d, [1, 0, 0]); e1 /= np.linalg.norm(e1); e2 = np.cross(d, e1)
            for q in (0, math.pi / 2):
                w = e1 * math.cos(roll + q) + e2 * math.sin(roll + q)
                P = [t + d * 112 + w * 3, t + d * 122 + w * 18, t + d * 150 + w * 18, t + d * 150 - w * 18, t + d * 122 - w * 18, t + d * 112 - w * 3]
                cv2.fillPoly(img, [np.round(self.proj(np.array(P)) * 16).astype(np.int32)], (44, 40, 40) if dk else [(200, 120, 30), (40, 170, 240), (180, 60, 170)][ci], cv2.LINE_AA, 4)
        if hand:
            c = self.proj(np.array([[10, 20, -70.0]]))[0]
            cv2.ellipse(img, (int(c[0]), int(c[1])), (self.size[0] // 6, self.size[1] // 5), 20, 0, 360, (130, 160, 215), -1, cv2.LINE_AA)
        if self.w.light != 1 or self.w.flick:
            g = self.w.light * (1 + self.w.flick * np.sin(np.arange(self.size[1]) / 60 + np.random.uniform(0, 6.3)))
            img = np.clip(img * g[:, None, None], 0, 255).astype(np.uint8)
        if self.noise:
            n = np.empty(img.shape, np.int16); cv2.randn(n, 0, self.noise)
            img = np.clip(img.astype(np.int16) + n, 0, 255).astype(np.uint8)
        return True, img
