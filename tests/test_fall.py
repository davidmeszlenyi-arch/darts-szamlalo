"""Kieso nyilak: eszreveszi-e, es kozben semmit nem ront-e el?"""
import sys, os, time; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from app import simulator as S, calibration as C, board as B
from app.cameras import Camera
from app.detector import Detector
import app.main as M
np.random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1); w=S.SimWorld(); cams=[]
for i,a in enumerate((0,120,240)):
    s=S.SimCamera(w,a); c=Camera(i,{},s); f=s.read()[1]; c.calib=C.auto_calibrate(f)[0]; c.calib.base=C.fit(f,c.calib); c.start(); cams.append(c)
ev=[]; d=Detector(lambda:cams,dict(M.SETTINGS),lambda k,v:ev.append((k,v))); d.start(); time.sleep(2.5); ok=0; N=0
def P(): return np.random.uniform(-110,110,2)
def L(p): return B.label(*B.score_at(*p))
def show(): return [k if k=="cleared" else ("-" if k=="fell" else "")+B.label(*B.score_at(v["x"],v["y"])) for k,v in ev if k in("dart","fell","cleared")]
def check(name,want):
    global ok,N; N+=1; g=show(); good=g==want; ok+=good; print("OK  " if good else "ROSSZ",name,g,"" if good else f"vart: {want} allapot {d.state} {d.count}"); w.darts=[]; d.reset(); time.sleep(1.2); ev.clear()
for r in range(3):
    a,b,c=P(),P(),P()
    w.throw(*a); time.sleep(1); w.throw(*b); time.sleep(1); w.fall(0); time.sleep(3.2); w.throw(*c); time.sleep(1); w.takeout(); time.sleep(2.6); check("elso kiesik, aztan harmadik",[L(a),L(b),"-"+L(a),L(c),"cleared"])
    w.throw(*a); time.sleep(1); w.fall(0); time.sleep(3.2); w.throw(*b); time.sleep(1); w.throw(*c); time.sleep(1); w.takeout(); time.sleep(2.6); check("az egyetlen kiesik",[L(a),"-"+L(a),L(b),L(c),"cleared"])
    w.throw(*a); time.sleep(1); w.fall(0); w.throw(*b); time.sleep(3.6); w.takeout(); time.sleep(2.6); check("az uj kilokte a regit",[L(a),"-"+L(a),L(b),"cleared"])
    w.throw(*a); time.sleep(1); w.throw(*b); time.sleep(1); w.throw(*c); time.sleep(1); w.takeout(); time.sleep(2.6); check("rendes kor",[L(a),L(b),L(c),"cleared"])
print(f"{ok}/{N}")
