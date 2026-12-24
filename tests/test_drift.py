import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import simulator as S, calibration as C
import numpy as np
np.random.seed(2); w=S.SimWorld()
for deg,h in ((0,0),(.3,0),(1,3),(3,5),(10,20)):
    c=S.SimCamera(w,120); i=c.read()[1]; k=C.auto_calibrate(i)[0]; k.base=C.fit(i,k); c.bump(deg,h); a=C.drift(c.read()[1],k)
    w.throw(20,-60); w.throw(-40,30); w.throw(10,90); b=C.drift(c.read()[1],k); w.darts=[]
    print(f"lokes {deg} fok: ures tabla {a:.1f} mm, nyilakkal {b:.1f} mm"); assert (a>2)==(b>2)==(deg>=1)
