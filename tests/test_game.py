import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.game import Game, checkout
from app.board import score_at, polar, label
def play(g, s):
    for t in s.split():
        if t == "/": g.next(); continue
        m = {"D":2,"T":3}.get(t[0],1); n = int(t.lstrip("DT")); g.add_dart(n, m if n else 0)
def P(g): return g.state["players"]
g = Game(dict(start=501, legs=2, sets=1, players=["A","B"]))
play(g, "T20 T20 T20 /"); assert P(g)[0]["score"]==321 and g.stats['A']['s180']==1 and g.state["current"]==1
play(g, "20 5 1 / T20 T20 T20 / 0 0 0 / T20 T19 D12"); assert g.state["legwon"] and P(g)[0]["legs"]==1 and P(g)[0]["avg"]==167.0, P(g)[0]
play(g, "/"); assert g.state["current"]==1 and P(g)[0]["score"]==501 and g.state["leg_no"]==2
g.undo(); g.undo(); assert P(g)[0]["score"]==24 and P(g)[0]["legs"]==0
# bust es javitas
g = Game(dict(start=101, legs=1, players=["A","B"]))
play(g, "T20 T20 5"); assert g.state["bust"] and P(g)[0]["score"]==101 and g.state["visit"][2]["ignored"]
g.correct(1, 20, 1); assert not g.state["bust"] and P(g)[0]["score"]==16
play(g, "/ 1 / D8"); assert g.state["winner"]==0 and P(g)[0]["avg"]>0
assert not g.add_dart(20,1)
g = Game(dict(start=101, players=["A"])); play(g,"T20 1 / D20"); assert g.state["winner"] is None and g.state["legwon"]
g = Game(dict(start=101, players=["A"])); play(g,"T20 / 20 20"); assert g.state["bust"]   # maradna 1
g = Game(dict(start=301, inn="double", players=["A"])); play(g,"T20 D20 5"); assert P(g)[0]["score"]==256
g = Game(dict(start=101, sets=2, legs=1, players=["A","B"])); play(g,"T17 D25 / 0 / T17 D25"); assert g.state["winner"]==0
g = Game(dict(mode="cricket", legs=1, players=["A","B"]))
play(g,"T20 T20 T19 /"); assert P(g)[0]["score"]==60 and P(g)[0]["marks"][20]==3
play(g,"T20 20 0 /"); assert P(g)[1]["score"]==0
play(g,"T18 T17 T16 / 0 / T15 D25 25"); assert g.state["winner"]==0
# csapat
g=Game(dict(start=101,legs=1,members=[["A","B"],["C","D"]],players=["X","Y"]))
assert g.state["players"][0]["thrower"]=="A"; play(g,"20 / 1 / 20"); assert g.state["players"][0]["thrower"]=="B" and g.stats["B"]["points"]==20 and g.stats["A"]["points"]==20
play(g,"/ 1"); assert g.state["players"][1]["thrower"]=="D"; assert g.state["players"][0]["name"]=="X"
# bullra dobas, holtverseny
g=Game(dict(start=301,bulloff=True,players=["A","B","C"])); assert g.state["bull"] and not g.next()
g.add_dart(25,1); g.add_dart(25,2); assert not g.state["bull"]["done"]; g.add_dart(25,2); assert g.state["bull"]["done"] and g.state["bull"]["first"] is None and not g.add_dart(1,1)
g.next(); assert g.state["current"]==1; g.add_dart(20,1,0,-30); g.add_dart(20,1,0,-20); assert g.state["bull"]["first"]==2; g.next(); assert g.state["current"]==2 and not g.state["bull"] and P(g)[0]["darts"]==0
play(g,"20 / 1 /"); assert g.state["current"]==1
# korbe
g=Game(dict(mode="clock",legs=1,players=["A"])); play(g," / ".join(f"{i} {i+1} {i+2}" for i in range(1,19,3))+" / 19 5 20 / 25"); assert g.state["winner"]==0,P(g)
g=Game(dict(mode="clock",legs=1,players=["A"])); play(g,"1 1 2"); assert P(g)[0]["show"]=="3"
# shanghai
g=Game(dict(mode="shanghai",legs=1,players=["A","B"])); play(g,"1 D1 T1"); assert g.state["winner"]==0
g=Game(dict(mode="shanghai",rounds=2,legs=1,players=["A","B"])); play(g,"1 0 0 / T1 0 0 / 2 0 0 / 0 0 0"); assert P(g)[0]["score"]==3==P(g)[1]["score"] and g.state["winner"] is None
play(g,"/ 3 0 0 / 0 /"); assert g.state["winner"]==0
# bob27
g=Game(dict(mode="bob27",legs=1,players=["A","B"])); play(g,"D1 D1 0 / 0 0 0"); assert P(g)[0]["score"]==31 and P(g)[1]["score"]==25
for _ in range(4): play(g,"/ 0 0 0 / 0 0 0")
assert g.state["winner"]==0,[(p["score"],p["alive"]) for p in P(g)]
g=Game(dict(mode="bob27",legs=1,players=["A"])); 
for _ in range(9): play(g,"0 0 0 /")
assert g.state["winner"]==0
# highscore
g=Game(dict(mode="highscore",rounds=1,legs=1,players=["A","B"])); play(g,"T20 T20 T20 / 20 /"); assert g.state["winner"]==0
# killer
g=Game(dict(mode="killer",legs=1,lives=2,numbers=[5,9,12],players=["A","B","C"]))
play(g,"D9 D5 D9"); assert P(g)[1]["lives"]==1 and P(g)[0]["killer"]; play(g,"/ 0 / 0 / D9 D12"); assert not P(g)[1]["alive"]
play(g,"/"); assert g.state["current"]==2; play(g,"0 / D12"); assert g.state["winner"]==0
g=Game(dict(mode="killer",legs=1,lives=1,numbers=[5,9],players=["A","B"])); play(g,"D5 D5 D9"); assert g.state["winner"]==1 and len(g.state["visit"])==2
# f9, duplak, bust
g=Game(dict(start=101,legs=1,players=["A"])); play(g,"T20 1 D20"); a=g.stats["A"]; assert a["best_co"]==101 and a["co_hit"]==1 and a["dbl"]=={"D20":[1,1]} and a["best_leg"]==3 and a["f9_points"]==101 and a["won"]==1
g=Game(dict(start=101,legs=1,players=["A"])); play(g,"T20 T20 / 1"); a=g.stats["A"]; assert a["points"]==1==a["f9_points"],a
try: Game(dict(mode="killer",players=["A"])); assert 0
except ValueError: pass
# veletlen jatekok: visszavonas es ujrajatszas kovetkezetes
import random, json; random.seed(1)
for mode in ("x01","cricket","clock","shanghai","bob27","highscore","killer"):
    done=0
    for k in range(40):
        g=Game(dict(mode=mode,start=101,out="single",legs=1+k%2,sets=1+k%3//2,rounds=3,zone="any",bulloff=k%4==0,players=["A","B","C"][:2+k%2]))
        for _ in range(6000):
            if g.state["winner"] is not None: break
            tgt=g.state["goal"]; r=random.random()
            if tgt and r<.6: q=tgt.split()[0]; nn=25 if q=="Bull" else int(q.lstrip("D")); mm=2 if q[0] in "DB" else 1
            else: nn=random.choice(list(range(15,21))+[25]) if mode=="cricket" else random.choice(list(range(21))+[25]); mm=0 if nn==0 else random.choice((1,2)) 
            if not g.add_dart(nn,mm): g.next()
            if random.random()<.02: g.undo()
        done+=g.state["winner"] is not None
        a=json.dumps(g.state,default=str); assert json.dumps(Game(g.config,g.events,g.id).state,default=str)==a
    assert done==40,(mode,done)
# kimaradt nyilak: melle, egy visszavonassal eltunnek
g=Game(dict(start=501,players=["A","B"])); play(g,"T20"); g.next(only_if_darts=True,fill=True); assert g.state["current"]==1 and g.stats["A"]["darts"]==3 and P(g)[0]["score"]==441
g.undo(); assert g.state["current"]==0 and len(g.state["visit"])==1; assert not Game(dict(players=["A","B"])).next(only_if_darts=True,fill=True)
g=Game(dict(start=101,players=["A","B"])); play(g,"T20 T20"); g.next(fill=True); assert g.stats["A"]["darts"]==2 and g.state["current"]==1
g=Game(dict(mode="bob27",legs=1,players=["A","B"])); g.next(fill=True); assert P(g)[0]["score"]==25
g=Game(dict(mode="highscore",rounds=1,legs=1,players=["A","B"])); play(g,"20 / 5"); g.next(fill=True); assert g.state["winner"]==0
g=Game(dict(start=101,legs=2,players=["A","B"])); play(g,"T20 1 D20"); g.correct(2,0,0,fell=True); assert not g.state["legwon"] and g.state["visit"][2]["fell"]
# kiszallok: minden javaslat szabalyos
def val(s): return 50 if s=="BULL" else 25 if s=="25" else int(s.lstrip("DT"))*{"D":2,"T":3}.get(s[0],1)
for out in ("single","double","master"):
    for s in range(1,181):
        for d in (1,2,3):
            c = checkout(s,d,out)
            if c: assert sum(map(val,c))==s and len(c)<=d; assert out!="double" or c[-1][0] in "DB"
no = [s for s in range(2,171) if not checkout(s,3,"double")]
assert no==[159,162,163,165,166,168,169], no
assert checkout(170,3,"double")==["T20","T20","BULL"]; print({s:checkout(s,3,"double") for s in (170,121,100,81,40,41,32)})
for a,r,e in [(0,103,"T20"),(18,166,"D1"),(180,50,"3"),(90,130,"6"),(270,100,"T11"),(8.9,166,"D20"),(9.1,166,"D1"),(0,171,"0"),(0,3,"BULL"),(0,10,"25")]:
    x,y=polar(r,a); assert label(*score_at(x,y))==e,(a,r,e)
print("jatek OK")
