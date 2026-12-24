"""Egy kamera dobas kozben kiesik es visszajon: a tobbi szamol tovabb, a nyilak nem vesznek el."""
import sys, os, time; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from app import simulator as S, calibration as C, board as B
from app.cameras import Camera
from app.detector import Detector
import app.main as M
np.random.seed(1); w=S.SimWorld(); cams=[]; off=set(); hang=[]
class Src:
    def __init__(s,c,i): s.c,s.i=c,i
    def read(s):
        while hang: time.sleep(.02)
        return (False,None) if s.i in off else s.c.read()
for i,a in enumerate((0,120,240)):
    s=S.SimCamera(w,a); c=Camera(i,{"fps":30},Src(s,i)); c.calib=C.auto_calibrate(s.read()[1])[0]; c.start(); cams.append(c)
ev=[]; d=Detector(lambda:cams,dict(M.SETTINGS),lambda k,v:ev.append((k,v))); d.start(); time.sleep(3)
def throw(l):
    r,a={"T20":(103,0),"5":(130,-18),"D19":(166,198),"25":(11,40),"20":(60,0),"1":(130,18)}[l]; x,y=B.polar(float(r),float(a)); w.throw(x,y); time.sleep(1.3)
throw("20"); off.add(1); throw("D19"); time.sleep(2); throw("25"); off.clear(); time.sleep(3)
got=[B.label(e[1]["n"],e[1]["m"]) for e in ev if e[0]=="dart"]; print("kieses kozben:",got,"kiesesek",[len(c.drops) for c in cams]); assert got==["20","D19","25"]
w.takeout(); time.sleep(3); assert any(e[0]=="cleared" for e in ev); ev.clear()
throw("T20"); throw("1"); got=[B.label(e[1]["n"],e[1]["m"]) for e in ev if e[0]=="dart"]; print("utana:",got); assert got==["T20","1"]; w.takeout(); time.sleep(3); ev.clear()
for l in ("20","D19","25"):          # 1,2 mp-re minden kep megakad, kozben jon a nyil
    hang.append(1); time.sleep(.3); r,a={"D19":(166,198),"25":(11,40),"20":(60,0)}[l]; x,y=B.polar(float(r),float(a)); w.throw(x,y); time.sleep(1.2); hang.clear(); time.sleep(1.2)
got=[B.label(e[1]["n"],e[1]["m"]) for e in ev if e[0]=="dart"]; print("akadozaskor:",got); assert got==["20","D19","25"]
w.takeout(); time.sleep(3); assert any(e[0]=="cleared" for e in ev); print("kieses OK")
