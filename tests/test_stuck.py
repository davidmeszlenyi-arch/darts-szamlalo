"""Nem ragadhat be: kezi leptetes, uj jatek, esti feny, villodzas."""
import asyncio, os, sys, tempfile; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pathlib import Path
import numpy as np
from aiohttp import web
import app.main as M
from app import board as B
async def main():
    np.random.seed(3); a=M.App(True,Path(tempfile.mkdtemp()),8096); r=web.AppRunner(a.routes()); await r.setup(); await asyncio.sleep(2)
    print(await a.command(dict(cmd="calibrate",force=True))); await asyncio.sleep(2.5); w=a.world; bad=0
    G=lambda: a.game.state
    async def throw(n=1,t=1.9):
        for _ in range(n): w.throw(*np.random.uniform(-100,100,2)); await asyncio.sleep(t)
    async def take(): w.takeout(); await asyncio.sleep(3)
    async def new(): await a.command(dict(cmd="new",config=dict(mode="x01",start=501,legs=2,players=["A","B","C"])))
    def ck(n,cur,vis):
        nonlocal bad; g=G(); ok=(g["current"],len(g["visit"]))==(cur,vis); bad+=not ok; print("OK  " if ok else "ROSSZ",n,(g["current"],len(g["visit"])),"" if ok else f"vart {(cur,vis)} {a.detector.state} {a.detector.count} {a.detector.debug} why={a.why()} {[(x[1],x[2]) for x in list(a.detector.log) if x[1] not in('ready','hand','measure')][-4:]}",flush=True)
    await new(); await throw(3); ck("harom nyil",0,3)
    await a.command(dict(cmd="next")); await take(); ck("kezi leptetes utan kiszedes: nem ugrik kettot",1,0); await throw(2); ck("utana mer",1,2)
    await new(); await take(); ck("uj jatek, nyilak bent maradtak",0,0); await throw(3); ck("utana mer",0,3); await take(); ck("kiszedes",1,0)
    await throw(3); w.takeout(); await asyncio.sleep(.8); w.light=.6; await asyncio.sleep(7); ck("lekapcsolt lampa kiszedes kozben",2,0); await throw(3); ck("sotetebben is mer",2,3); await take(); ck("kiszedes",0,0)
    w.light=1.0; await asyncio.sleep(9.5); await throw(2); ck("visszakapcsolt lampa",0,2); await take()
    w.flick=.12; await asyncio.sleep(4); c=G()["current"]; await throw(3,3.6); ck("villodzo feny",c,3); w.takeout(); await asyncio.sleep(7); ck("kiszedes villodzasban",(c+1)%3,0)
    print("hibas:",bad); os._exit(bad)
asyncio.run(main())
