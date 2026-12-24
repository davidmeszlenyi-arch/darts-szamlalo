"""Szoros csoportok: masodik/harmadik nyil nehany mm-re az elozotol."""
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, cv2
from app import simulator as S, calibration as C, detector as D, board as B
np.random.seed(5); w=S.SimWorld(); cams=[S.SimCamera(w,a) for a in (0,120,240)]
cals=[C.auto_calibrate(c.read()[1])[0] for c in cams]
half=lambda f:D.prep(cv2.resize(f,None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA))
for sp in (2,5,8,12):
    none=bad=few=0; ch=[]; unf=0
    for v in range(30):
        w.darts=[]; c=np.random.normal(0,60,2); ref=[q.read()[1] for q in cams]
        for k in range(3):
            a=np.random.uniform(0,6.28); x,y=c+(np.array([np.cos(a),np.sin(a)])*sp if k else 0)
            w.throw(x,y); cur=[q.read()[1] for q in cams]
            reg=np.pi*170**2
            ch.append(np.median([cv2.countNonZero(D.diff_mask(half(a),half(b),28))/60000 for a,b in zip(ref,cur)]))
            obs=[o for o in (D.find_axis(D.diff_mask(D.prep(a),D.prep(b),28),cal) for a,b,cal in zip(ref,cur,cals)) if o]
            ref=cur
            if not obs: none+=1; continue
            few+=len(obs)<3; X,Y,l=D.fuse(obs); b=B.score_at(X,Y)!=B.score_at(x,y); bad+=b; unf+=b and not l and len(obs)>1 and B.wire_distance(X,Y)>.7
    print(f"{sp} mm: 90 dobas, nincs {none}, rossz {bad} (jelzes nelkul {unf}), <3 kamera {few}, min valtozas {min(ch):.4f}")
