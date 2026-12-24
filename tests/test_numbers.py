"""A szamozas egyeztetese a kamerak kozott, mas betutipussal es gyengebb keppel is."""
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, cv2
from app import simulator as S, calibration as C, detector as D, board as B
import types
np.random.seed(2); bad=0
for name,font,thick in (("eredeti",cv2.FONT_HERSHEY_DUPLEX,6),("talpas",cv2.FONT_HERSHEY_TRIPLEX,4),("vekony",cv2.FONT_HERSHEY_PLAIN,3)):
    o=cv2.putText; g=cv2.getTextSize
    S.cv2=types.SimpleNamespace(**{k:getattr(cv2,k) for k in dir(cv2)}); k=2 if font==cv2.FONT_HERSHEY_PLAIN else 1
    S.cv2.putText=lambda im,t,p,f,s,c,th,l:o(im,t,p,font,s*k,c,thick,l); S.cv2.getTextSize=lambda t,f,s,th:g(t,font,s*k,thick)
    w=S.SimWorld(); S.cv2=cv2
    for v in range(4):
        sh={}; true={}
        for i,a in enumerate(np.array((0,120,240))+np.random.uniform(-30,30)):
            c=S.SimCamera(w,a,noise=5); f=c.read()[1]; f=np.clip(f*np.random.uniform(.5,1.1),0,255).astype(np.uint8); cal=C.auto_calibrate(f)[0]; t=c.proj(np.c_[B.CAL_POINTS,np.zeros(4)])
            sh[i]=(f,cal.rotated(2*np.random.randint(10))); true[i]=t
        out,sure=C.align_numbers(sh); off=[min(range(20),key=lambda q:np.linalg.norm(out[i].rotated(q).cal_points()-true[i])) for i in sh]
        fx=dict(sh); good=min(range(20),key=lambda q:np.linalg.norm(sh[1][1].rotated(q).cal_points()-true[1])); fx[1]=(sh[1][0],sh[1][1].rotated(good)); o2,_=C.align_numbers(fx,1); off2=[min(range(20),key=lambda q:np.linalg.norm(o2[i].rotated(q).cal_points()-true[i])) for i in sh]
        same=len(set(off))==1; bad+=not same or any(off2) or (sure and any(off)); print(name,"eltolas",off,"biztos" if sure else "kerdez","| 20-as megadva:",off2)
print("hibas:",bad)
