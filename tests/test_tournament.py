import sys, os, random; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import tournament as T
random.seed(3)
for kind,groups in (("ko",0),("group",1),("both",1),("both",2),("both",4),("both",8)):
    for n in range(2,33):
        ent=[[f"P{i}"] for i in range(n)]
        if kind=="both" and n<3*groups:
            try: T.create("x",ent,kind,groups,{}); assert 0
            except ValueError: continue
        t=T.create("x",ent,kind,groups,{}); played=0
        if kind=="group": assert len(t["matches"])==n*(n-1)//2
        for g,grp in enumerate(t["groups"]):
            prs=[frozenset((m["a"],m["b"])) for m in t["matches"].values() if m["stage"]=="group" and m["group"]==g]
            assert len(set(prs))==len(prs)==len(grp)*(len(grp)-1)//2
        while True:
            r=T.view(t)["ready"]
            if not r: break
            w=random.choice("ab"); T.result(t,r[0],w,[2,1] if w=="a" else [1,2]); played+=1
        assert t["champion"] is not None,(kind,n)
        if kind=="ko": assert played==n-1
        if kind=="both" and groups>1:
            for m in (t["matches"][i] for i in t["ko"][0]): assert not any(m["a"] in g and m["b"] in g for g in t["groups"])
        if t["ko"] and len(t["ko"])>1:      # elozo eredmeny modositasa torli a kesobbit
            m=next((t["matches"][i] for i in t["ko"][-2] if not t["matches"][i].get("bye")),None)
            if m: T.result(t,m["id"],"a" if m["w"]==m["b"] else "b",[2,0]); assert t["champion"] is None
print("bajnoksag OK")
