"""Darts számláló – webszerver és indítás."""
import argparse
import asyncio
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import zipfile
from pathlib import Path
from urllib.parse import urlparse
import cv2
import numpy as np
from aiohttp import web, WSMsgType
from .corrections import Corrections
from . import board as B
from . import tournament as T
from .calibration import Calib, CalibrationError, align_numbers, auto_calibrate, fit, from_points, overlay, upright
from .cameras import CAM_DEFAULT, Camera, scan
from .detector import Detector
from .game import MODES, Game, clean_config
from .store import COLORS, PATTERNS, Store

VERSION = "14"      # a VERZIO fájllal együtt kell léptetni
VERSION_URL = "https://raw.githubusercontent.com/davidmeszlenyi-arch/darts-szamlalo/main/VERZIO"
IDLE = 30 * 60      # ennyi idő után vált készenlétre, ha egyetlen képernyő sincs nyitva (mp)
FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
WEB = (Path(sys._MEIPASS) if FROZEN else ROOT) / "web"
SETTINGS = dict(threshold=20, settle=0.5, hand=0.18, min_change=0.0022)
OLD_SETTINGS = dict(threshold=(28,), settle=(0.28, 0.15), min_change=(0.0025,), hand=(0.22, 0.13))      # a régi változatok alapértékei
LIMITS = dict(threshold=(10, 80), settle=(0.1, 1.5), hand=(0.05, 0.6), min_change=(0.0005, 0.02))


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


def read_json(path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def host_url(port):
    """A gép neve a helyi hálózaton: akkor is jó, ha az IP-cím megváltozik."""
    name = socket.gethostname().split(".")[0]
    return f"http://{name}.local:{port}" if name.isascii() else None


def latest():
    """A letölthető legfrissebb változat száma, vagy None."""
    try:
        with urllib.request.urlopen(f"{VERSION_URL}?{int(time.time())}", timeout=8) as r:
            v = r.read(20).decode().strip()
            return int(v) if v.isdigit() else None
    except (OSError, ValueError):
        return None


class App:
    def __init__(self, demo, data, port, active=True):
        self.demo, self.port, self.active, self.seen = demo, port, active, time.time()
        data.mkdir(parents=True, exist_ok=True)
        self.cfg_path = data / ("beallitasok-demo.json" if demo else "beallitasok.json")
        self.game_path = data / "aktualis-jatek.json"
        self.store = Store(data / ("darts-demo.db" if demo else "darts.db"))
        self.reopened, self.ask20 = {}, False
        self.fixes, self.undone = Corrections(data / ("javitasok-demo" if demo else "javitasok")), None
        self.moved, self.saved, self.stopped, self.ack = {}, False, False, None
        cfg = read_json(self.cfg_path, {})
        self.settings = {**SETTINGS, **{k: v for k, v in cfg.get("settings", {}).items()
                                         if k in SETTINGS and not (cfg.get("v", 0) < 13 and v in OLD_SETTINGS.get(k, ()))}}
        self.camcfg = [{**CAM_DEFAULT, **c} for c in (cfg.get("cameras") or [{}, {}, {}])[:3]]
        self.auto_state = {"on": True, **cfg.get("frissites", {})}
        self.checked, self.touched_at = 0.0, time.time()
        g = read_json(self.game_path, {})
        try:
            self.game = Game(g.get("config"), g.get("events"), g.get("id"))
            self.stopped = bool(g.get("stopped"))
            self.saved = self.game.state["winner"] is not None
        except Exception:
            self.game = Game()
        self.world = None
        if demo:
            from .simulator import SimCamera, SimWorld
            self.world = SimWorld()
            self.sims = [SimCamera(self.world, a) for a in (0, 120, 240)]
            for i, c in enumerate(self.camcfg):
                c["index"] = i
        self.cams = [None, None, None]
        if active:
            for i in range(3):
                self.open_cam(i)
        self.clients, self.loop, self.auto = {}, None, True
        self.detector = Detector(lambda: [c for c in self.cams if c], self.settings, self.from_detector)
        self.found, self.busy = None, None

    # ---- frissítés ----
    def install(self, new):
        """A frissítő elindítása; az leállítja, kicseréli és újraindítja a programot."""
        self.auto_state["tried"], self.auto_state["at"] = new, time.time()
        self.save_cfg()
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "frissites.ps1"), "-Csendes"]
                         + ([] if self.active else ["-Hatter"]),
                         cwd=ROOT, creationflags=0x08000000 | 0x00000200, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def idle(self):
        """Nincs futó meccs, vagy már 20 perce nem történt semmi."""
        s = self.game.state
        return not self.active or self.stopped or s["winner"] is not None or not self.game.events or time.time() - self.touched_at > 1200

    async def auto_update(self):
        while True:
            await asyncio.sleep(60)
            if not self.auto_state["on"] or not self.idle() or self.busy or sys.platform != "win32" or FROZEN or self.demo:
                continue
            if time.time() - self.checked < 600:
                continue
            self.checked = time.time()
            new = await asyncio.to_thread(latest)
            # ha egy változat telepítése nem sikerült, csak 6 óra múlva próbálja újra
            if new and new > int(VERSION) and not (self.auto_state.get("tried") == new and time.time() - self.auto_state.get("at", 0) < 21600) and self.idle():
                print(f"Automatikus frissítés: {VERSION} -> {new}")
                self.push(dict(type="note", text=f"Frissítés a {new}. változatra. Kb. fél perc, az oldal magától visszajön.", error=False))
                self.install(new)

    # ---- készenlét ----
    async def set_active(self, on):
        """Készenlétben a kamerák ki vannak kapcsolva, de az iPad eléri a programot és elindíthatja."""
        if on == self.active:
            return
        self.active, self.seen = on, time.time()
        self.moved.clear()
        if on:
            for i in range(3):
                await asyncio.to_thread(self.open_cam, i)
        else:
            old, self.cams = self.cams, [None, None, None]
            for c in old:
                if c:
                    c.stop()
            for c in old:
                if c:
                    await asyncio.to_thread(c.join, 3)
        keep_awake(on)
        self.push()

    async def quit(self):
        await self.set_active(False)
        asyncio.get_running_loop().call_later(0.4, os._exit, 0)

    # ---- kamerák ----
    def open_cam(self, i):
        if self.cams[i]:
            self.cams[i].stop()
            self.cams[i].join(3)
            self.cams[i] = None
        c = self.camcfg[i]
        if c["index"] is None:
            return
        cam = Camera(i, c, self.sims[i] if self.demo else None)
        cam.calib = Calib.from_json(c["calib"])
        cam.start()
        self.cams[i] = cam

    def save_cfg(self):
        write_json(self.cfg_path, dict(v=13, frissites=self.auto_state, settings=self.settings, cameras=self.camcfg))

    def set_calib(self, i, cal):
        self.moved.pop(i, None)
        self.camcfg[i]["calib"] = cal.to_json()
        self.cams[i].calib = cal
        self.save_cfg()

    def average(self, cam, n=8):
        """Több képkocka átlaga: kisebb zaj a kalibráláshoz."""
        fs, last, t = [], -1, time.time()
        while len(fs) < n and time.time() - t < 3:
            if cam.fid != last and cam.frame is not None:
                last = cam.fid
                fs.append(cam.frame.astype(np.float32))
            time.sleep(0.01)
        if not fs:
            raise CalibrationError("Ettől a kamerától nem jön kép.")
        return (sum(fs) / len(fs)).astype(np.uint8)

    @staticmethod
    def baseline(img, cal):
        try:
            return fit(img, cal)
        except (CalibrationError, np.linalg.LinAlgError):
            return None

    # ---- események ----
    def from_detector(self, kind, data):
        if self.loop:
            self.loop.call_soon_threadsafe(self.handle, kind, data)

    def handle(self, kind, data):
        if kind == "dart" and self.auto and not self.stopped:
            if self.game.add_dart(data["n"], data["m"], data["x"], data["y"], data["low"], True) is not False:
                self.fixes.dart()
            self.undone = None
            if data.get("unknown") and self.game.events and self.game.events[-1]["t"] == "dart":
                self.game.events[-1]["unknown"] = True
                self.game.replay()
                self.push(dict(type="note", text="Egy nyilat nem tudtam megmérni. Koppints a kérdőjelre, és írd be az értékét.", error=False))
        elif kind == "cleared" and self.auto and not self.stopped and not self.game.state["legwon"]:     # kiszállás után a felugró ablakból megy tovább
            self.game.next(only_if_darts=not (data or {}).get("force"), fill=True)
        elif kind == "fell" and self.auto and not self.stopped:
            near = [(abs(d["x"] - data["x"]) + abs(d["y"] - data["y"]), d) for d in self.game.state["visit"] if d.get("x") is not None]
            if near and min(near, key=lambda q: q[0])[0] < 6:
                d = min(near, key=lambda q: q[0])[1]
                self.game.correct(d["i"], 0, 0, fell=True)
                self.changed()
                self.push(dict(type="note", text=f"Kiesett egy nyíl: {d['label']} helyett 0. Ha mégis bent van, koppints rá.", error=False))
                return
        if kind == "turned":                            # a dobások elárulták, hogy egy kamera számozása el van forgatva
            cam = self.cams[data["cam"]]
            if cam and cam.calib:
                new = cam.calib.rotated(data["by"])
                new.base = cam.calib.base
                self.set_calib(data["cam"], new)
                self.push()
                self.push(dict(type="note", text=f"A(z) {data['cam'] + 1}. kamera számozása el volt fordulva, kijavítottam. Szedd ki a nyilakat, és ha hibás dobás maradt bent, javítsd.", error=False))
            return
        if kind == "refit":
            cam = self.cams[data["cam"]]
            if cam and cam.calib:
                self.moved.pop(data["cam"], None)
                self.camcfg[data["cam"]]["calib"] = cam.calib.to_json()
                self.save_cfg()
            return
        if kind == "moved":
            if data["mm"] is None:
                self.moved.pop(data["cam"], None)
            else:
                self.moved[data["cam"]] = data["mm"]
            self.push()
            return
        if kind == "synced":
            miss = f" Figyelem: {data['total'] - data['cams']} kamera nem ad képet." if data["cams"] < data["total"] else ""
            text = (f"A tábla üres, {self.game.state['players'][self.game.state['current']]['thrower']} jön." if data["empty"]
                    else f"{data['added']} kimaradt nyilat pótoltam. Nézd meg, jó-e, és ha nem, koppints rá." if data["added"] else "Nem látok több nyilat. Ha mégis kimaradt egy, koppints az üres mezőre, és írd be.")
            self.changed()
            self.push(dict(type="note", text="Frissítve. " + text + miss, error=False))
            return
        if kind == "dart":
            self.last = dict(data, t=time.time())
        self.changed()

    def changed(self):
        self.touched_at = time.time()
        g = self.game.state
        self.detector.full = not g["bull"] and not self.stopped and (len(g["visit"]) >= 3 or g["legwon"] or g["bust"])
        write_json(self.game_path, dict(id=self.game.id, config=self.game.config, events=self.game.events, stopped=self.stopped))
        over = self.game.state["winner"] is not None
        if over or self.saved:
            self.store.save_match(self.game)
            self.t_result(over)
            self.saved = over
        self.push()

    def finish(self):
        """Új játék előtt a félbehagyott meccs dobásai is bekerülnek a statisztikába."""
        if not self.saved:
            self.store.save_match(self.game)

    def start_game(self, conf):
        conf = clean_config(conf)
        self.finish()
        self.store.ensure([m for side in conf["members"] for m in side])
        self.game, self.saved, self.stopped = Game(conf), False, False

    # ---- bajnokság ----
    def tournament(self, tid):
        t = next((t for t in self.store.tournaments() if t["id"] == tid), None)
        if not t:
            raise ValueError("Ez a bajnokság már nincs meg.")
        return t

    def t_result(self, over):
        c, s = self.game.config, self.game.state
        if not c.get("tid"):
            return
        try:
            t = self.tournament(c["tid"])
            m = t["matches"].get(c["mid"])
            if not m or [t["entrants"][m[k]]["members"] if m[k] is not None else None for k in "ab"] != c["members"]:
                return
            key = "sets" if c["sets"] > 1 else "legs_total"
            T.result(t, c["mid"], "ab"[s["winner"]] if over else None, [p[key] for p in s["players"]])
            self.store.save_tournament(t)
        except ValueError:
            pass

    def t_command(self, c, m):
        if c == "t_new":
            ent = [[str(p).strip()[:20] for p in e if str(p).strip()] for e in m["entrants"]]
            flat = [p for e in ent for p in e]
            if len(set(flat)) != len(flat) or not all(ent):
                raise ValueError("Minden játékos csak egyszer szerepelhet.")
            if m.get("pairs"):
                if len(flat) % 2 or len(flat) < 4:
                    raise ValueError("Párosokhoz páros számú, legalább négy játékos kell.")
                np.random.shuffle(flat)
                ent = [flat[i:i + 2] for i in range(0, len(flat), 2)]
            conf = clean_config(dict(m["config"], players=["a", "b"], members=None))
            if conf["mode"] not in ("x01", "cricket"):
                raise ValueError("Bajnokság X01 vagy Cricket játékkal indítható.")
            for k in ("players", "members"):
                conf.pop(k)
            kind = m["kind"] if m["kind"] in ("ko", "group", "both") else "ko"
            t = T.create(m.get("name", ""), ent, kind, int(m.get("groups", 1)), conf)
            self.store.ensure(flat)
            self.store.save_tournament(t)
        elif c == "t_delete":
            self.store.delete_tournament(m["tid"])
        else:
            t = self.tournament(m["tid"])
            x = t["matches"].get(m["mid"])
            if not x or x["a"] is None or x["b"] is None or x.get("bye"):
                raise ValueError("Ez a meccs még nem játszható.")
            if c == "t_start":
                if x["w"] is not None:
                    raise ValueError("Ennek a meccsnek már van eredménye. Előbb töröld.")
                e = [t["entrants"][x[k]] for k in "ab"]
                self.start_game(dict(t["config"], players=[p["name"] for p in e], members=[p["members"] for p in e], tid=t["id"], mid=x["id"]))
            else:
                T.result(t, x["id"], m.get("winner"), None)
                self.store.save_tournament(t)

    def snapshot(self):
        cams = []
        for i, c in enumerate(self.camcfg):
            cam = self.cams[i]
            cal = cam.calib if cam else None
            size = [cam.frame.shape[1], cam.frame.shape[0]] if cam and cam.frame is not None else None
            cams.append({k: c[k] for k in CAM_DEFAULT if k != "calib"} | dict(
                on=cam is not None, error=cam.error if cam else None, size=size, fps=round(cam.fps) if cam else 0,
                calibrated=cal is not None, drops=len(cam.drops) if cam else 0, flicker=self.detector.flicker.get(i, 0) >= 0.04, moved=self.moved.get(i), points=cal.scaled(size).cal_points().round(1).tolist() if cal and size else None))
        return dict(type="state", ask20=self.ask20, why=self.why(), thrown=self.detector.count, active=self.active, auto_update=self.auto_state["on"], version=VERSION, game=self.game.state | dict(stopped=self.stopped, ack=self.ack == (self.game.id, len(self.game.events))), detector=self.detector.state, auto=self.auto, cameras=cams,
                    settings=self.settings, demo=self.demo, found=self.found, busy=self.busy, last=getattr(self, "last", None),
                    url=f"http://{lan_ip()}:{self.port}", url2=host_url(self.port), cal_names=B.CAL_NAMES, profiles=self.store.players(), modes=MODES)

    def push(self, msg=None):
        text = json.dumps(msg or self.snapshot(), ensure_ascii=False)
        for ws, q in list(self.clients.items()):
            if q.full():
                q.get_nowait()
            q.put_nowait(text)

    # ---- parancsok ----
    async def command(self, m):
        """Parancs végrehajtása, és a felismerő igazítása, ha a játék kézzel változott."""
        g, n = self.game, len(self.game.events)
        try:
            return await self.run_command(m)
        finally:
            if m.get("cmd") in ("next", "undo", "new", "rematch", "stop", "t_start") and (self.game is not g or len(self.game.events) != n):
                s = self.game.state
                self.detector.sync(0 if s["bull"] else len(s["visit"]), moved_on=not s["visit"])

    def why(self):
        """Miért nem számol? Rövid, teendőt is mondó szöveg, vagy None."""
        if not self.active or self.stopped:
            return None
        chosen = [(i, c) for i, c in enumerate(self.cams) if c]
        if not chosen:
            return "Nincs kiválasztott kamera. Nyisd meg a Kamerák oldalt."
        dead = [str(i + 1) for i, c in chosen if c.frame is None or time.time() - c.last > 3]
        if dead:
            return f"Nem ad képet: {', '.join(dead)}. kamera. Nyomd meg a Frissítést, vagy dugd ki és vissza." + (" Az Autodarts ne fusson közben." if len(dead) == len(chosen) else "")
        if not any(c.calib for _, c in chosen):
            return "A kamerák nincsenek kalibrálva. Kamerák oldal, üres táblánál Kalibrálás."
        if not self.auto:
            return "A kamerás számolás ki van kapcsolva. Beírás nézetben pipáld be."
        f = self.detector.failed
        if f and time.time() - f[0] < 60:
            return f"Hiba a felismerésben ({f[1][:80]}). Küldd el a hibajelentést."
        return self.detector.why

    async def run_command(self, m):
        c, g, slot = m.get("cmd"), self.game, m.get("cam")
        if slot is not None and slot not in (0, 1, 2):
            raise ValueError("Ismeretlen kamera.")
        if self.stopped and c in ("dart", "correct", "next", "undo"):
            raise ValueError("Nincs futó meccs. Indíts új játékot.")
        if c in ("dart", "correct"):
            n, mul = int(m["n"]), int(m["m"])
            if not ((n == 0 and mul == 0) or (n == 25 and mul in (1, 2)) or (1 <= n <= 20 and mul in (1, 2, 3))):
                raise ValueError("Érvénytelen dobás.")
            if c == "dart":
                was, self.undone = self.undone, None
                if g.add_dart(n, mul) is not False and self.auto and self.active and any(cam and cam.calib for cam in self.cams):
                    self.learn(len(g.events) - 1, was, n, mul)
            else:
                i = int(m["i"])
                was = dict(g.events[i]) if 0 <= i < len(g.events) else {}
                if g.correct(i, n, mul) and not was.get("fell"):
                    self.learn(i, was, n, mul, again=not (was.get("auto") or was.get("fill")))
        elif c == "next":
            g.next(fill=bool(g.state["visit"]))
        elif c == "stop":
            if g.state["winner"] is None:
                self.store.drop_match(g.id)
                self.game, self.saved, self.stopped = Game(g.config), False, True
        elif c == "ack":
            self.ack = (g.id, len(g.events))
        elif c == "resync":
            if not any(cam and cam.calib for cam in self.cams):
                raise ValueError("Nincs kalibrált kamera. Nyisd meg a Kamerák oldalt.")
            for i, cam in enumerate(self.cams):                         # az elakadt kamera újraindul
                if cam and (cam.error or time.time() - cam.last > 1.5):
                    await asyncio.to_thread(self.open_cam, i)
            # a körben lévő dobásokat csak a rendezés pillanatában kérdezzük le: közben még beíródhat egy nyíl
            self.detector.resync(lambda: [] if self.stopped or self.game.state["bull"] else self.game.state["visit"])
        elif c == "update":
            new = await asyncio.to_thread(latest)
            if new is None:
                raise ValueError("Nem érem el a frissítéseket. Van internet a gépen?")
            if new <= int(VERSION):
                return f"Ez a legfrissebb változat ({VERSION})."
            if sys.platform != "win32" or FROZEN:
                raise ValueError(f"Van új változat ({new}), de itt nem telepíthető magától.")
            self.install(new)
            return f"Frissítés a {new}. változatra. Kb. fél perc, az oldal magától visszajön."
        elif c == "auto_update":
            self.auto_state["on"] = bool(m["on"])
            self.save_cfg()
        elif c == "wake":
            await self.set_active(True)
        elif c == "standby":
            await self.set_active(False)
        elif c == "quit":
            await self.quit()
            return "A program leállt. Az asztali ikonnal indíthatod újra."
        elif c == "undo":
            last = g.events[-1] if g.events else {}
            self.undone = dict(last) if last.get("auto") else None       # ha most kézzel írnak be helyette mást, az javítás
            g.undo()
        elif c == "fixes_clear":
            await asyncio.to_thread(self.fixes.clear)
            return "A hibatérkép üres, innentől újra gyűjtöm a javításokat."
        elif c == "new":
            self.start_game(m["config"])
        elif c == "rematch":
            conf = {k: v for k, v in self.game.config.items() if k not in ("tid", "mid", "numbers")}
            self.start_game(conf)
        elif c == "player_save":
            old, new = str(m.get("old") or ""), str(m["name"]).strip()[:20]
            active = [p for side in self.game.config["members"] for p in side]
            if old and old != new and old in active and self.game.state["winner"] is None and self.game.events:
                raise ValueError("Meccs közben a játékos nem nevezhető át.")
            self.store.save_player(old, new, m.get("color"), m.get("pattern"))
            if old and old != new and old in active:
                gc = self.game.config
                gc["players"] = [new if p == old else p for p in gc["players"]]
                gc["members"] = [[new if p == old else p for p in side] for side in gc["members"]]
                self.game = Game(gc, self.game.events, self.game.id)
        elif c == "player_reset":
            self.store.reset_player(m["name"])
        elif c == "player_delete":
            self.store.delete_player(m["name"])
        elif c.startswith("t_") and c in ("t_new", "t_start", "t_result", "t_delete"):
            self.t_command(c, m)
        elif c == "auto":
            self.auto = bool(m["on"])
        elif c == "reset_detector":
            self.detector.reset()
        elif c == "settings":
            for k, v in m["values"].items():
                if k in LIMITS:
                    self.settings[k] = min(LIMITS[k][1], max(LIMITS[k][0], float(v)))
            self.save_cfg()
        elif c == "scan" and not self.demo:
            self.busy = "Kamerák keresése…"; self.push()
            try:
                used = [k["index"] for k, cam in zip(self.camcfg, self.cams) if cam]
                res = await asyncio.to_thread(scan, used)
                self.thumbs = {i: self.jpeg(cv2.resize(f, (320, 180))) for i, f in res}
                self.found = sorted([i for i, _ in res] + used)
            finally:
                self.busy = None
        elif c == "camera" and not self.demo:
            conf, vals = self.camcfg[slot], m["values"]
            if "index" in vals:
                conf["ok20"] = False
            reopen = False
            if "index" in vals:
                idx = None if vals["index"] is None else max(0, min(20, int(vals["index"])))
                for j, o in enumerate(self.camcfg):       # egy kamera csak egy helyen lehet
                    if j != slot and idx is not None and o["index"] == idx:
                        o["index"], o["calib"] = None, None
                        await asyncio.to_thread(self.open_cam, j)
                if idx != conf["index"]:
                    conf["index"], conf["calib"], reopen = idx, None, True
            if "height" in vals:
                conf["width"], conf["height"] = (1920, 1080) if int(vals["height"]) == 1080 else (1280, 720)
                reopen = True
            for k in ("autofocus", "auto_exposure"):
                if k in vals:
                    conf[k] = bool(vals[k])
            for k, lo, hi in (("focus", 0, 1023), ("exposure", -13, 0)):
                if k in vals:
                    conf[k] = min(hi, max(lo, int(vals[k])))
            if reopen:
                await asyncio.to_thread(self.open_cam, slot)
            elif self.cams[slot]:
                for k in vals:
                    self.cams[slot].cmds.put(k)
            self.save_cfg()
        elif c == "dialog" and self.cams[slot]:
            self.cams[slot].cmds.put("dialog")
        elif c == "calibrate":
            if slot is None and self.detector.count and not m.get("force"):
                raise ValueError("Előbb szedd ki a nyilakat a táblából, aztán nyomd meg újra a Kalibrálást.")
            todo = [i for i in ([slot] if slot is not None else range(3)) if self.cams[i]]
            if not todo:
                raise ValueError("Előbb válassz kamerát.")
            self.busy = "Kalibrálás…"; self.push()
            notes, shots, sure_all = [], {}, True
            try:
                for i in todo:
                    try:
                        cam = self.cams[i]
                        img = await asyncio.to_thread(self.average, cam)
                        cal, rms, sure = await asyncio.to_thread(auto_calibrate, img, cam.calib if self.camcfg[i].get("ok20") else None)
                        cal.base = await asyncio.to_thread(self.baseline, img, cal)
                        shots[i] = (img, cal)
                        if not self.camcfg[i].get("ok20"):
                            sure_all = False
                        notes.append(f"{i+1}. kamera: kész, illesztési hiba {rms:.1f} mm.".replace(f"{rms:.1f}", f"{rms:.1f}".replace(".", ",")))
                    except CalibrationError as e:
                        notes.append(f"{i+1}. kamera: {e}")
                if shots and not sure_all:                              # a számozás egyeztetése a kamerák között
                    known = next((i for i in shots if self.camcfg[i].get("ok20")), None)
                    cals, _ = await asyncio.to_thread(align_numbers, shots, known)
                    shots = {i: (shots[i][0], cals[i]) for i in shots}
                for i, (_, cal) in shots.items():
                    self.set_calib(i, cal)
            finally:
                self.busy = None
            if shots and not sure_all:
                self.ask20 = True
            return "\n".join(notes)
        elif c == "ok20":                                               # a felhasználó megnézte: jó helyen van a 20-as
            for i, cam in enumerate(self.cams):
                if cam and cam.calib:
                    self.camcfg[i]["ok20"] = True
            self.ask20 = False
            self.save_cfg()
        elif c == "set20":                                              # a felhasználó rákoppintott az igazi 20-asra
            cam = self.cams[slot]
            if not cam or not cam.calib or cam.frame is None:
                raise ValueError("Előbb kalibráld a kamerát.")
            new = cam.calib.rotated(int(m["sector"]) % 20)
            new.base = cam.calib.base
            if int(m["sector"]) % 2:
                raise ValueError("Az nem a 20-as: ott világos mező van. Koppints pontosan a 20-as számra.")
            shots = {i: (q.frame.copy(), new if i == slot else q.calib) for i, q in enumerate(self.cams) if q and q.calib and q.frame is not None}
            cals, _ = await asyncio.to_thread(align_numbers, shots, slot)
            for i, cal in cals.items():
                self.set_calib(i, cal)
        elif c in ("manual", "rotate"):
            cam = self.cams[slot]
            if not cam or cam.frame is None:
                raise ValueError("Ettől a kamerától nem jön kép.")
            if c == "rotate":
                if not cam.calib:
                    raise ValueError("Előbb kalibráld a kamerát.")
                new = cam.calib.rotated(int(m["by"]))
                new.base = cam.calib.base
                self.set_calib(slot, new)
            else:
                img = await asyncio.to_thread(self.average, cam)
                cal, snapped = await asyncio.to_thread(from_points, m["points"], (img.shape[1], img.shape[0]), img, bool(m.get("refine", True)))
                cal.base = await asyncio.to_thread(self.baseline, img, cal)
                self.set_calib(slot, cal)
                self.changed()
                return "Kalibráció mentve, a drótokhoz igazítva." if snapped else "Kalibráció mentve a megadott pontokkal."
        elif c == "demo_throw" and self.demo:
            x, y = float(m.get("x", np.random.normal(0, 60))), float(m.get("y", np.random.normal(-80, 60)))
            if not self.world.hand:
                self.world.throw(x, y)
        elif c == "demo_takeout" and self.demo:
            self.world.takeout()
        elif c == "demo_bump" and self.demo:
            self.sims[slot].bump()
        else:
            raise ValueError("Ismeretlen parancs.")
        self.changed()

    def learn(self, i, was, n, m, again=False):
        """Javítás feljegyzése, a dobás kameraképeivel együtt."""
        r = self.fixes.add(self.game.id, i, was, dict(n=n, m=m), again)
        if not r:
            return
        frames = {}
        if was and was.get("x") is not None:                             # a méréskori előtte-utána képek
            for _, _, extra, im in reversed(list(self.detector.shots)):
                if any(abs(h["x"] - was["x"]) < .06 and abs(h["y"] - was["y"]) < .06 for h in extra.get("hits", ()) if h.get("x") is not None):
                    frames = {f"k{c + 1}-{w}": f for c, p in im.items() for w, f in zip(("elotte", "utana"), p)}
                    break
        frames = frames or {f"k{c + 1}-most": cam.frame for c, cam in enumerate(self.cams) if cam and cam.frame is not None}

        def write():
            try:
                self.fixes.images(r, {k: self.jpeg(f, 88) for k, f in frames.items()})
            except (OSError, cv2.error):
                pass
        threading.Thread(target=write, daemon=True).start()

    def report(self):
        """Hibajelentés: beállítások, mérési napló és az utolsó események előtte-utána képei."""
        d, b = self.detector, io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            info = dict(version=VERSION, time=time.time(), platform=sys.platform, cpu=os.cpu_count(), settings=self.settings, state=d.state, count=d.count,
                        debug=d.debug, flicker=d.flicker, auto=self.auto, moved=self.moved, cameras=[{**c, "info": cam.info if cam else None, "fps": round(cam.fps, 1) if cam else None,
                        "error": cam.error if cam else None, "drops": cam.drops if cam else None} for c, cam in zip(self.camcfg, self.cams)], game=self.game.config["mode"])
            z.writestr("info.json", json.dumps(info, ensure_ascii=False, indent=1, default=float))
            z.writestr("naplo.json", json.dumps(list(d.log), ensure_ascii=False, default=float))
            for name, data in self.fixes.files():
                z.writestr("javitasok/" + name, data)
            for i, cam in enumerate(self.cams):
                if cam and cam.frame is not None:
                    z.writestr(f"most-{i + 1}.jpg", self.jpeg(cam.frame, 92))
            for k, (t, what, extra, im) in enumerate(list(d.shots)):
                z.writestr(f"{k:02d}.json", json.dumps(dict(t=t, what=what, **extra), ensure_ascii=False, default=float))
                for c, (a, e) in im.items():
                    z.writestr(f"{k:02d}-k{c + 1}-elotte.jpg", self.jpeg(a, 90)); z.writestr(f"{k:02d}-k{c + 1}-utana.jpg", self.jpeg(e, 90))
        return b.getvalue()

    # ---- HTTP ----
    @staticmethod
    def jpeg(img, q=80):
        return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()

    def view(self, slot, grid, width):
        cam = self.cams[slot]
        if not cam or cam.frame is None:
            return None
        img = cam.frame
        cal = cam.calib
        if width and width < img.shape[1]:
            img = cv2.resize(img, (width, round(img.shape[0] * width / img.shape[1])), interpolation=cv2.INTER_AREA)
        else:
            img = img.copy()
        if grid and cal:
            overlay(img, cal.scaled((img.shape[1], img.shape[0])))
        return self.jpeg(img)

    @staticmethod
    def sharp(f):
        h, w = f.shape[:2]
        g = cv2.cvtColor(f[h // 5:-h // 5, w // 5:-w // 5], cv2.COLOR_BGR2GRAY)
        return round(float(cv2.Laplacian(cv2.GaussianBlur(g, (3, 3), 0), cv2.CV_32F).var()), 1)

    def sharpness(self):
        fs = [cam.frame if cam else None for cam in self.cams]
        return [None if f is None else self.sharp(f) for f in fs]

    async def ws(self, req):
        origin = req.headers.get("Origin")
        if origin and urlparse(origin).netloc != req.host:      # idegen weboldal ne vezérelhesse
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(req)
        q = self.clients[ws] = asyncio.Queue(30)
        ws.setup = req.query.get("role") == "setup"

        async def sender():
            while True:
                await ws.send_str(await q.get())
        task = asyncio.create_task(sender())
        q.put_nowait(json.dumps(self.snapshot(), ensure_ascii=False))
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                note = err = None
                try:
                    note = await self.command(json.loads(msg.data))
                    if note:
                        self.push()
                except (CalibrationError, ValueError) as e:
                    err = str(e)
                except (KeyError, TypeError, IndexError, AttributeError) as e:
                    err = f"Hibás kérés ({type(e).__name__})."
                if note or err:
                    q.put_nowait(json.dumps(dict(type="note", text=note or err, error=bool(err)), ensure_ascii=False))
        finally:
            task.cancel()
            self.clients.pop(ws, None)
        return ws

    async def live(self, req):
        """Élőkép kockánként: a böngésző kéri a következőt, így nem tud beragadni és nem gyűlik fel késés."""
        slot = int(req.match_info["slot"])
        try:
            after, width = int(req.query.get("utan", -1)), int(req.query.get("w", 0))
        except ValueError:
            raise web.HTTPBadRequest()
        end = time.time() + 1.5
        while True:
            cam = self.cams[slot]
            if cam and cam.frame is not None and cam.fid != after:
                break
            if time.time() > end:
                return web.Response(status=204, headers={"Cache-Control": "no-store"})
            await asyncio.sleep(0.01)
        fid, f = cam.fid, cam.frame
        j = await asyncio.to_thread(self.view, slot, req.query.get("grid") == "1", width)
        if not j:
            return web.Response(status=204)
        h = {"Cache-Control": "no-store", "X-Kep": str(fid), "X-Fps": str(round(cam.fps))}
        if req.query.get("eles") == "1":
            h["X-Eles"] = str(await asyncio.to_thread(self.sharp, f))
        return web.Response(body=j, content_type="image/jpeg", headers=h)

    async def still(self, req):
        j = await asyncio.to_thread(self.view, int(req.match_info["slot"]), False, 0)
        if not j:
            raise web.HTTPNotFound()
        return web.Response(body=j, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def straight(self, req):
        cam = self.cams[int(req.match_info["slot"])]
        if not cam or not cam.calib or cam.frame is None:
            raise web.HTTPNotFound()
        f = cam.frame
        img = await asyncio.to_thread(upright, f, cam.calib.scaled((f.shape[1], f.shape[0])))
        return web.Response(body=self.jpeg(img, 88), content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def thumb(self, req):
        i = int(req.match_info["i"])
        for cam, c in zip(self.cams, self.camcfg):
            if cam and c["index"] == i and cam.frame is not None:
                return web.Response(body=self.jpeg(cv2.resize(cam.frame, (320, 180))), content_type="image/jpeg")
        j = getattr(self, "thumbs", {}).get(i)
        if not j:
            raise web.HTTPNotFound()
        return web.Response(body=j, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    def routes(self):
        app = web.Application()

        def page(name):
            async def h(_):
                return web.FileResponse(WEB / name, headers={"Cache-Control": "no-cache"})
            return h
        app.router.add_get("/", page("index.html"))
        app.router.add_get("/ipad", page("ipad.html"))
        app.router.add_get("/kamerak", page("kamerak.html"))
        app.router.add_get("/uj", page("uj.html"))
        app.router.add_get("/jatekosok", page("jatekosok.html"))
        app.router.add_get("/bajnoksag", page("bajnoksag.html"))

        async def players(_):
            return web.json_response(dict(players=self.store.summary(), colors=COLORS, patterns=PATTERNS))

        async def player(req):
            d = self.store.player(req.query.get("nev", ""))
            if not d:
                raise web.HTTPNotFound()
            return web.json_response(d)

        async def tours(_):
            return web.json_response([T.view(t) for t in self.store.tournaments()])
        app.router.add_get("/api/jatekosok", players)
        app.router.add_get("/api/jatekos", player)
        app.router.add_get("/api/bajnoksagok", tours)

        async def report(_):
            z = await asyncio.to_thread(self.report)
            return web.Response(body=z, content_type="application/zip", headers={"Content-Disposition": 'attachment; filename="darts-hibajelentes.zip"'})
        app.router.add_get("/api/hibajelentes", report)

        async def fixes(_):
            return web.json_response(self.fixes.summary(), headers={"Cache-Control": "no-store"})
        app.router.add_get("/api/javitasok", fixes)

        async def status(_):
            return web.json_response(dict(program="darts", version=VERSION, active=self.active))

        async def control(req):
            o = req.headers.get("Origin")
            if o and urlparse(o).netloc != req.host:
                raise web.HTTPForbidden()
            if req.match_info["mit"] == "ebreszt":
                await self.set_active(True)
            else:
                await self.quit()
            return web.json_response(dict(ok=True))
        app.router.add_get("/api/allapot", status)
        app.router.add_post("/api/{mit:ebreszt|leallit}", control)
        for f in ("kozos.css", "kozos.js", "ikon.png"):
            app.router.add_get("/" + f, page(f))
        app.router.add_get("/ws", self.ws)
        app.router.add_get("/elo/{slot:[0-2]}", self.live)
        app.router.add_get("/kep/{slot:[0-2]}", self.still)
        app.router.add_get("/szembol/{slot:[0-2]}", self.straight)
        app.router.add_get("/talalt/{i:[0-9]+}", self.thumb)

        async def start(_):
            self.loop = asyncio.get_running_loop()
            self.detector.start()

            async def ticker():
                n, last_sig = 0, None
                while True:
                    await asyncio.sleep(0.4)
                    for i, c in enumerate(self.cams):                    # végleg elakadt kamera újranyitása
                        if self.active and c and time.time() - c.last > 12 and time.time() - self.reopened.get(i, 0) > 40:
                            self.reopened[i] = time.time()
                            await asyncio.to_thread(self.open_cam, i)
                    if self.clients:
                        self.seen = time.time()
                        sig = [(c.error, c.frame is None) if c else None for c in self.cams] + [self.why(), self.detector.count >= 3]
                        if sig != last_sig:         # kamera elindult, leállt vagy hibázik
                            last_sig = sig
                            self.push()
                    elif self.active and time.time() - self.seen > IDLE:
                        await self.set_active(False)
                    if any(ws.setup for ws in self.clients):
                        s = await asyncio.to_thread(self.sharpness)
                        self.push(dict(type="focus", values=s, debug=self.detector.debug))
                        n += 1
                        if n % 5 == 0:
                            self.push()
            self.tick = asyncio.create_task(ticker())
            self.upd = asyncio.create_task(self.auto_update())
        app.on_startup.append(start)
        return app


def keep_awake(on):
    """Játék közben ne aludjon el a Windows."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x1 | 0x2 if on else 0))


def ask(port, path, post=False):
    """A már futó példány megszólítása. None: nem fut (vagy nem ez a program)."""
    try:
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=b"" if post else None)
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open(r, timeout=20 if post else 3) as f:
            return json.loads(f.read())
    except (OSError, ValueError):
        return None


def busy(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def addresses(port):
    ip = lan_ip()
    return (f"  Eredményjelző:  http://{ip}:{port}\n  iPad:           http://{ip}:{port}/ipad"
            f"\n  vagy névvel:    {host_url(port)}/ipad\n  Kamerák:        http://{ip}:{port}/kamerak\n")


def launch(port, log):
    """Elindítja a programot ablak nélkül a háttérben, és megvárja, amíg él."""
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0       # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([str(w if w.exists() else exe), str(ROOT / "start.py"), "--port", str(port)], cwd=ROOT, creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=sys.platform != "win32")
    print("\n  Indul a program...", flush=True)
    for _ in range(60):
        time.sleep(1)
        r = ask(port, "/api/allapot")
        if r and r.get("version") == VERSION:
            print("\n  DARTS SZÁMLÁLÓ: elindult, a háttérben fut.\n\n" + addresses(port) + "\n  Ezt az ablakot bezárhatod.", flush=True)
            return 0
    print("\n  Nem indult el. A napló vége:\n", flush=True)
    if log.exists():
        print("\n".join(log.read_text("utf-8", "replace").splitlines()[-25:]))
    return 1


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--demo", action="store_true", help="virtuális kamerák")
    a.add_argument("--port", type=int)
    a.add_argument("--no-browser", action="store_true")
    a.add_argument("--hatter", action="store_true", help="készenlétben indul, kikapcsolt kamerákkal")
    a.add_argument("--inditas", action="store_true", help="háttérben indítja a programot, majd kilép")
    a.add_argument("--data", default=str(ROOT / "adatok"))
    o = a.parse_args()
    port, data = o.port or (8090 if o.demo else 8080), Path(o.data)
    data.mkdir(parents=True, exist_ok=True)
    log = data / "naplo.txt"
    if sys.stdout is None or sys.stderr is None:            # ablak nélkül (pythonw) a napló fájlba megy
        if log.exists() and log.stat().st_size > 1_000_000:
            log.unlink()
        sys.stdout = sys.stderr = log.open("a", encoding="utf-8", buffering=1)
        print(time.strftime("--- indulás %Y-%m-%d %H:%M:%S"))
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if busy(port):
        r = ask(port, "/api/allapot")
        if not r or r.get("program") != "darts":
            if ask(port, "/api/bajnoksagok") is not None:
                print("\n  Még fut a darts program régi változata. Zárd be a fekete ablakát, aztán indítsd újra ezt.")
            else:
                print(f"\n  A {port}-as portot egy másik program használja. Zárd be azt, vagy indítsd újra a gépet.")
            return 1
        if r.get("version") == VERSION:                     # már fut: csak felébresztjük
            if not o.hatter:
                ask(port, "/api/ebreszt", post=True)
                if not o.no_browser:
                    webbrowser.open(f"http://localhost:{port}/")
                print("\n  A program már fut.\n\n" + addresses(port))
            return 0
        ask(port, "/api/leallit", post=True)                # régebbi változat fut: lecseréljük
        for _ in range(40):
            if not busy(port):
                break
            time.sleep(0.25)
    if o.inditas:
        return launch(port, log)
    app = App(o.demo, data, port, active=not o.hatter)
    keep_awake(not o.hatter)
    print(f"\n  DARTS SZÁMLÁLÓ{' (DEMÓ)' if o.demo else ''}\n\n{addresses(port)}\n  Leállítás: zárd be ezt az ablakot.\n", flush=True)
    if not o.no_browser and not o.hatter:
        ready = any(c["calib"] for c in app.camcfg)
        threading.Timer(1.5, webbrowser.open, [f"http://localhost:{port}/" + ("" if ready else "kamerak")]).start()
    web.run_app(app.routes(), host="0.0.0.0", port=port, print=None)
    return 0
