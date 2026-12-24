"""Javítási napló: rossz mérés javítása, kimaradt nyíl, visszavonás utáni beírás, újrajavítás, hibajelentés, felület."""
import asyncio, io, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pathlib import Path
from aiohttp import web
import app.main as M
from playwright.async_api import async_playwright
async def main():
    d = Path(tempfile.mkdtemp()); a = M.App(True, d, 8097); r = web.AppRunner(a.routes()); await r.setup(); await web.TCPSite(r, "127.0.0.1", 8097).start(); await asyncio.sleep(2)
    c = lambda **k: a.command(k)
    await c(cmd="calibrate", force=True); await asyncio.sleep(3); await c(cmd="new", config=dict(players=["A", "B"])); f = a.fixes
    for x, y in ((0, -60), (80, 36)): a.world.throw(x, y); await asyncio.sleep(2)
    v = a.game.state["visit"]; assert [q["label"] for q in v] == ["20", "10"], v
    await c(cmd="correct", i=v[0]["i"], n=1, m=1); assert f.items[-1]["kind"] == "szomszed" and f.seen == 2
    await asyncio.sleep(1); assert len(list(f.dir.glob("*.jpg"))) == 6
    await c(cmd="correct", i=v[0]["i"], n=20, m=1); assert not f.items                      # mégis jó volt
    await c(cmd="correct", i=v[1]["i"], n=10, m=2); assert [q["kind"] for q in f.items] == ["gyuru"]
    await c(cmd="correct", i=v[1]["i"], n=3, m=1); assert [q["kind"] for q in f.items] == ["messze"]
    await c(cmd="dart", n=19, m=1); assert f.items[-1]["kind"] == "kimaradt"
    i = a.game.state["visit"][2]["i"]; await c(cmd="correct", i=i, n=7, m=1); assert len(f.items) == 2 and f.items[-1]["now"]["n"] == 7
    a.world.takeout(); await asyncio.sleep(3.5); a.world.throw(0, -60); await asyncio.sleep(2); assert len(a.game.state["visit"]) == 1
    await c(cmd="undo"); await c(cmd="dart", n=5, m=1); assert f.items[-1]["kind"] == "szomszed" and f.items[-1]["was"]["n"] == 20
    a.world.takeout(); await asyncio.sleep(3.5); assert len(f.items) == 3
    z = zipfile.ZipFile(io.BytesIO(await asyncio.to_thread(a.report))); assert "javitasok/javitasok.json" in z.namelist()
    assert len(M.Corrections(f.dir).items) == 3
    await c(cmd="auto", on=False); await c(cmd="dart", n=5, m=1); assert len(f.items) == 3   # kézi mód: nem hiba
    print(f.summary())
    async with async_playwright() as pw:
        b = await pw.chromium.launch(); p = await b.new_page(viewport=dict(width=1180, height=820)); errs = []; p.on("pageerror", lambda e: errs.append(str(e)))
        await p.goto("http://127.0.0.1:8097/kamerak"); await p.wait_for_timeout(900)
        for q in await p.query_selector_all("dialog[open] button"): await q.click(); break
        await p.wait_for_timeout(400); await p.click("#téved summary"); await p.wait_for_timeout(600); os.makedirs("/tmp/shots", exist_ok=True); await (await p.query_selector("#téved")).screenshot(path="/tmp/shots/teved.png")
        p.on("dialog", lambda x: asyncio.ensure_future(x.accept())); await p.click("#tn"); await p.wait_for_timeout(1000); assert not f.items and not errs, errs
        await b.close()
    print("javitasi naplo OK"); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
