"""Helyi bajnokság: csoportkör (körmérkőzés), egyenes kiesés, vagy a kettő egymás után."""
import random
import time
import uuid


def _seeds(n):
    s = [0]
    while len(s) < n:
        s = [x for a in s for x in (a, 2 * len(s) - 1 - a)]
    return s


def _pow2(n):
    k = 2
    while k < n:
        k *= 2
    return k


def create(name, entrants, kind, groups, config, rng=random):
    """entrants: [[név, ...], ...] – egy játékos vagy egy páros."""
    n = len(entrants)
    if n < 2:
        raise ValueError("Legalább két résztvevő kell.")
    if n > 32:
        raise ValueError("Legfeljebb 32 résztvevő lehet.")
    e = [dict(name=" + ".join(m), members=m) for m in entrants]
    rng.shuffle(e)
    t = dict(id=uuid.uuid4().hex[:10], time=time.time(), name=str(name).strip()[:40] or "Bajnokság", kind=kind, entrants=e, config=config, groups=[], ko=[], matches={})
    if kind != "ko":
        g = 1 if kind == "group" else groups
        if kind == "both" and (g not in (1, 2, 4, 8) or n < 3 * g):
            raise ValueError("Csoportonként legalább három résztvevő kell. Válassz kevesebb csoportot.")
        t["groups"] = [list(range(i, n, g)) for i in range(g)]
        for gi, grp in enumerate(t["groups"]):
            ring = grp + ([None] if len(grp) % 2 else [])      # körmérkőzés sorsolása
            for r in range(len(ring) - 1):
                for k in range(len(ring) // 2):
                    a, b = ring[k], ring[-1 - k]
                    if a is not None and b is not None:
                        i = f"g{gi}-{r}-{k}"
                        t["matches"][i] = dict(id=i, stage="group", group=gi, round=r, a=a if r % 2 else b, b=b if r % 2 else a, w=None, s=None)
                ring = [ring[0], ring[-1]] + ring[1:-1]
    if kind != "group":
        size = _pow2(n) if kind == "ko" else 2 * groups
        r = 0
        while size > 1:
            ids = [f"k{r}-{i}" for i in range(size // 2)]
            t["ko"].append(ids)
            for i in ids:
                t["matches"][i] = dict(id=i, stage="ko", round=r, a=None, b=None, w=None, s=None, bye=False)
            size //= 2; r += 1
    rebuild(t)
    return t


def table(t, gi):
    """Csoporttabella: győzelem, legkülönbség, nyert leg, egymás elleni eredmény."""
    rows = {i: dict(i=i, played=0, won=0, lf=0, la=0) for i in t["groups"][gi]}
    ms = [m for m in t["matches"].values() if m["stage"] == "group" and m["group"] == gi and m["w"] is not None]
    for m in ms:
        s = m["s"] or ([1, 0] if m["w"] == m["a"] else [0, 1])
        for me, f, a in ((m["a"], s[0], s[1]), (m["b"], s[1], s[0])):
            r = rows[me]
            r["played"] += 1; r["won"] += m["w"] == me; r["lf"] += f; r["la"] += a
    key = lambda r: (r["won"], r["lf"] - r["la"], r["lf"])

    def h2h(r):
        return sum(m["w"] == r["i"] for m in ms if r["i"] in (m["a"], m["b"]) and any(
            o["i"] in (m["a"], m["b"]) and o is not r and key(o) == key(r) for o in rows.values()))
    return sorted(rows.values(), key=lambda r: (*key(r), h2h(r), -r["i"]), reverse=True)


def rebuild(t):
    """Az ágrajz újraszámolása; ha egy ág résztvevője megváltozik, a későbbi eredménye törlődik."""
    M = t["matches"]
    group_done = all(m["w"] is not None for m in M.values() if m["stage"] == "group")
    if t["ko"]:
        first = t["ko"][0]
        if t["groups"]:
            pairs = [(None, None)] * len(first)
            if group_done:
                g = len(t["groups"])
                q = [[r["i"] for r in table(t, k)[:2]] for k in range(g)]
                if g == 1:
                    pairs = [(q[0][0], q[0][1])]
                else:       # A1–B2, C1–D2 … | B1–A2, D1–C2 …: csoporttársak csak a döntőben találkozhatnak
                    pairs = [(q[k][0], q[k + 1][1]) for k in range(0, g, 2)] + [(q[k + 1][0], q[k][1]) for k in range(0, g, 2)]
        else:
            n = len(t["entrants"]); o = _seeds(2 * len(first))
            pairs = [tuple(x if x < n else None for x in o[2 * k:2 * k + 2]) for k in range(len(first))]
        for r, ids in enumerate(t["ko"]):
            if r:
                p = t["ko"][r - 1]
                pairs = [(M[p[2 * k]]["w"], M[p[2 * k + 1]]["w"]) for k in range(len(ids))]
            for k, i in enumerate(ids):
                m = M[i]
                if (m["a"], m["b"]) != pairs[k]:
                    m.update(a=pairs[k][0], b=pairs[k][1], w=None, s=None)
                if r == 0 and not t["groups"]:
                    m["bye"] = m["b"] is None or m["a"] is None
                    if m["bye"]:
                        m["w"] = m["a"] if m["b"] is None else m["b"]
    last = M[t["ko"][-1][0]] if t["ko"] else None
    t["champion"] = last["w"] if last else (table(t, 0)[0]["i"] if group_done else None)


def view(t):
    """A felületnek szánt nézet, tabellákkal és a következő meccsel."""
    ready = [m["id"] for m in t["matches"].values() if m["w"] is None and m["a"] is not None and m["b"] is not None]
    return t | dict(tables=[table(t, g) for g in range(len(t["groups"]))],
                    ready=sorted(ready, key=lambda i: (t["matches"][i]["stage"] == "ko", t["matches"][i]["round"], i)))


def result(t, mid, winner, score):
    """winner: 'a' | 'b' | None"""
    m = t["matches"].get(mid)
    if not m or m.get("bye") or m["a"] is None or m["b"] is None:
        raise ValueError("Ez a meccs még nem játszható.")
    m["w"] = {"a": m["a"], "b": m["b"]}.get(winner)
    m["s"] = score if m["w"] is not None else None
    rebuild(t)
