"""Javítási napló: mit mért a program, és mire javították. Ebből látszik, hol és hogyan téved."""
import json
import os
import threading
import time
from collections import Counter

from . import board as B

ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]
KEEP, KEEP_IMG = 400, 30

KINDS = {   # fajta: (megnevezés, mit érdemes tenni)
    "kimaradt": ("Nem vette észre a nyilat", "Állítsd lejjebb az érzékenységi küszöböt, és nézd meg, elég fényes-e a kép mindhárom kamerán."),
    "nem_merte": ("Látta, de nem tudta megmérni (?)", "Többnyire két nyíl takarja egymást, vagy életlen a kép. Ellenőrizd az élességet."),
    "melle": ("Mellének vette, pedig bent volt", "A kalibráció lehet pontatlan: üres táblánál kalibrálj újra."),
    "szomszed": ("A szomszéd számot adta", "A kalibráció kicsit el van fordulva: üres táblánál kalibrálj újra."),
    "gyuru": ("Jó szám, rossz gyűrű", "Életlen kép vagy kis kalibrációs hiba: élesíts, aztán kalibrálj újra."),
    "nem_volt": ("Beírt egy nyilat, ami mellé ment", "Ha dobás nélkül is beír, állítsd feljebb az érzékenységi küszöböt."),
    "messze": ("Egészen más számot adott", "Az egyik kamera számozása lehet elfordulva: nyomd meg a Számok ellenőrzése gombot."),
}


def kind(was, now):
    if was is None or was.get("fill"):
        return "kimaradt"
    if was.get("unknown"):
        return "nem_merte"
    if was["n"] == 0:
        return "melle"
    if now["n"] == 0:
        return "nem_volt"
    if was["n"] == now["n"] or 25 in (was["n"], now["n"]):
        return "gyuru"
    return "szomszed" if abs(turn(was["n"], now["n"])) == 1 else "messze"


def turn(a, b):
    """Hány szelettel van b az a után, az óramutató járása szerint (-9..10)."""
    d = (ORDER.index(b) - ORDER.index(a)) % 20
    return d - 20 if d > 10 else d


class Corrections:
    def __init__(self, folder):
        self.dir, self.path, self.lock = folder, folder / "javitasok.json", threading.Lock()
        try:
            d = json.loads(self.path.read_text("utf-8"))
            self.items, self.seen = d["items"], d["seen"]
        except (OSError, ValueError, KeyError, TypeError):
            self.items, self.seen = [], 0

    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(seen=self.seen, items=self.items), ensure_ascii=False), "utf-8")
        os.replace(tmp, self.path)

    def dart(self):
        self.seen += 1

    def add(self, game, i, was, now, again=False):
        """was: a gépi mérés (None: kimaradt nyíl). again: ugyanazt a dobást javítják újra. -> az új tétel, ha képet is kell menteni hozzá"""
        old = next((r for r in reversed(self.items) if r["game"] == game and r["i"] == i), None) if again else None
        if again and not old:
            return None                                                  # kézzel beírt dobás javítása: nem gépi hiba
        if old:
            was = old["was"]
        w = None if was is None else {k: was.get(k) for k in ("n", "m", "x", "y", "low", "unknown", "fill")}
        real = w and not w["fill"] and not w["unknown"]
        if real and (w["n"], w["m"]) == (now["n"], now["m"]) or (w and w["fill"] and now["n"] == 0):     # mégis a gépnek volt igaza
            if old:
                self.items.remove(old)
                self.save()
            return None
        if old:
            old.update(now=now, kind=kind(w, now))
            self.save()
            return None
        r = dict(id=int(time.time() * 1000), game=game, i=i, was=w, now=now, kind=kind(w, now))
        self.items = (self.items + [r])[-KEEP:]
        self.save()
        return r

    def images(self, r, files):
        """files: {név: jpg}"""
        with self.lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            for k, b in files.items():
                (self.dir / f"{r['id']}-{k}.jpg").write_bytes(b)
            ids = sorted({p.name.split("-")[0] for p in self.dir.glob("*.jpg")})
            for p in list(self.dir.glob("*.jpg")):
                if p.name.split("-")[0] in ids[:-KEEP_IMG]:
                    p.unlink(missing_ok=True)

    def files(self):
        with self.lock:
            return [(p.name, p.read_bytes()) for p in sorted(self.dir.glob("*")) if p.suffix in (".jpg", ".json")]

    def clear(self):
        with self.lock:
            for p in self.dir.glob("*.jpg"):
                p.unlink(missing_ok=True)
        self.items, self.seen = [], 0
        self.save()

    def summary(self):
        kinds = Counter(r["kind"] for r in self.items)
        nums = Counter(r["now"]["n"] for r in self.items if r["now"]["n"])
        rows = []
        for k, c in kinds.most_common():
            text = KINDS[k][1]
            if k == "szomszed":
                d = [turn(r["was"]["n"], r["now"]["n"]) for r in self.items if r["kind"] == k]
                if c >= 3 and max(d.count(1), d.count(-1)) < .8 * c:
                    text = "Hol az egyik, hol a másik irányba téved: inkább életlen vagy mozgó kép okozza. Ellenőrizd az élességet és a kamerák rögzítését."
            rows.append(dict(name=KINDS[k][0], count=c, tip=text))
        lab = lambda d: "nem látta" if d is None or d["fill"] else "?" if d["unknown"] else "Mellé" if d["n"] == 0 else B.label(d["n"], d["m"])
        spots = [dict(x=r["was"]["x"], y=r["was"]["y"]) for r in self.items[-80:] if r["was"] and r["was"]["x"] is not None]
        return dict(seen=self.seen, wrong=len(self.items), kinds=rows, numbers=[dict(n="Bull" if n == 25 else str(n), count=c) for n, c in nums.most_common(5)],
                    spots=spots, last=[f"{lab(r['was'])} → {'Mellé' if r['now']['n'] == 0 else B.label(r['now']['n'], r['now']['m'])}" for r in self.items[:-9:-1]])
