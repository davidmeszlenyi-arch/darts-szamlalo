"""Az elokep nem villanhat: minden megjelenitett kockaban van kep, es a dobozok ujrarajzolasa sem uriti ki."""
import asyncio, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pathlib import Path
from aiohttp import web
import app.main as M
from playwright.async_api import async_playwright
async def main():
    a = M.App(True, Path(tempfile.mkdtemp()), 8098); r = web.AppRunner(a.routes()); await r.setup(); await web.TCPSite(r, "127.0.0.1", 8098).start(); await asyncio.sleep(2)
    await a.command(dict(cmd="calibrate", force=True)); await asyncio.sleep(3); await a.command(dict(cmd="ok20"))
    async with async_playwright() as pw:
        for br in ("chromium", "webkit"):
            try: b = await getattr(pw, br).launch()
            except Exception: print(br, "nincs telepitve"); continue
            p = await b.new_page(viewport=dict(width=1180, height=820)); errs = []; p.on("pageerror", lambda e: errs.append(str(e)))
            await p.goto("http://127.0.0.1:8098/kamerak"); await p.wait_for_function("[...document.querySelectorAll('#k canvas')].length===3&&[...document.querySelectorAll('#k canvas')].every(c=>c.width>400)", timeout=15000)
            await p.evaluate("""()=>{window.ures=0;window.kocka=0;const f=()=>{const c=[...document.querySelectorAll('#k canvas')];if(c.length!==3)ures++;for(const v of c){kocka++;const t=document.createElement('canvas');t.width=t.height=8;const g=t.getContext('2d');g.drawImage(v,0,0,8,8);const d=g.getImageData(0,0,8,8).data;let s=0;for(let i=0;i<d.length;i+=4)s+=d[i]+d[i+1]+d[i+2];if(s<500)ures++}requestAnimationFrame(f)};f();window.elso=document.querySelector('#k canvas')}""")
            for k in range(6): await p.wait_for_timeout(500); await p.evaluate("kulcs='';rajz(allapot)")     # eroltetett ujrarajzolas
            print(br, await p.evaluate("[kocka,ures]")); assert await p.evaluate("ures===0&&elso.isConnected")
            await p.evaluate("elo(0)"); await p.wait_for_timeout(1200); assert await p.evaluate("document.querySelector('#szín canvas').width") >= 1280
            await p.screenshot(path="/tmp/shots/nagykep.png"); await p.evaluate("bezar()"); await p.wait_for_timeout(900); await p.screenshot(path="/tmp/shots/kamerak15.png"); assert not errs, errs; await b.close()
    print("elokep OK"); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
