"""Játékmenet. Az állapot mindig az eseménylistából épül újra, ezért a visszavonás
és az utólagos javítás bármelyik dobásnál helyes eredményt ad."""
import math
import random
import uuid
from functools import lru_cache
from .board import label

CRICKET = [20, 19, 18, 17, 16, 15, 25]
MODES = dict(x01="X01", cricket="Cricket", killer="Killer", shanghai="Shanghai", clock="Körbe a táblán", bob27="Bob's 27", highscore="Legtöbb pont")
DEFAULT = dict(mode="x01", start=501, out="double", inn="single", legs=3, sets=1, rounds=7, lives=3, zone="double",
               bulloff=False, players=["Játékos 1", "Játékos 2"])


def _int(c, k, lo, hi, d):
    try:
        return min(hi, max(lo, int(c.get(k, d))))
    except (TypeError, ValueError):
        return d


def clean_config(c):
    d = dict(DEFAULT)
    d["mode"] = c.get("mode") if c.get("mode") in MODES else "x01"
    d["start"] = _int(c, "start", 101, 1001, 501)
    d["out"] = c.get("out") if c.get("out") in ("single", "double", "master") else "double"
    d["inn"] = "double" if c.get("inn") == "double" else "single"
    d["legs"], d["sets"] = _int(c, "legs", 1, 21, 3), _int(c, "sets", 1, 21, 1)
    d["rounds"] = _int(c, "rounds", 1, 20, 10 if d["mode"] == "highscore" else 7)
    d["lives"] = _int(c, "lives", 1, 9, 3)
    d["zone"] = "any" if c.get("zone") == "any" else "double"
    # oldalak: egy játékos vagy egy csapat; "members" az oldal tagjai dobási sorrendben
    raw = c.get("members") or [[p] for p in c.get("players", [])]
    names = c.get("players") or []
    seen, members, players = set(), [], []
    for i, side in enumerate(raw[:8]):
        m = []
        for p in side[:4]:
            p = str(p).strip()[:20]
            if p and p not in seen:
                seen.add(p); m.append(p)
        if m:
            nm = str(names[i]).strip()[:40] if len(m) > 1 and i < len(names) else ""
            members.append(m); players.append(nm or " + ".join(m))
    if not members:
        members, players = [["Játékos 1"]], ["Játékos 1"]
    if d["mode"] == "killer" and len(members) < 2:
        raise ValueError("A Killerhez legalább két játékos kell.")
    d["members"], d["players"] = members, players
    d["bulloff"] = bool(c.get("bulloff")) and len(members) > 1
    nums = c.get("numbers")
    if d["mode"] == "killer":
        ok = isinstance(nums, list) and len(nums) == len(members) and len(set(nums)) == len(nums) and all(n in range(1, 21) for n in nums)
        d["numbers"] = nums if ok else random.sample(range(1, 21), len(members))
    for k in ("tid", "mid"):
        if c.get(k) is not None:
            d[k] = str(c[k])[:40]
    return d


_ALL = [(n, m) for m in (3, 2, 1) for n in range(20, 0, -1)] + [(25, 2), (25, 1)]
_PREF = [20, 16, 8, 18, 12, 10, 4, 14, 6, 2, 19, 17, 15, 13, 11, 9, 7, 5, 3, 1, 25]


def _finishers(out):
    d = [(n, 2) for n in _PREF]
    if out == "single":
        return [(n, 1) for n in range(20, 0, -1)] + [(25, 1)] + d + [(n, 3) for n in range(20, 0, -1)]
    return d + ([(n, 3) for n in range(20, 0, -1)] if out == "master" else [])


# A megszokott dupla-kiszálló tábla
_CHART = {int(r.split()[0]): r.split()[1:] for r in """
    170 T20 T20 BULL;167 T20 T19 BULL;164 T20 T18 BULL;161 T20 T17 BULL;160 T20 T20 D20;158 T20 T20 D19;157 T20 T19 D20;156 T20 T20 D18;
    155 T20 T19 D19;154 T20 T18 D20;153 T20 T19 D18;152 T20 T20 D16;151 T20 T17 D20;150 T20 T18 D18;149 T20 T19 D16;148 T20 T20 D14;
    147 T20 T17 D18;146 T20 T18 D16;145 T20 T19 D14;144 T20 T20 D12;143 T20 T17 D16;142 T20 T14 D20;141 T20 T19 D12;140 T20 T20 D10;
    139 T20 T13 D20;138 T20 T18 D12;137 T20 T19 D10;136 T20 T20 D8;135 T20 T17 D12;134 T20 T14 D16;133 T20 T19 D8;132 T20 T16 D12;
    131 T20 T13 D16;130 T20 T20 D5;129 T19 T16 D12;128 T18 T14 D16;127 T20 T17 D8;126 T19 T19 D6;125 25 T20 D20;124 T20 T16 D8;
    123 T19 T16 D9;122 T18 T18 D7;121 T20 T11 D14;120 T20 20 D20;119 T19 T12 D13;118 T20 18 D20;117 T20 17 D20;116 T20 16 D20;
    115 T20 15 D20;114 T20 14 D20;113 T20 13 D20;112 T20 12 D20;111 T20 19 D16;110 T20 10 D20;109 T20 9 D20;108 T20 16 D16;
    107 T19 10 D20;106 T20 6 D20;105 T20 13 D16;104 T18 10 D20;103 T19 6 D20;102 T20 10 D16;101 T17 10 D20;100 T20 D20;
    99 T19 10 D16;98 T20 D19;97 T19 D20;96 T20 D18;95 T19 D19;94 T18 D20;93 T19 D18;92 T20 D16;
    91 T17 D20;90 T18 D18;89 T19 D16;88 T20 D14;87 T17 D18;86 T18 D16;85 T15 D20;84 T20 D12;
    83 T17 D16;82 T14 D20;81 T19 D12;80 T20 D10;79 T19 D11;78 T18 D12;77 T19 D10;76 T20 D8;
    75 T17 D12;74 T14 D16;73 T19 D8;72 T16 D12;71 T13 D16;70 T18 D8;69 T19 D6;68 T20 D4;
    67 T17 D8;66 T10 D18;65 T19 D4;64 T16 D8;63 T13 D12;62 T10 D16;61 T15 D8;50 10 D20;
""".replace("\n", "").split(";") if r.strip()}


@lru_cache(maxsize=None)
def checkout(score, darts, out):
    """Kiszálló javaslat a lehető legkevesebb nyíllal."""
    if score > 180 or score < 1:
        return None
    if out == "double" and len(_CHART.get(score, "xxxx")) <= darts:
        return list(_CHART[score])
    fin = {}
    for f in _finishers(out):
        fin.setdefault(f[0] * f[1], f)
    order = {f[0] * f[1]: i for i, f in reversed(list(enumerate(_finishers(out))))}
    if score in fin:
        return [label(*fin[score])]
    singles_first = sorted(_ALL, key=lambda t: (0 if t[1] == 1 and t[0] != 25 else 1 if t[1] == 3 else 2, -t[0]))
    if darts >= 2:
        best = None
        for t in singles_first:
            rest = score - t[0] * t[1]
            if rest in fin:
                k = (0 if t[1] == 1 and t[0] != 25 else 1 if t[1] == 3 else 2, order[rest])
                if best is None or k < best[0]:
                    best = (k, [label(*t), label(*fin[rest])])
        if best:
            return best[1]
    if darts >= 3:
        best = None
        for t in sorted(_ALL, key=lambda t: -t[0] * t[1]):
            rest = score - t[0] * t[1]
            if rest < 1:
                continue
            sub = checkout(rest, 2, out)
            if sub:
                k = (sum(not s.startswith("T") for s in sub[:-1]), t[1] != 3, sub[-1] in ("BULL",),
                     _PREF.index(int(sub[-1][1:])) if sub[-1][0] == "D" else 30)
                if best is None or k < best[0]:
                    best = (k, [label(*t)] + sub)
        if best:
            return best[1]
    return None


def _new_stats():
    return dict(darts=0, points=0, visits=0, f9_darts=0, f9_points=0, s60=0, s100=0, s140=0, s180=0, best=0,
                co_att=0, co_hit=0, best_co=0, best_leg=0, legs=0, marks=0, heat=[], seg={}, dbl={})


class Game:
    def __init__(self, config=None, events=None, gid=None):
        self.config = clean_config(config or DEFAULT)
        self.events = events or []
        self.id = gid or uuid.uuid4().hex[:12]
        self.replay()

    # ---- műveletek ----
    def add_dart(self, n, m, x=None, y=None, low=False, auto=False):
        s = self.state
        if s["winner"] is not None:
            return False
        if s["bull"]:
            if s["bull"]["done"]:
                return False
        elif len(s["visit"]) >= 3:
            return False
        self.events.append(dict(t="dart", n=n, m=m, x=x, y=y, low=low, auto=auto))
        self.replay()
        return True

    def next(self, only_if_darts=False, fill=False):
        """fill: a körből hiányzó nyilak mellé mentek (üres körnél csak akkor, ha tudjuk, hogy dobtak)."""
        s = self.state
        if s["winner"] is not None or (only_if_darts and not s["visit"]) or (s["bull"] and not s["bull"]["done"]):
            return False
        if fill and not s["bull"] and not s["bust"] and not s["legwon"]:
            for _ in range(3 - len(s["visit"])):
                self.events.append(dict(t="dart", n=0, m=0, x=None, y=None, low=False, auto=False, fill=True))
            self.replay()
            if self.state["legwon"]:             # a kör lezárása eldöntötte a leget: előbb a megerősítő ablak jön
                return True
        self.events.append(dict(t="next"))
        self.replay()
        return True

    def undo(self):
        if not self.events:
            return False
        last = self.events.pop()
        while last["t"] == "next" and self.events and self.events[-1].get("fill"):      # a pótolt mellék a továbblépéssel együtt tűnnek el
            self.events.pop()
        self.replay()
        return True

    def correct(self, i, n, m, fell=False):
        if not (0 <= i < len(self.events)) or self.events[i]["t"] != "dart":
            return False
        self.events[i] = dict(t="dart", n=n, m=m, x=None, y=None, low=False, auto=False, fixed=True, fell=fell)
        self.replay()
        return True

    # ---- újraszámolás ----
    def replay(self):
        c = self.config
        mode, n = c["mode"], len(c["players"])
        P = [dict(name=nm, members=c["members"][i], legs=0, sets=0, legs_total=0, points=0, darts=0, marks_total=0, turns=0,
                  number=c["numbers"][i] if mode == "killer" else None) for i, nm in enumerate(c["players"])]
        S = {m: _new_stats() for side in c["members"] for m in side}
        g = dict(cur=0, leg_starter=0, set_starter=0, winner=None, leg_no=1, set_no=1)
        bull = dict(left=list(range(n)), throws=[], done=False, first=None) if c["bulloff"] else None
        limit = {"bob27": 21, "shanghai": c["rounds"], "highscore": c["rounds"]}.get(mode)

        def new_leg():
            for p in P:
                p.update(score={"x01": c["start"], "bob27": 27}.get(mode, 0), opened=c["inn"] == "single" or mode != "x01",
                         marks={k: 0 for k in CRICKET}, leg_darts=0, leg_turns=0, step=0, alive=True, out_at=None,
                         lives=c["lives"], killer=False)

        def target(p):
            """Az aktuális célszám a körökre bontott játékokban."""
            if mode == "clock":
                return p["step"] + 1 if p["step"] < 20 else 25
            r = p["leg_turns"]
            if mode == "bob27":
                return r + 1 if r < 20 else 25
            if mode == "shanghai":
                return r % 20 + 1

        def new_visit():
            p = P[g["cur"]]
            g.update(visit=[], bust=False, legwon=False, vpoints=0, start_score=p["score"], start_open=p["opened"],
                     closed=False, hits=set(), thrower=p["members"][p["turns"] % len(p["members"])], target=target(p))

        new_leg(); new_visit()

        def award(i, by=None):
            p = P[i]
            g["legwon"], g["leg_winner"] = True, i
            p["legs"] += 1; p["legs_total"] += 1
            if by:
                S[by]["legs"] += 1
            g["setwon"] = p["legs"] >= c["legs"]
            if g["setwon"]:
                p["sets"] += 1
                if p["sets"] >= c["sets"]:
                    g["winner"] = i

        def close_visit():
            """A kör lezárása: a 3. nyílnál vagy kiszedéskor, egyszer."""
            if g["closed"]:
                return
            g["closed"] = True
            i = g["cur"]; p = P[i]
            if mode == "bob27" and not g["hits"]:
                v = 2 * g["target"]
                p["score"] -= v; g["vpoints"] = -v
                if p["score"] <= 0:
                    p["alive"], p["out_at"] = False, p["leg_turns"]
            p["leg_turns"] += 1; p["turns"] += 1
            st = S[g["thrower"]]
            if mode in ("x01", "highscore"):
                v = g["vpoints"]
                st["visits"] += 1
                st["best"] = max(st["best"], v)
                for k, lo, hi in (("s60", 60, 99), ("s100", 100, 139), ("s140", 140, 179), ("s180", 180, 180)):
                    st[k] += lo <= v <= hi
            if limit and not g["legwon"]:
                live = [k for k in range(n) if P[k]["alive"]]
                if not live:
                    award(max(range(n), key=lambda k: (P[k]["out_at"], P[k]["score"], -k)))
                elif len(live) == 1 and n > 1:
                    award(live[0])
                elif len({P[k]["leg_turns"] for k in live}) == 1 and P[live[0]]["leg_turns"] >= limit:
                    top = max(P[k]["score"] for k in live)
                    lead = [k for k in live if P[k]["score"] == top]
                    if len(lead) == 1:              # holtversenynél még egy kör jön
                        award(lead[0])

        def throw(i, e):
            p, st = P[g["cur"]], S[g["thrower"]]
            d = dict(e, i=i, label=label(e["n"], e["m"]), ignored=False)
            d.pop("t")
            g["visit"].append(d)
            if g["bust"] or g["legwon"] or g["winner"] is not None or not p["alive"]:
                d["ignored"] = True
                return
            solo = len(p["members"]) == 1
            p["darts"] += 1; p["leg_darts"] += 1; st["darts"] += 1
            num, mul = e["n"], e["m"]
            v = num * mul
            st["seg"][d["label"]] = st["seg"].get(d["label"], 0) + 1
            if e.get("x") is not None:
                st["heat"].append([round(e["x"]), round(e["y"])])
            if mode == "x01":
                f9 = solo and p["leg_darts"] <= 9
                st["f9_darts"] += f9
                was = p["score"]
                if c["out"] == "double" and p["opened"] and not e.get("fill") and (was == 50 or (was <= 40 and was % 2 == 0)):
                    k = "BULL" if was == 50 else f"D{was // 2}"
                    a = st["dbl"].setdefault(k, [0, 0]); a[1] += 1
                    st["co_att"] += 1
                    if mul == 2 and v == was:
                        a[0] += 1; st["co_hit"] += 1
                if not p["opened"]:
                    if mul != 2:
                        return
                    p["opened"] = True
                rem = was - v
                okout = c["out"] == "single" or mul == 2 or (c["out"] == "master" and mul == 3)
                if rem < 0 or (rem == 1 and c["out"] != "single") or (rem == 0 and not okout):
                    g["bust"] = True
                    p["points"] -= g["vpoints"]; st["points"] -= g["vpoints"]
                    if solo:
                        st["f9_points"] -= g.get("f9v", 0) if g["visit"][0]["i"] == g.get("f9i") else 0
                    g["vpoints"] = 0
                    p["score"], p["opened"] = g["start_score"], g["start_open"]
                    return
                p["score"] = rem; p["points"] += v; st["points"] += v; g["vpoints"] += v
                if f9:
                    if g.get("f9i") != g["visit"][0]["i"]:
                        g["f9i"], g["f9v"] = g["visit"][0]["i"], 0
                    g["f9v"] += v; st["f9_points"] += v
                if rem == 0:
                    st["best_co"] = max(st["best_co"], g["start_score"])
                    if solo:
                        st["best_leg"] = min(st["best_leg"] or 999, p["leg_darts"])
                    award(g["cur"], g["thrower"])
            elif mode == "cricket":
                if num in p["marks"]:
                    before = p["marks"][num]
                    extra = max(0, before + mul - 3)
                    p["marks"][num] = min(3, before + mul)
                    scores = extra and any(q["marks"][num] < 3 for q in P if q is not p)
                    if scores:
                        p["score"] += extra * num; g["vpoints"] += extra * num
                    k = mul if scores else mul - extra
                    p["marks_total"] += k; st["marks"] += k
                if all(k == 3 for k in p["marks"].values()) and all(p["score"] >= q["score"] for q in P):
                    award(g["cur"], g["thrower"])
            elif mode == "highscore":
                p["score"] += v; g["vpoints"] += v; p["points"] += v; st["points"] += v
            elif mode == "clock":
                if num == target(p):
                    p["step"] += 1
                    if p["step"] == 21:
                        award(g["cur"], g["thrower"])
            elif mode == "shanghai":
                if num == g["target"]:
                    p["score"] += v; g["vpoints"] += v; g["hits"].add(mul)
                    if g["hits"] == {1, 2, 3}:
                        award(g["cur"], g["thrower"])
            elif mode == "bob27":
                if num == g["target"] and mul == 2:
                    g["hits"].add(len(g["visit"])); p["score"] += v; g["vpoints"] += v
            elif mode == "killer":
                if num and num != 25 and (mul == 2 or c["zone"] == "any"):
                    for q in P:
                        if q["alive"] and q["number"] == num:
                            if q is p and not p["killer"]:
                                p["killer"] = True
                            elif p["killer"]:
                                q["lives"] -= 1
                                if q["lives"] <= 0:
                                    q["alive"] = False
                    live = [k for k in range(n) if P[k]["alive"]]
                    if len(live) == 1:
                        award(live[0])
            if len(g["visit"]) == 3 or g["legwon"]:
                close_visit()

        def bull_throw(i, e):
            who = bull["left"][len(bull["throws"])]
            dist = math.hypot(e["x"], e["y"]) if e.get("x") is not None else {(25, 2): 3.0, (25, 1): 11.0}.get((e["n"], e["m"]), 200.0)
            d = dict(e, i=i, label=label(e["n"], e["m"]), ignored=False, player=who, dist=round(dist, 1))
            d.pop("t")
            bull["throws"].append(d)
            if len(bull["throws"]) == len(bull["left"]):
                best = min(t["dist"] for t in bull["throws"])
                lead = [t["player"] for t in bull["throws"] if t["dist"] - best < 0.5]
                bull.update(done=True, first=lead[0] if len(lead) == 1 else None, tie=lead)

        for i, e in enumerate(self.events):
            if bull:
                if e["t"] == "dart":
                    if not bull["done"]:
                        bull_throw(i, e)
                elif bull["done"]:
                    if bull["first"] is None:
                        bull = dict(left=bull["tie"], throws=[], done=False, first=None)
                    else:
                        g["cur"] = g["leg_starter"] = g["set_starter"] = bull["first"]
                        bull = None
                        new_visit()
            elif e["t"] == "dart":
                throw(i, e)
            elif g["winner"] is None:
                close_visit()
                if g["winner"] is not None:
                    break
                if g["legwon"]:
                    if g["setwon"]:
                        for p in P:
                            p["legs"] = 0
                        g["set_starter"] = (g["set_starter"] + 1) % n
                        g["leg_starter"] = g["set_starter"]
                        g["set_no"] += 1; g["leg_no"] = 1
                    else:
                        g["leg_starter"] = (g["leg_starter"] + 1) % n
                        g["leg_no"] += 1
                    g["cur"] = g["leg_starter"]
                    new_leg()
                else:
                    for _ in range(n):
                        g["cur"] = (g["cur"] + 1) % n
                        if P[g["cur"]]["alive"]:
                            break
                new_visit()

        name_t = lambda t: "Bull" if t == 25 else str(t)
        for i, p in enumerate(P):
            p["avg"] = round(3 * p["points"] / p["darts"], 1) if p["darts"] else 0.0
            mpr = 3 * p["marks_total"] / p["darts"] if p["darts"] else 0.0
            p["show"], p["sub"] = str(p["score"]), ""
            p["stat"] = ["Átlag", p["avg"]] if mode in ("x01", "highscore") else ["Találat körönként", round(mpr, 1)] if mode == "cricket" else None
            if mode == "clock":
                p["show"] = "Kész" if p["step"] > 20 else name_t(target(p))
                p["sub"] = f"{p['step']} megvan a 21-ből"
            elif mode == "killer":
                p["show"] = "♥" * max(0, p["lives"]) or "–"
                p["sub"] = "Kiesett" if not p["alive"] else f"Száma: {p['number']}" + (", gyilkos" if p["killer"] else "")
            elif mode == "bob27" and not p["alive"]:
                p["sub"] = "Kiesett"
            p["thrower"] = g["thrower"] if i == g["cur"] else p["members"][p["turns"] % len(p["members"])]
        p = P[g["cur"]]
        hint = goal = None
        left = 3 - len(g["visit"])
        playing = g["winner"] is None and not g["legwon"] and not bull and left > 0 and p["alive"]
        if mode == "x01" and playing and not g["bust"] and p["opened"]:
            hint = checkout(p["score"], left, c["out"])
        elif playing:
            if mode == "clock":
                goal = name_t(target(p))
            elif mode == "shanghai":
                goal = name_t(g["target"])
            elif mode == "bob27":
                goal = "Bull" if g["target"] == 25 else f"D{g['target']}"
            elif mode == "killer":
                pre = "D" if c["zone"] == "double" else ""
                goal = f"{pre}{p['number']}" if not p["killer"] else " ".join(f"{pre}{q['number']}" for q in P if q["alive"] and q is not p)
        rnd = None
        if limit:
            rnd = [min(p["leg_turns"] + (0 if g["closed"] else 1), max(limit, p["leg_turns"])), limit]
        cur = g["cur"]
        if bull:
            k = len(bull["throws"])
            cur = bull["left"][k] if not bull["done"] else (bull["first"] if bull["first"] is not None else bull["tie"][0])
        if g["winner"] is not None:
            for m in P[g["winner"]]["members"]:
                S[m]["won"] = 1
        self.stats = S
        self.state = dict(id=self.id, config=c, players=P, current=cur, visit=bull["throws"] if bull else g["visit"], bull=bull,
                          bust=g["bust"], legwon=g["legwon"], leg_winner=g.get("leg_winner") if g["legwon"] else None,
                          winner=g["winner"], visit_points=g["vpoints"], leg_no=g["leg_no"], set_no=g["set_no"],
                          starter=g["leg_starter"], hint=hint, goal=goal, round=rnd, mode_name=MODES[mode],
                          can_undo=bool(self.events))
