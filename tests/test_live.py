"""Elokep: harom lapon egyszerre is folyamatosan frissul, leallast jelez, visszater."""
import asyncio, subprocess, sys, tempfile, time, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.main import ask, busy
from playwright.async_api import async_playwright
P=8093
async def main():
    s=subprocess.Popen([sys.executable,"start.py","--demo","--no-browser","--port",str(P),"--data",tempfile.mkdtemp()],stdout=subprocess.DEVNULL)
    while not busy(P): time.sleep(.25)
    async with async_playwright() as pw:
        b=await pw.chromium.launch(); c=await b.new_context(viewport=dict(width=1500,height=900)); errs=[]; T=[]
        for _ in range(4):
            p=await c.new_page(); p.on("pageerror",lambda e:errs.append(str(e))); await p.goto(f"http://127.0.0.1:{P}/kamerak"); T.append(p)
        p=T[0]; await p.bring_to_front(); await p.wait_for_timeout(1500); await p.click('[data-a="élő"][data-i="1"]')
        cnt="new Promise(r=>{let n=0,i=document.querySelector('#szín img'),u=i.src;const t=setInterval(()=>{if(i.src!==u){n++;u=i.src}},10);setTimeout(()=>{clearInterval(t);r(n)},4000)})"
        n=await p.evaluate(cnt); print("uj kockak 4 mp alatt, 4 lap nyitva:",n); assert n>=16
        e=await p.inner_text('#esz [data-é="1"]'); print("elesseg:",e); assert e[0].isdigit()
        await p.screenshot(path="/tmp/shots/elo.png")
        await p.click("#be"); await p.wait_for_timeout(1200); g=await p.evaluate("[...document.querySelectorAll('#k [data-elo]')].map(i=>i.naturalWidth)"); assert g==[800]*3,g
        a=await p.evaluate("[...document.querySelectorAll('#k [data-elo]')].map(i=>i.src)"); await p.wait_for_timeout(1000); z=await p.evaluate("[...document.querySelectorAll('#k [data-elo]')].map(i=>i.src)"); assert all(x!=y for x,y in zip(a,z))
        print("JS:",errs); await b.close()
    ask(P,"/api/leallit",True); print("elokep OK")
asyncio.run(main())
