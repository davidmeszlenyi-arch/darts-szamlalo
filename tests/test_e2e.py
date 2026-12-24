"""Teljes lanc: szimulalt kamerak -> szerver -> bongeszo."""
import asyncio, json, subprocess, sys, os, tempfile
import aiohttp, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import board as B
SHOT="/tmp/shots"; os.makedirs(SHOT, exist_ok=True)
async def main():
    d=tempfile.mkdtemp(); srv=subprocess.Popen([sys.executable,"start.py","--demo","--no-browser","--port","8099","--data",d])
    try:
        await asyncio.sleep(4)
        from playwright.async_api import async_playwright
        async with aiohttp.ClientSession() as cs, async_playwright() as pw:
            try:
                await cs.ws_connect("http://127.0.0.1:8099/ws", headers={"Origin":"http://evil.example"}); print("ORIGIN HIBA")
            except aiohttp.WSServerHandshakeError as e: assert e.status==403
            ws=await cs.ws_connect("http://127.0.0.1:8099/ws"); st={}; notes=[]
            async def rd():
                async for m in ws:
                    j=json.loads(m.data)
                    if j["type"]=="state": st.update(j)
                    elif j["type"]=="note": notes.append(j["text"])
            asyncio.create_task(rd())
            send=lambda c,**k: ws.send_json(dict(cmd=c,**k))
            async def until(f,t=15):
                for _ in range(int(t*20)):
                    if st and f(): return True
                    await asyncio.sleep(.05)
                return False
            async def dbg():
                async with cs.get("http://127.0.0.1:8099/api/hibajelentes") as r:
                    import zipfile,io; return json.loads(zipfile.ZipFile(io.BytesIO(await r.read())).read("naplo.json"))
            br=await pw.chromium.launch(); errs=[]
            async def page(u,w,h):
                p=await br.new_page(viewport=dict(width=w,height=h)); p.on("pageerror",lambda e:errs.append(str(e))); p.on("console",lambda m:errs.append(m.text) if m.type=="error" else None)
                await p.goto("http://127.0.0.1:8099"+u); await p.wait_for_timeout(900); return p
            cam=await page("/kamerak",1500,950)
            await cam.click("#mind"); assert await until(lambda: all(c["calibrated"] for c in st["cameras"]),40); await asyncio.sleep(1); print(notes)
            await cam.wait_for_selector("#husz[open]"); await cam.wait_for_timeout(1500); await cam.screenshot(path=SHOT+"/husz.png")
            old=[c["points"] for c in st["cameras"]]; b=await (await cam.query_selector('#husz [data-h="1"] img')).bounding_box(); import math as mm
            await cam.mouse.click(b["x"]+b["width"]*(.5+.42*mm.sin(mm.radians(72))),b["y"]+b["height"]*(.5-.42*mm.cos(mm.radians(72)))); await asyncio.sleep(3)
            assert all(np.linalg.norm(np.array(x)-c["points"])>50 for x,c in zip(old,st["cameras"])),"a tobbi kamera nem igazodott"
            await cam.wait_for_timeout(800); await cam.mouse.click(b["x"]+b["width"]*(.5-.42*mm.sin(mm.radians(72))),b["y"]+b["height"]*(.5-.42*mm.cos(mm.radians(72)))); await asyncio.sleep(3); assert all(np.linalg.norm(np.array(x)-c["points"])<8 for x,c in zip(old,st["cameras"])); print("20-as megadasa OK")
            await cam.click('#husz [data-j="1"]'); await cam.wait_for_timeout(1500); await cam.screenshot(path=SHOT+"/kamerak.png",full_page=True)
            await cam.click('[data-a="kézi"][data-i="1"]'); await cam.wait_for_timeout(800); await cam.screenshot(path=SHOT+"/kezi.png"); n=len(notes); await cam.click("#ment"); await asyncio.sleep(3); print(notes[n:]); 
            await send("new",config=dict(mode="x01",start=501,legs=2,sets=2,players=["Anna","Bence"]))
            tv=await page("/",1600,900); ip=await page("/ipad",1180,820)
            await until(lambda: st["detector"]=="ready"); await asyncio.sleep(2)
            ok=tot=0
            for v in range(4):
                cur=st["game"]["current"]
                for k in range(3):
                    r,a=[(103,0),(103,1),(50,18*k+36),][(v+k)%3]
                    if v==3: r,a=60+k*25,90*k+20
                    x,y=B.polar(float(r),float(a)); want=B.label(*B.score_at(x,y)); await send("demo_throw",x=float(x),y=float(y))
                    got=await until(lambda: len(st["game"]["visit"])==k+1,8); tot+=1
                    g=st["game"]["visit"][-1]["label"] if got else None; (None if got else open("/tmp/naplo.json","w").write(json.dumps(await dbg()))); assert got,(v,k,"nem jott dobas"); ok+=g==want; print(v,k,want,g)
                    await asyncio.sleep(.3)
                if v==3: await tv.screenshot(path=SHOT+"/tv.png"); await ip.screenshot(path=SHOT+"/ipad.png"); break
                await send("demo_takeout"); assert await until(lambda: st["game"]["current"]!=cur,10),open("/tmp/naplo.json","w").write(json.dumps(await dbg()))
                await asyncio.sleep(.6); assert not st["game"]["visit"], st["game"]["visit"]
            print(f"elo felismeres {ok}/{tot}")
            async with cs.get("http://127.0.0.1:8099/api/hibajelentes") as r:
                import zipfile,io; z=zipfile.ZipFile(io.BytesIO(await r.read())); print("hibajelentes:",len(z.namelist()),"fajl",sum(i.file_size for i in z.infolist())//1024,"KB"); assert "info.json" in z.namelist() and any("utana" in n for n in z.namelist())
                open("/tmp/hiba.zip","wb").write(await r.read())
            # javitas iPaden: a kijelzon a nyilra koppintva
            await ip.click("#f button >> nth=0"); await ip.click('#abl [data-m="3"]'); await ip.wait_for_timeout(200); await ip.screenshot(path=SHOT+"/abl.png"); await ip.click('#abl [data-n="19"]')
            assert await until(lambda: st["game"]["visit"][0]["label"]=="T19",3); assert await ip.is_visible("#kij") and not await ip.is_visible("#abl")
            # uj kor: harom nyil egymas utan a felugro ablakban, iPaden es TV-n
            await send("next"); await asyncio.sleep(.4)
            for pg,want in ((ip,["T20","5","0"]),(tv,["D16","BULL","1"])):
                await pg.click("#f button >> nth=2"); 
                for w in want:
                    n=len(st["game"]["visit"])
                    if w[0] in "DT": await pg.click(f'#abl [data-m="{2 if w[0]=="D" else 3}"]')
                    await pg.click('#abl .aszam button:text-is("%s")'%({"0":"Mellé","BULL":"Bull (50)"}.get(w,w.lstrip("DT")))); assert await until(lambda: len(st["game"]["visit"])==n+1,3); await pg.wait_for_timeout(380)
                    if pg is ip and w=="5": await pg.screenshot(path=SHOT+"/abl2.png")
                assert [x["label"] for x in st["game"]["visit"]]==want; assert not await pg.is_visible("#abl"); await send("next"); await asyncio.sleep(.4)
            await ip.click("#f button >> nth=0"); await ip.dblclick('#abl [data-n="7"]'); await asyncio.sleep(.5); assert len(st["game"]["visit"])==1; await ip.wait_for_timeout(300); await ip.click("#abl [data-z]")
            print("felugro ablak OK")
            # leallitas es folytatas
            ip.on("dialog",lambda x:asyncio.ensure_future(x.accept())); k=len(st["game"]["visit"]); await ip.click("#állj"); assert await until(lambda: st["game"]["stopped"],3)
            await ip.wait_for_timeout(300); await ip.screenshot(path=SHOT+"/allj.png"); assert not st["game"]["can_undo"] and not st["game"]["visit"]
            async with cs.get("http://127.0.0.1:8099/api/jatekosok") as r: assert all(not p["darts"] for p in (await r.json())["players"]),"a torolt meccs a statisztikaban maradt"
            await ip.click("text=Újra ugyanez"); assert await until(lambda: not st["game"]["stopped"],3); print("leallitas OK")
            # rendezes: kimaradt nyil potlasa, kihagyott kiszedes
            for dx,dy in ((80,36),(-70,75),(5,103)):
                await send("new",config=dict(mode="x01",start=501,legs=2,players=["Anna","Bence"])); await send("demo_takeout"); await asyncio.sleep(3); await send("auto",on=False); await send("demo_throw",x=0,y=-60); await asyncio.sleep(1.9); await send("demo_throw",x=dx,y=dy); await asyncio.sleep(1.9); await send("auto",on=True)
                assert not st["game"]["visit"]; await send("dart",n=20,m=1); await asyncio.sleep(.3); await ip.click("text=Frissítés"); assert await until(lambda: len(st["game"]["visit"])==2,9),(st["game"]["visit"],notes)
                print("rendezes:",[(d["label"],d["low"]) for d in st["game"]["visit"]]); assert st["game"]["visit"][1]["label"]==B.label(*B.score_at(dx,dy)); await ip.wait_for_timeout(300); await ip.screenshot(path=SHOT+"/rend.png"); await asyncio.sleep(1.3)
            await asyncio.sleep(1.6); await ip.click("text=Frissítés"); await asyncio.sleep(2); assert len(st["game"]["visit"])==2; print(notes[-1])
            cur=st["game"]["current"]; await send("auto",on=False); await send("demo_takeout"); await asyncio.sleep(3); await send("auto",on=True); assert st["game"]["current"]==cur
            await ip.click("text=Frissítés"); assert await until(lambda: st["game"]["current"]!=cur,9); await asyncio.sleep(.3); print(notes[-1]); print("rendezes OK")
            # kiszallas: felugro ablak, javitas, visszalepes, tovabb
            await send("demo_takeout"); await asyncio.sleep(3)
            await send("new",config=dict(mode="x01",start=101,legs=2,players=["Anna","Bence"])); await asyncio.sleep(.4)
            for l in ((20,3),(1,1)): await send("dart",n=l[0],m=l[1])
            await send("demo_throw",x=0,y=-166); assert await until(lambda: st["game"]["legwon"],8); await ip.wait_for_selector("#nyert[open]"); await ip.wait_for_timeout(300); await ip.screenshot(path=SHOT+"/nyert.png")
            assert await tv.is_visible("#nyert"); await send("demo_takeout"); await asyncio.sleep(3.2); assert st["game"]["legwon"],"kiszedesre tovabbment"
            await ip.click("#nyert .anyil button >> nth=2"); await ip.click('#abl [data-n="20"]'); assert await until(lambda: not st["game"]["legwon"] and st["game"]["players"][0]["score"]==20,3); await ip.wait_for_timeout(200); assert not await ip.is_visible("#nyert")
            await send("undo"); await send("dart",n=20,m=2); await ip.wait_for_selector("#nyert[open]"); await ip.click('#nyert [data-a="vissza"]'); assert await until(lambda: len(st["game"]["visit"])==2,3)
            await send("dart",n=20,m=2); await ip.click('#nyert [data-a="ok"]'); assert await until(lambda: st["game"]["players"][0]["legs"]==1 and not st["game"]["legwon"],3); await ip.wait_for_timeout(200); assert not await tv.is_visible("#nyert")
            for q in ("next",(20,3),(1,1),(20,2)): await (send(q) if q=="next" else send("dart",n=q[0],m=q[1]))
            assert await until(lambda: st["game"]["winner"]==0,3); await ip.click('#nyert [data-a="ok"]'); assert await until(lambda: st["game"]["ack"],3); await ip.wait_for_timeout(200); assert not await tv.is_visible("#nyert") and await ip.is_visible("text=Még egyszer ugyanez"); print("kiszallas ablak OK")
            # cricket kezi beirassal, visszavonas
            await send("new",config=dict(mode="cricket",legs=1,players=["Anna","Bence"])); await asyncio.sleep(.3); await ip.click("#bev")
            await ip.click('[data-m="3"]'); await ip.click('[data-n="20"]'); await ip.click('[data-n="19"]'); await asyncio.sleep(.3)
            await ip.click("#vissza"); assert await until(lambda: len(st["game"]["visit"])==1,3)
            # bullra dobas elo kamerakkal
            await send("demo_takeout"); await asyncio.sleep(3)
            await send("new",config=dict(mode="x01",start=101,legs=1,players=["Anna","Bence"],bulloff=True)); await asyncio.sleep(.5)
            await send("demo_throw",x=30,y=5); assert await until(lambda: st["game"]["bull"] and len(st["game"]["bull"]["throws"])==1,8)
            await send("demo_throw",x=-9,y=4); assert await until(lambda: st["game"]["bull"]["done"],8); assert st["game"]["bull"]["first"]==1
            await send("demo_takeout"); assert await until(lambda: not st["game"]["bull"] and st["game"]["current"]==1,10); print("bullra dobas OK")
            # meglokott kamera -> figyelmeztetes -> Kalibralas gomb az iPaden
            await asyncio.sleep(1); await ip.goto("http://127.0.0.1:8099/ipad"); await send("demo_bump",cam=1)
            assert await until(lambda: st["cameras"][1]["moved"],25),"nem vette eszre"; print("elmozdulas:",st["cameras"][1]["moved"],"mm; dobasnak nezte:",len(st["game"]["visit"]))
            await ip.wait_for_timeout(300); await ip.screenshot(path=SHOT+"/mozg.png"); await ip.click("#mozg button")
            assert await until(lambda: not st["busy"] and not any(c["moved"] for c in st["cameras"]),30); await asyncio.sleep(2)
            await send("demo_throw",x=0,y=-103); assert await until(lambda: st["game"]["visit"],8); print("kalibralas utan:",st["game"]["visit"][0]["label"]); assert st["game"]["visit"][0]["label"]=="T20"
            await send("calibrate"); await asyncio.sleep(.5); print(notes[-1])
            for b in (dict(cmd="dart",n=99,m=1),dict(cmd="xx"),dict(cmd="rotate",cam=7)): await ws.send_json(b)
            await asyncio.sleep(.5); print(notes[-3:]); print("JS hibak:",errs)
    finally: srv.terminate()
asyncio.run(main())
