import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import cv2, numpy as np, time
from app import simulator as S, calibration as C, board as B
w = S.SimWorld()
g = B.polar(np.repeat([50., 103, 166], 12), np.tile(np.arange(12) * 30., 3))
bad = 0
for ang, h, k, fov in [(0,300,-.05,82),(120,300,-.05,82),(240,300,-.05,82),(60,200,-.12,90),(180,450,0,75),(300,250,.03,85),(200,600,-.1,70),(37,220,-.15,90)]:
    cam = S.SimCamera(w, ang, k=k, height=h, fov=fov)
    img = cam.read()[1]
    t = time.time()
    try:
        cal, rms, sure = C.auto_calibrate(img)
        e = np.linalg.norm(cal.unproject(cam.proj(np.c_[g, np.zeros(len(g))])) - g, axis=1)
        ok = e.max() < 1.5 and sure
        print(ang, h, f"rms {rms:.2f} hiba atl {e.mean():.2f} max {e.max():.2f} mm biztos={sure} {time.time()-t:.1f}s", "OK" if ok else "ROSSZ")
        pts = cam.proj(np.c_[B.CAL_POINTS, np.zeros(4)]) + np.random.normal(0, 5, (4, 2))
        mc, ref = C.from_points(pts, cam.size, img)
        e2 = np.linalg.norm(mc.unproject(cam.proj(np.c_[g, np.zeros(len(g))])) - g, axis=1)
        print("   kezi 5px hibaval:", ref, f"max {e2.max():.2f} mm")
        cv2.imwrite(f"/tmp/cal{ang}.jpg", C.overlay(img, cal))
        bad += not ok or e2.max() > 1.5
    except C.CalibrationError as x:
        print(ang, h, "HIBA", x); bad += 1; cv2.imwrite(f"/tmp/cal{ang}.jpg", img)
print("hibas:", bad); sys.exit(bad)
