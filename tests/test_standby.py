"""Keszenlet, inditas iPadrol, masodik inditas, leallitas."""
import asyncio, subprocess, sys, tempfile, time, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.main import ask, busy
from playwright.async_api import async_playwright
P=8093; d=tempfile.mkdtemp(); run=lambda *a: [sys.executable,"start.py","--port",str(P),"--data",d,"--demo","--no-browser",*a]
async def main():
    s=subprocess.Popen(run("--hatter"),stdout=subprocess.DEVNULL); 
    for _ in range(40):
        time.sleep(.25)
        if busy(P): break
    assert ask(P,"/api/allapot")["active"] is False
    async with async_playwright() as pw:
        b=await pw.chromium.launch(); p=await b.new_page(viewport=dict(width=1180,height=820)); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)))
        await p.goto(f"http://127.0.0.1:{P}/ipad"); await p.wait_for_selector("#alszik"); await p.wait_for_timeout(400); await p.screenshot(path="/tmp/shots/alszik.png")
        await p.click("#alszik button"); await p.wait_for_function("allapot.active&&allapot.cameras.every(c=>c.on&&!c.error)",timeout=10000); assert not await p.is_visible("#alszik")
        await p.goto(f"http://127.0.0.1:{P}/kamerak"); await p.wait_for_timeout(800); await p.click("#alv"); await p.wait_for_selector("#alszik"); assert ask(P,"/api/allapot")["active"] is False
        r=await asyncio.to_thread(subprocess.run,run(),capture_output=True,text=True); assert r.returncode==0 and "már fut" in r.stdout,r; assert ask(P,"/api/allapot")["active"]
        await p.wait_for_function("allapot.active"); p.on("dialog",lambda x:asyncio.ensure_future(x.accept())); await p.click("#vége"); await p.wait_for_timeout(1500)
        assert not busy(P) and s.wait(5)==0; print("JS:",errs); await b.close()
asyncio.run(main()); print("keszenlet OK")
