import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, sys, time
from app import simulator as S, calibration as C, detector as D, board as B
np.random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 1)
w = S.SimWorld(); cams=[S.SimCamera(w,a) for a in (0,120,240)]
cals=[C.auto_calibrate(c.read()[1])[0] for c in cams]
err=[]; wrong=0; low=0; conf=0; N=80
for v in range(N):
    w.darts=[]; ref=[c.read()[1] for c in cams]
    c0=np.random.normal(0,60,2)
    for k in range(3):
        x,y = c0+np.random.normal(0,14,2) if v%2 else np.random.uniform(-125,125,2)
        w.throw(x,y); cur=[c.read()[1] for c in cams]
        obs=[o for o in (D.find_axis(D.diff_mask(D.prep(a),D.prep(b),28),cal) for a,b,cal in zip(ref,cur,cals)) if o]
        ref=cur
        if not obs: wrong+=1; print("nincs"); continue
        X,Y,l=D.fuse(obs); e=np.hypot(X-x,Y-y); err.append(e); low+=l
        if B.score_at(X,Y)!=B.score_at(x,y):
            wrong+=1; near=B.wire_distance(x,y)
            conf += not (l or B.wire_distance(X,Y)<.7)
            if e>2: print(f"hiba {e:.1f}mm drot {near:.1f} low={l} kamera={len(obs)}")
err=np.array(err); print(f"{len(err)} dobas, median {np.median(err):.2f} 95% {np.percentile(err,95):.2f} max {err.max():.1f} mm; rossz mezo {wrong}, ebbol jelzes nelkul {conf}; bizonytalan {low}")
# sotet nyilak a fekete mezokon (20, 18, 13 ...): regi (28) es uj (20) kuszobbel
for thr in (28,20):
    np.random.seed(3); none=bad=0; w.dark=True
    for v in range(40):
        w.darts=[]; ref=[c.read()[1] for c in cams]; x,y=B.polar(float(np.random.uniform(35,155)),float(np.random.randint(10)*36+np.random.uniform(-6,6)))
        w.throw(x,y); cur=[c.read()[1] for c in cams]
        r=D.assign([D.find_axes(D.diff_mask(D.prep(a),D.prep(b),thr),k) for a,b,k in zip(ref,cur,cals)],3)
        if not r: none+=1
        elif B.score_at(*r[0][:2])!=B.score_at(x,y): bad+=1
    print(f"sotet nyil, fekete mezo, kuszob {thr}: 40 dobas, nincs {none}, rossz {bad}")
