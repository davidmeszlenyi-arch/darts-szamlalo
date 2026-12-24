"""Valosaghu korulmenyek: kiszedes utan picit mas helyzetu tabla es feny, egy allandoan zajos kamera, sotet nyilak, gyors kiszedes."""
import sys, os, time; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, cv2
from app import simulator as S, calibration as C, board as B
from app.cameras import Camera
from app.detector import Detector
import app.main as M
seed=int(sys.argv[1]) if len(sys.argv)>1 else 1; quick=len(sys.argv)>2
np.random.seed(seed); w=S.SimWorld(); w.dark=seed%2==0; cams=[]
class Src:
    def __init__(s,c,i): s.c,s.i=c,i; s.new(); s.on=False
    def new(s): s.M=np.float32([[1,0,np.random.uniform(-1.5,1.5)],[0,1,np.random.uniform(-1.5,1.5)]]); s.g=np.random.uniform(.95,1.05); s.l=(1+np.random.uniform(-.05,.05)*np.linspace(-1,1,1280))[None,:,None].astype(np.float32)
    def read(s):
        ok,f=s.c.read()
        if s.on: f=cv2.warpAffine(f,s.M,(1280,720),borderMode=cv2.BORDER_REPLICATE); f=np.clip(f*(s.g*s.l),0,255).astype(np.uint8)
        if s.i==1 and s.on:          # nyugtalan kamera: villogas es zajfoltok
            y=np.random.randint(0,560); f[y:y+150]=np.clip(f[y:y+150]*np.random.uniform(.75,1.3),0,255).astype(np.uint8)
        return ok,f
for i,a in enumerate((0,120,240)):
    s=S.SimCamera(w,a); c=Camera(i,{},Src(s,i)); f=s.read()[1]; c.calib=C.auto_calibrate(f)[0]; c.calib.base=C.fit(f,c.calib); c.start(); cams.append(c)
ev=[]; d=Detector(lambda:cams,dict(M.SETTINGS),lambda k,v:ev.append((k,v,time.time()))); d.start(); time.sleep(2)
for c in cams: c.source.on=True
time.sleep(7); n=got=ok=adv=ghost=near=0; lat=[]; N=6
for v in range(N):
    ev.clear(); want=[]
    for k in range(3):
        x,y=np.random.uniform(-115,115,2); t=time.time(); w.throw(x,y); want.append((B.score_at(x,y),B.wire_distance(x,y))); time.sleep(.15 if quick and k==2 else 1.9)
        e=[q for q in ev if q[0]=="dart" and q[2]>t]; lat+= [e[0][2]-t] if e else []
    w.takeout(); time.sleep(1.1); [c.source.new() for c in cams]; time.sleep(2.4)
    h=[(q[1]["n"],q[1]["m"]) for q in ev if q[0]=="dart"]; got+=len(h); n+=3; cl=[i for i,q in enumerate(ev) if q[0]=="cleared"]; fell=sum(q[0]=="fell" for q in ev); fells=globals().get("fells",0)+fell; adv+=len(cl)==1
    ghost+=any(q[0]=="dart" for q in ev[cl[0]:]) if cl else 0
    for q,wd in want:
        if q in h: h.remove(q); ok+=1
        else: near+=wd<2
    if len(cl)!=1: print("  kor",v,"kiszedes esemeny:",len(cl),d.state,d.count,d.debug)
print([ (x[1],x[2].get("cam"),x[2].get("mm")) for x in d.log if x[1]=="utánaigazítva"][:6]); print(f"{'sotet' if w.dark else 'szines'} nyil: {n} dobas, eszlelt {got}, jo mezo {ok} (a tobbibol dronal {near}); tovabblepes {adv}/{N}, kiszedes utani teves dobas {ghost}, teves kieses {fells}; valaszido {np.mean(lat):.2f} mp, max {max(lat):.2f}")
