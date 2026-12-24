"""Játékosok, meccsek és bajnokságok tárolása (SQLite)."""
import json
import sqlite3
import time

COLORS = ["#c8322b", "#2f6fb5", "#f2b632", "#8a4fa3", "#e07b2e", "#1b8a56", "#d65f8c", "#3aa6a0"]
PATTERNS = ["sima", "felezett", "csikos", "ek", "negyed", "keret"]
SUMS = ("darts", "points", "visits", "f9_darts", "f9_points", "s60", "s100", "s140", "s180", "co_att", "co_hit", "legs", "marks")


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""create table if not exists players(name text primary key, color text, pattern text, created real);
            create table if not exists matches(id text primary key, time real, finished int, data text);
            create table if not exists tournaments(id text primary key, time real, data text);""")
        if "reset" not in [r[1] for r in self.db.execute("pragma table_info(players)")]:
            self.db.execute("alter table players add column reset real default 0")
            self.db.commit()

    # ---- játékosok ----
    def ensure(self, names):
        for nm in names:
            if not self.db.execute("select 1 from players where name=?", (nm,)).fetchone():
                k = self.db.execute("select count(*) from players").fetchone()[0]
                self.db.execute("insert into players(name,color,pattern,created) values(?,?,?,?)", (nm, COLORS[k % 8], PATTERNS[(k + k // 8) % 6], time.time()))
        self.db.commit()

    def players(self):
        return {r[0]: dict(color=r[1], pattern=r[2]) for r in self.db.execute("select name,color,pattern from players order by name collate nocase")}

    def save_player(self, old, name, color, pattern):
        name = str(name).strip()[:20]
        if not name:
            raise ValueError("Adj meg egy nevet.")
        color = color if color in COLORS else COLORS[0]
        pattern = pattern if pattern in PATTERNS else PATTERNS[0]
        have = self.players()
        if name != old and name in have:
            raise ValueError(f"Már van {name} nevű játékos.")
        with self.db:
            if old in have:
                self.db.execute("update players set name=?,color=?,pattern=? where name=?", (name, color, pattern, old))
                if name != old:
                    self._rename(old, name)
            else:
                self.db.execute("insert into players(name,color,pattern,created) values(?,?,?,?)", (name, color, pattern, time.time()))

    def _rename(self, old, new):
        def side(p):
            if p["members"] == [old]:
                p["name"] = new
            elif old in p["members"] and p["name"] == " + ".join(p["members"]):
                p["name"] = " + ".join(new if m == old else m for m in p["members"])
            p["members"] = [new if m == old else m for m in p["members"]]
        for mid, raw in self.db.execute("select id,data from matches").fetchall():
            d = json.loads(raw)
            if old in d["stats"]:
                d["stats"][new] = d["stats"].pop(old)
                for p in d["sides"]:
                    side(p)
                self.db.execute("update matches set data=? where id=?", (json.dumps(d, ensure_ascii=False), mid))
        for tid, raw in self.db.execute("select id,data from tournaments").fetchall():
            d = json.loads(raw)
            for p in d["entrants"]:
                side(p)
            self.db.execute("update tournaments set data=? where id=?", (json.dumps(d, ensure_ascii=False), tid))

    def reset_player(self, name):
        """Nullázás: a játékos statisztikája innentől újraindul. A meccsek megmaradnak, így a többieké nem változik."""
        with self.db:
            self.db.execute("update players set reset=? where name=?", (time.time(), name))

    def _resets(self):
        return {n: r or 0 for n, r in self.db.execute("select name,reset from players")}

    def delete_player(self, name):
        with self.db:
            self.db.execute("delete from players where name=?", (name,))

    # ---- meccsek ----
    def save_match(self, game):
        s = game.state
        if not any(p["darts"] for p in s["players"]):
            return
        row = dict(mode=s["config"]["mode"], mode_name=s["mode_name"], start=s["config"]["start"], winner=s["winner"],
                   sides=[dict(name=p["name"], members=p["members"], legs=p["legs_total"], sets=p["sets"], show=p["show"]) for p in s["players"]],
                   stats=game.stats)
        t = self.db.execute("select time from matches where id=?", (game.id,)).fetchone()
        with self.db:
            self.db.execute("insert or replace into matches values(?,?,?,?)",
                            (game.id, t[0] if t else time.time(), int(s["winner"] is not None), json.dumps(row, ensure_ascii=False)))

    def drop_match(self, gid):
        with self.db:
            self.db.execute("delete from matches where id=?", (gid,))

    def _rows(self):
        for t, fin, raw in self.db.execute("select time,finished,data from matches order by time"):
            yield t, bool(fin), json.loads(raw)

    @staticmethod
    def _side(d, name):
        return next((i for i, p in enumerate(d["sides"]) if name in p["members"]), None)

    @staticmethod
    def _rates(a):
        r = lambda x, y, k=1: round(k * x / y, 1) if y else None
        return dict(avg=r(a["points"], a["darts"], 3), f9=r(a["f9_points"], a["f9_darts"], 3), co=r(a["co_hit"], a["co_att"], 100))

    def summary(self):
        out = {n: dict(name=n, **p, matches=0, wins=0, x=dict.fromkeys(SUMS, 0)) for n, p in self.players().items()}
        zero = self._resets()
        for t, fin, d in self._rows():
            for n, st in d["stats"].items():
                if n not in out or t <= zero[n]:
                    continue
                o = out[n]
                if fin and len(d["sides"]) > 1:
                    o["matches"] += 1
                    o["wins"] += d["winner"] == self._side(d, n)
                if d["mode"] == "x01":
                    for k in SUMS:
                        o["x"][k] += st[k]
        res = []
        for o in out.values():
            x = o.pop("x")
            res.append(o | self._rates(x) | dict(s180=x["s180"], darts=x["darts"]))
        return res

    def player(self, name):
        me = self.players().get(name)
        if not me:
            return None
        x = dict.fromkeys(SUMS, 0)
        best = dict(visit=0, co=0, leg=0, avg=0)
        heat, trend, dbl, vs, recent, seg = [], [], {}, {}, [], {}
        matches = wins = total = 0
        zero = self._resets()[name]
        for t, fin, d in self._rows():
            st = d["stats"].get(name)
            if not st or t <= zero:
                continue
            i = self._side(d, name)
            total += st["darts"]
            heat += st["heat"]
            for k, v in st["seg"].items():
                seg[k] = seg.get(k, 0) + v
            versus = [p["name"] for k, p in enumerate(d["sides"]) if k != i]
            won = fin and d["winner"] == i
            if fin and versus:
                matches += 1; wins += won
                if len(versus) == 1:
                    a = vs.setdefault(versus[0], [0, 0]); a[0 if won else 1] += 1
            row = dict(time=t, mode=str(d["start"]) if d["mode"] == "x01" else d["mode_name"], vs=versus, won=won if versus else None,
                       finished=fin, score=[d["sides"][i]["legs"], [p["legs"] for k, p in enumerate(d["sides"]) if k != i]], avg=None)
            if d["mode"] == "x01" and st["darts"]:
                for k in SUMS:
                    x[k] += st[k]
                row["avg"] = round(3 * st["points"] / st["darts"], 1)
                best["visit"] = max(best["visit"], st["best"]); best["co"] = max(best["co"], st["best_co"])
                if st["best_leg"] and d["start"] == 501:
                    best["leg"] = min(best["leg"] or 999, st["best_leg"])
                if st["darts"] >= 9:
                    trend.append(dict(time=t, avg=row["avg"], vs=versus))
                    if fin:
                        best["avg"] = max(best["avg"], row["avg"])
                for k, (h, a) in st["dbl"].items():
                    b = dbl.setdefault(k, [0, 0]); b[0] += h; b[1] += a
            recent.append(row)
        return dict(name=name, **me, matches=matches, wins=wins, total=total, x=x, **self._rates(x), best=best, heat=heat[-4000:],
                    trend=trend[-30:], doubles=sorted(([k, *v] for k, v in dbl.items()), key=lambda r: (-r[2], r[0]))[:8],
                    versus=sorted(([k, *v] for k, v in vs.items()), key=lambda r: -(r[1] + r[2]))[:8], recent=recent[::-1][:12],
                    top=sorted(seg.items(), key=lambda r: -r[1])[:6])

    # ---- bajnokságok ----
    def save_tournament(self, t):
        with self.db:
            self.db.execute("insert or replace into tournaments values(?,?,?)", (t["id"], t["time"], json.dumps(t, ensure_ascii=False)))

    def delete_tournament(self, tid):
        with self.db:
            self.db.execute("delete from tournaments where id=?", (tid,))

    def tournaments(self):
        return [json.loads(r[0]) for r in self.db.execute("select data from tournaments order by time desc")]
