"""Ures tablahoz mert kep: hany nyil talalhato meg egyszerre?"""
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from app import simulator as S, calibration as C, detector as D, board as B
np.random.seed(4); w=S.SimWorld(); cams=[S.SimCamera(w,a) for a in (0,120,240)]
im=[c.read()[1] for c in cams]; cals=[C.auto_calibrate(i)[0] for i in im]
for n in (1,2,3):
    good=miss=extra=0
    for v in range(40):
        w.darts=[]; P=[np.random.uniform(-110,110,2) for _ in range(n)]
        for p in P: w.throw(*p)
        cur=[c.read()[1] for c in cams]
        f=D.assign([D.all_axes(D.diff_mask(D.prep(a),D.prep(b),20),k,4) for a,b,k in zip(im,cur,cals)],3); f=[q for q in f if q[3]>=2]
        for p in P:
            k=next((i for i,q in enumerate(f) if np.hypot(q[0]-p[0],q[1]-p[1])<6),None)
            if k is None: miss+=1
            else: f.pop(k); good+=1
        extra+=len(f)
    print(f"{n} nyil: jo {good}/{40*n}, hianyzik {miss}, teves {extra}")
