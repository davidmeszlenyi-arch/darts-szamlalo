"""Zajos, villodzo kameraval, gyors dobasokkal, lassu kepfrissitessel."""
import sys, os, time; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from app import simulator as S, calibration as C, board as B
from app.cameras import Camera
from app.detector import Detector
import app.main as M
np.random.seed(int(sys.argv[2]) if len(sys.argv)>2 else 1)
class Noisy:
    def __init__(s,c,flick,sig): s.c,s.f,s.g,s.t=c,flick,sig,np.random.randint(100); s.y=np.arange(720)
    def read(s):
        ok,f=s.c.read(); s.t+=1
        if s.f: f=np.clip(f*(1+s.f*np.sin(s.y/110+s.t*1.7))[:,None,None]+np.random.normal(0,s.g,(180,320)).repeat(4,0).repeat(4,1)[:,:,None],0,255).astype(np.uint8)
        return ok,f
def run(name,flick,sig,gap,visits=5):
    w=S.SimWorld(); cams=[]
    for i,a in enumerate((0,120,240)):
        s=S.SimCamera(w,a,noise=0 if flick else 2); c=Camera(i,{},Noisy(s,flick,sig)); c.calib=C.auto_calibrate(s.read()[1])[0]; c.start(); cams.append(c)
    ev=[]; st=dict(M.SETTINGS); d=Detector(lambda:cams,st,lambda k,v:ev.append((k,v))); d.start(); time.sleep(3)
    n=ok=0; got=0
    for v in range(visits):
        ev.clear(); want=[]
        for k in range(3):
            r,a=np.random.uniform(20,160),np.random.uniform(0,360); x,y=B.polar(r,a); w.throw(x,y); want.append(B.score_at(x,y)); time.sleep(gap)
        time.sleep(1.2); h=[(e[1]["n"],e[1]["m"]) for e in ev if e[0]=="dart"]; got+=len(h); n+=3
        for q in want:
            if q in h: h.remove(q); ok+=1
        w.takeout(); time.sleep(2.6)
        if not any(e[0]=="cleared" for e in ev): print("  nincs kiszedes",d.debug,d.state)
    print(f"{name}: {n} dobas, eszlelt {got}, jo mezo {ok}; fps {cams[0].fps:.0f}, {d.debug}",flush=True)
    for c in cams: c.stop()
    d.enabled=False
which=sys.argv[1] if len(sys.argv)>1 else "abc"
if "a" in which: run("tiszta, 1,2 mp",0,0,1.2)
if "b" in which: run("zajos+villodzo, 1,2 mp",.06,5,1.2)
if "c" in which: run("nagyon gyors, 0,25 mp",0,0,.25)
