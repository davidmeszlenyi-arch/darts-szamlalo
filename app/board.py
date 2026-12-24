"""Dartstábla-geometria. Koordináták mm-ben: x jobbra, y LEFELÉ, origó a bull közepe, a 20-as felül."""
import math
import numpy as np

ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]
R_BULL, R_OUTER_BULL = 6.35, 15.9
R_TRIPLE_IN, R_TRIPLE_OUT = 99.0, 107.0
R_DOUBLE_IN, R_DOUBLE_OUT = 162.0, 170.0
R_BOARD = 225.5


def polar(r, deg):
    """deg: a 20-as közepétől az óramutató járása szerint."""
    a = np.radians(deg)
    return np.stack([r * np.sin(a), -r * np.cos(a)], axis=-1)


# A kézi kalibráció négy pontja: a dupla gyűrű külső drótja ezeknél a szektorhatároknál
CAL_ANGLES = [9, 99, 189, 279]
CAL_NAMES = ["20 | 1", "6 | 10", "3 | 19", "11 | 14"]
CAL_POINTS = polar(np.full(4, R_DOUBLE_OUT), np.array(CAL_ANGLES, float))


def score_at(x, y):
    """-> (szám, szorzó). Mellé: (0, 0). Bull: (25, 1) / (25, 2)."""
    r = math.hypot(x, y)
    if r <= R_BULL:
        return 25, 2
    if r <= R_OUTER_BULL:
        return 25, 1
    if r > R_DOUBLE_OUT:
        return 0, 0
    n = ORDER[int(((math.degrees(math.atan2(x, -y)) + 9) % 360) // 18) % 20]
    if R_TRIPLE_IN <= r <= R_TRIPLE_OUT:
        return n, 3
    if r >= R_DOUBLE_IN:
        return n, 2
    return n, 1


def wire_distance(x, y):
    """Távolság a legközelebbi dróttól (mm) – a bizonytalan találatok jelzéséhez."""
    r = math.hypot(x, y)
    d = min(abs(r - q) for q in (R_BULL, R_OUTER_BULL, R_TRIPLE_IN, R_TRIPLE_OUT, R_DOUBLE_IN, R_DOUBLE_OUT))
    if R_OUTER_BULL < r < R_DOUBLE_OUT:
        a = (math.degrees(math.atan2(x, -y)) + 9) % 18
        d = min(d, r * math.radians(min(a, 18 - a)))
    return d


def label(n, m):
    if n == 0:
        return "0"
    if n == 25:
        return "BULL" if m == 2 else "25"
    return {1: "", 2: "D", 3: "T"}[m] + str(n)
