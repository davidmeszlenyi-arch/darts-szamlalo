"""Kameraszálak. Windowson DirectShow, hogy a fókusz és az expozíció állítható legyen."""
import queue
import sys
import threading
import time
import cv2

BACKEND = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
CAM_DEFAULT = dict(index=None, width=1280, height=720, fps=30, autofocus=True, focus=0, auto_exposure=True, exposure=-6, calib=None, ok20=False)
_open_lock = threading.Lock()


class Camera(threading.Thread):
    def __init__(self, slot, cfg, source=None):
        super().__init__(daemon=True)
        self.slot, self.cfg, self.source = slot, cfg, source
        self.last = time.time()                 # az utolsó képkocka ideje
        self.info, self.drops = {}, []          # drops: a kiesések időpontjai
        self.frame, self.fid, self.error, self.fps = None, 0, "Indul…", 0.0
        self.cmds, self.running = queue.Queue(), True

    def _apply(self, cap, key=None):
        c = self.cfg
        if key in (None, "autofocus", "focus"):
            cap.set(cv2.CAP_PROP_AUTOFOCUS, 1 if c["autofocus"] else 0)
            if not c["autofocus"]:
                cap.set(cv2.CAP_PROP_FOCUS, float(c["focus"]))
        if key in (None, "auto_exposure", "exposure"):
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.75 if c["auto_exposure"] else 0.25)
            if not c["auto_exposure"]:
                cap.set(cv2.CAP_PROP_EXPOSURE, float(c["exposure"]))

    def _open(self):
        if self.source is not None:
            return self.source
        with _open_lock:
            cap = cv2.VideoCapture(int(self.cfg["index"]), BACKEND)
            if not cap.isOpened():
                cap.release()
                return None
            # MJPG nélkül három USB-kamera nem fér el a sávszélességben
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg["width"])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg["height"])
            cap.set(cv2.CAP_PROP_FPS, self.cfg["fps"])
            # a felbontás beállítása sok kameránál visszavált a lassú, tömörítetlen módra: újra kérjük az MJPG-t
            if int(cap.get(cv2.CAP_PROP_FOURCC)) != cv2.VideoWriter_fourcc(*"MJPG"):
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self._apply(cap)
            c = int(cap.get(cv2.CAP_PROP_FOURCC))
            self.info = dict(codec="".join(chr(c >> 8 * i & 255) for i in range(4)) if c > 0 else str(c), w=cap.get(3), h=cap.get(4), fps=cap.get(5), exposure=cap.get(cv2.CAP_PROP_EXPOSURE), focus=cap.get(cv2.CAP_PROP_FOCUS))
            return cap

    def run(self):
        while self.running:
            cap = self._open()
            if cap is None:
                self.error = "Nem nyitható meg. Lehet, hogy másik program használja."
                time.sleep(2)
                continue
            fails, last = 0, time.time()
            while self.running and fails < 30:
                while not self.cmds.empty():
                    k = self.cmds.get()
                    if self.source is None:
                        if k == "dialog":
                            cap.set(cv2.CAP_PROP_SETTINGS, 1)
                        else:
                            self._apply(cap, k)
                ok, f = cap.read()
                if not ok or f is None:
                    fails += 1
                    time.sleep(0.05)
                    continue
                now = time.time()
                self.fps = 0.9 * self.fps + 0.1 / max(1e-3, now - last)
                last, fails = now, 0
                self.frame, self.error, self.last = f, None, now
                self.fid += 1
                if self.source is not None:
                    time.sleep(0.06)
            if self.source is None:
                cap.release()
            if self.running:
                self.drops.append(time.time())
                if self.source is None and len(self.drops) >= 2 and self.cfg["fps"] > 15:
                    self.cfg["fps"] = 15                 # kevesebb USB-forgalom: stabilabb kapcsolat
                self.frame, self.error = None, "Megszakadt a kép, újracsatlakozás…"
                time.sleep(1)

    def stop(self):
        self.running = False


def scan(skip=(), limit=10):
    """Csatlakoztatott kamerák keresése. -> [(index, kép)]"""
    out, miss = [], 0
    for i in range(limit):
        if i in skip:
            miss = 0
            continue
        with _open_lock:
            cap = cv2.VideoCapture(i, BACKEND)
            frame = None
            if cap.isOpened():
                for _ in range(8):
                    ok, f = cap.read()
                    frame = f if ok else frame
            cap.release()
        if frame is None:
            miss += 1
            if miss >= 4:
                break
        else:
            miss = 0
            out.append((i, frame))
    return out
