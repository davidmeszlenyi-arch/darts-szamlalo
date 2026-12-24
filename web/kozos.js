"use strict";
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s).replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const SORREND=[20,1,18,4,13,6,10,15,2,17,3,19,7,16,8,11,14,9,12,5];
let ws,allapot=null,wsVar=500;
document.body.insertAdjacentHTML("beforeend",'<div id="üzenet" role="status"></div><div id="mozg" role="alert"></div><div id="kapcsolat">Nincs kapcsolat a programmal. Újrapróbálom…</div>');
let uzT;
function uzenet(t,hiba){const u=$("#üzenet");u.textContent=t;u.className=hiba?"hiba":"";u.style.display="block";clearTimeout(uzT);uzT=setTimeout(()=>u.style.display="none",hiba||t.length>90?9000:3500)}
function kuld(cmd,d={}){if(ws&&ws.readyState===1)ws.send(JSON.stringify({cmd,...d}));else uzenet("Nincs kapcsolat a programmal.",true)}
function csatlakozas(rajzol,role="",egyeb){
  ws=new WebSocket(`${location.protocol==="https:"?"wss":"ws"}://${location.host}/ws?role=${role}`);
  ws.onopen=()=>{wsVar=500;$("#kapcsolat").style.display="none"};
  ws.onmessage=e=>{const m=JSON.parse(e.data);
    if(m.type==="state"){if(allapot&&allapot.version!==m.version)return location.reload();allapot=m;keszenlet(m);mozgas(m);rajzol(m);ablakRajz()}else if(m.type==="note")uzenet(m.text,m.error);else if(egyeb)egyeb(m)};
  ws.onclose=()=>{$("#kapcsolat").style.display="block";setTimeout(()=>csatlakozas(rajzol,role,egyeb),wsVar);wsVar=Math.min(4000,wsVar*1.6)};
}
// A nyíl mezője olyan színű, mint a táblán a szektor, ahová ment.
function nyilOsztaly(d){if(!d)return"nyíl";let k;
  if(d.n===0)k="m";else if(d.n===25)k=d.m===2?"r":"g";else{const p=SORREND.indexOf(d.n)%2===0;k=d.m===1?(p?"k0":"k1"):(p?"r":"g")}
  return"nyíl "+k+(d.n===0?" szöveges":"")+(d.low?" low":"")+(d.ignored?" ig":"")}
const nyilFelirat=d=>!d?"":d.fell?"Kiesett":d.unknown?"?":d.n===0?"Mellé":d.label==="BULL"?"Bull":d.label;
const pont=(r,a)=>{a=a*Math.PI/180;return[r*Math.sin(a),-r*Math.cos(a)]};
function tablaSvg(darts=[]){
  const iv=(r0,r1,i,c)=>{const a=i*18-9,b=a+18,p=[pont(r1,a),pont(r1,b),pont(r0,b),pont(r0,a)].map(q=>q.map(v=>v.toFixed(1)).join(" "));
    return`<path fill="${c}" d="M${p[0]}A${r1} ${r1} 0 0 1 ${p[1]}L${p[2]}A${r0} ${r0} 0 0 0 ${p[3]}Z"/>`};
  let s='<circle r="222" fill="#191716"/>';
  for(let i=0;i<20;i++){const p=i%2===0;s+=iv(15.9,162,i,p?"#262322":"#ecdfc0")+iv(99,107,i,p?"#c8322b":"#1b8a56")+iv(162,170,i,p?"#c8322b":"#1b8a56");
    const[x,y]=pont(194,i*18);s+=`<text x="${x}" y="${y+9}" text-anchor="middle" fill="#ecdfc0" font-size="26" font-family="Bahnschrift,DIN Condensed,Arial Narrow,sans-serif">${SORREND[i]}</text>`}
  s+='<circle r="15.9" fill="#1b8a56"/><circle r="6.35" fill="#c8322b"/><g fill="none" stroke="#a9b5ad" stroke-width="1">'+[15.9,99,107,162,170].map(r=>`<circle r="${r}"/>`).join("")+"</g>";
  darts.forEach((d,i)=>{if(d&&d.x!=null)s+=`<circle cx="${d.x}" cy="${d.y}" r="8" fill="#f2b632" stroke="#191716" stroke-width="2.5"/>`});
  return`<svg viewBox="-225 -225 450 450" role="img" aria-label="A dobások helye a táblán">${s}</svg>`}
const ALLAPOT={off:"A kamerák nincsenek kalibrálva",ready:"Dobhatsz",measure:"Mérek…",hand:"Kiszedés…"};
// Figyelmeztetés minden képernyőn, ha egy kamera elmozdult
function mozgas(s){const e=s.cameras.map((c,i)=>c.moved?i+1:0).filter(Boolean),b=$("#mozg");b.style.display=e.length||s.busy?"flex":"none";document.body.classList.toggle("sáv",!!(e.length||s.busy));
 const h=s.busy?`<span>${esc(s.busy)}</span>`:`<span>${e.length>1?`Elmozdult kamerák: ${e.join(", ")}`:`A ${e[0]}. kamera elmozdult`}. Üres táblánál nyomd meg:</span><button onclick="kuld('calibrate')">Kalibrálás</button>`;if(b.dataset.h!==h){b.dataset.h=h;b.innerHTML=h}}
function menu(akt){document.body.insertAdjacentHTML("afterbegin",`<nav class="fő" style="padding:12px 18px 0;margin:0">${[["/ipad","Kijelző"],["/uj","Új játék"],["/jatekosok","Játékosok"],["/bajnoksag","Bajnokság"],["/kamerak","Kamerák"]].map(([u,t])=>`<a href="${u}" ${u===akt?'aria-current="page"':""}>${t}</a>`).join("")}</nav>`)}
// Minden játékos jele egy dartstoll, saját színnel és mintával.
let tollSzam=0;
function toll(nev,prof,meret=40){const p=prof||allapot?.profiles?.[nev]||{color:"#5c7d6e",pattern:"sima"},id="t"+(++tollSzam),vil="#ffffff",o=".28";
 const m={sima:"",felezett:`<rect x="20" y="0" width="20" height="40" fill="${vil}" opacity="${o}"/>`,csikos:[4,14,24,34].map(y=>`<rect y="${y}" width="40" height="5" fill="${vil}" opacity="${o}"/>`).join(""),ek:[2,14,26].map(y=>`<path d="M0 ${y+8}L20 ${y}L40 ${y+8}V${y+13}L20 ${y+5}L0 ${y+13}Z" fill="${vil}" opacity="${o}"/>`).join(""),negyed:`<path d="M20 0H40V19H20ZM0 19H20V40H0Z" fill="${vil}" opacity="${o}"/>`,keret:`<path d="M20 38L6 26V8Q6 2 12 2H28Q34 2 34 8V26Z" fill="none" stroke="${vil}" stroke-width="7" opacity="${o}"/>`}[p.pattern]||"";
 const d="M20 38L6 26V8Q6 2 12 2H28Q34 2 34 8V26Z",k=nev.trim().split(/\s+/).map(x=>[...x][0]||"").slice(0,2).join("").toUpperCase();
 return`<svg class="toll" width="${meret}" height="${meret}" viewBox="0 0 40 40" aria-hidden="true"><clipPath id="${id}"><path d="${d}"/></clipPath><g clip-path="url(#${id})"><path d="${d}" fill="${p.color}"/>${m}</g><text x="20" y="21.5" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="${k.length>1?12:15}" fill="#fff" stroke="#191716" stroke-width="2.6" paint-order="stroke">${esc(k)}</text></svg>`}
const tizedes=(v,n=1)=>v==null?"–":Number(v).toFixed(n).replace(".",",");
function formatum(g){const c=g.config,k={double:"dupla",single:"bármi",master:"dupla vagy tripla"};let t=c.mode==="x01"?`${c.start}, kiszálló: ${k[c.out]}`:g.mode_name;
 if(c.mode==="killer")t+=c.zone==="any"?", bármelyik mező ér":", csak a dupla ér";
 if(c.sets>1)t+=`. ${g.set_no}. szett (${c.sets} kell)`;if(c.legs>1||c.sets>1)t+=`. ${g.leg_no}. leg (${c.legs} kell)`;if(g.round)t+=`. Kör: ${g.round[0]} / ${g.round[1]}`;return t}
const mezo=t=>{const m=/^([DT]?)(\d+|Bull|BULL)$/.exec(t);if(!m)return"";if(/bull/i.test(m[2]))return"r";if(!m[1])return"";return SORREND.indexOf(+m[2])%2===0?"r":"g"};
function kijelzo(s,erintheto){const g=s.game,c=g.config,n=g.players.length,B=g.bull;nyertAblak(g);
 $("#fmt").textContent=B?"Bullra dobás: aki a legközelebb dob a közepéhez, az kezd":formatum(g);
 $("#st").textContent=s.auto?(s.detector==="ready"&&s.thrown>=3&&!B?"Szedd ki a nyilakat":ALLAPOT[s.detector]):"Kézi beírás";$("#baj").textContent=s.why||"";$("#baj").style.display=s.why?"block":"none";$("#st").className=s.auto?s.detector:"";
 const m=$("#m");m.className=n>3?"sok":"";m.style.setProperty("--o",n>6?4:n>4?3:2);
 m.innerHTML=g.players.map((p,i)=>{const akt=i===(g.winner??g.current),csapat=p.members.length>1,ezt=akt&&!B&&g.winner==null&&(g.hint||(g.goal?g.goal.split(" "):null));
  let nagy=p.show;if(B){const t=B.throws.find(t=>t.player===i);nagy=t?(t.x!=null?`${Math.round(t.dist)} mm`:nyilFelirat(t)):B.left.includes(i)?"–":""}
  const cimke=g.winner!=null?(akt?"Győztes":""):B&&B.done?(B.first===i?"Kezd":""):akt?(csapat?`${p.thrower} dob`:"Most dob"):"";
  return`<section class="j ${akt?"akt":""} ${p.alive?"":"ki"} ${ezt||c.mode==="cricket"||p.sub?"van":""}"><div class="név${csapat?" csap":""}">${csapat?p.members.map(x=>toll(x)).join(""):toll(p.members[0])}<span>${esc(p.name)}</span>${cimke?`<em>${esc(cimke)}</em>`:""}</div>
  <div class="pont ${String(nagy).length>3?"hossz":""}">${esc(nagy)}</div>
  <div>${ezt?`<div class="ezt"><small>${g.hint?"Kiszálló:":"Cél:"}</small>${ezt.map(t=>`<span class="${mezo(t)}">${esc(t==="BULL"?"Bull":t)}</span>`).join("")}</div>`:""}${c.mode==="cricket"&&!B?`<div class="jel">${[20,19,18,17,16,15,25].map(k=>`<span><i>${["","╱","╳","Ⓧ"][p.marks[k]]}</i>${k===25?"Bull":k}</span>`).join("")}</div>`:""}</div>
  <div class="lab">${p.sub&&!B?`<span>${esc(p.sub)}</span>`:""}${c.sets>1?`<span>Szett <b>${p.sets}</b></span>`:""}${c.legs>1||c.sets>1?`<span>Nyert leg <b>${p.legs}</b></span>`:""}${p.stat&&!B?`<span>${p.stat[0]} <b>${tizedes(p.stat[1])}</b></span>`:""}</div></section>`}).join("");
 const f=$("#f"),v=g.visit;
 if(g.winner!=null){const w=g.players[g.winner];f.className="vége";f.innerHTML=`<strong>${n>1?`${esc(w.name)} nyert!`:`Vége: ${esc(w.name)}`}</strong>${erintheto?`<div>${c.tid?'<a class="fő" href="/bajnoksag">Tovább a bajnokságra</a>':`<button class="fő" onclick="kuld('rematch')">Még egyszer ugyanez</button><a href="/uj">Új játék</a>`}</div>`:""}`;return}
 if(g.stopped){f.className="vége áll";f.innerHTML=`<strong>Nincs futó meccs</strong>${erintheto?`<div>${c.tid?'<a class="fő" href="/bajnoksag">Vissza a bajnokságra</a>':`<a class="fő" href="/uj">Új játék</a><button onclick="kuld('rematch')">Újra ugyanez</button>`}</div>`:""}`;return}
 f.className="";let j,jo="";
 if(B)j=B.done?`<strong>${B.first==null?"Holtverseny":esc(g.players[B.first].name)+" kezd"}</strong><span>Szedd ki a nyilakat</span>`:`<strong>${esc(g.players[g.current].name)}</strong><span>dob a bullra</span>`,jo="szó";
 else if(g.legwon)j=`<strong>${esc(g.players[g.leg_winner].name)} viszi a leget</strong>`,jo="szó";
 else if(g.bust)j=`<strong>Besokallt</strong><span>Szedd ki a nyilakat</span>`,jo="bust";
 else if(c.mode==="killer"||c.mode==="clock")j=`<span>Hátravan</span><strong>${3-v.length}</strong><span>nyíl</span>`;
 else j=`<span>Összesen</span><strong>${g.visit_points}</strong>`;
 const tag=erintheto?"button":"div",t3=B&&B.throws.length>3?v.slice(-3):v;
 f.innerHTML=[0,1,2].map(i=>{const d=t3[i],fel=B?(d?g.players[d.player].name:""):`${i+1}. nyíl`;return`<${tag} class="${nyilOsztaly(d)}" ${erintheto?`data-k="${d?d.i:""}"`:""}><small>${esc(fel)}</small>${nyilFelirat(d)||"&nbsp;"}</${tag}>`}).join("")+`<div id="mellék" class="${jo}">${j}</div>`}

// Felugró ablak a kijelzőn: egy nyíl mezőjére koppintva beírható vagy javítható az értéke.
let abl=null;
function ablakNyit(k){let d=$("#abl");if(!d){document.body.insertAdjacentHTML("beforeend",`<dialog id="abl"><div class="afej"><h2></h2><button data-z="1">Bezárás</button></div><div class="anyil"></div><div class="aszor">${[["Szimpla",1],["Dupla",2],["Tripla",3]].map(([t,m])=>`<button data-m="${m}">${t}</button>`).join("")}</div><div class="aszam">${Array.from({length:20},(_,i)=>`<button data-n="${i+1}">${i+1}</button>`).join("")}<button data-n="25" data-f="1">25</button><button class="sz2" data-n="25" data-f="2">Bull (50)</button><button class="sz2" data-n="0" data-f="0">Mellé</button></div></dialog>`);
  d=$("#abl");d.addEventListener("close",()=>{abl=null;nyertAblak(allapot.game)});d.onclick=e=>{const b=e.target.closest("button");if(!b){if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close()}return}
   if(!abl)return;if(b.dataset.z)return d.close();if(b.dataset.m){abl.m=abl.m===+b.dataset.m?1:+b.dataset.m;return ablakRajz()}
   if(b.dataset.i!=null){abl.i=b.dataset.i===""?null:+b.dataset.i;return ablakRajz()}
   if(b.dataset.n==null||Date.now()-(abl.var||0)<350)return;const n=+b.dataset.n,m=b.dataset.f!=null?+b.dataset.f:abl.m;
   if(abl.i!=null){kuld("correct",{i:abl.i,n,m});return d.close()}
   abl.var=Date.now();abl.m=1;kuld("dart",{n,m})}}
 abl={i:k===""||k==null?null:+k,m:1};if(!d.open)d.showModal();ablakRajz()}
function ablakRajz(){if(!abl)return;const d=$("#abl"),g=allapot.game,B=g.bull,v=g.visit;
 const tele=g.winner!=null||g.stopped||(B?B.done:v.length>=3||g.bust||g.legwon);
 if(abl.i==null&&tele)return d.close();
 const k=abl.i!=null?v.findIndex(x=>x.i===abl.i):v.length;if(abl.i!=null&&k<0)return d.close();
 $("h2",d).textContent=B?(abl.i!=null?`${g.players[v[k].player].name} bullra dobása: mi a helyes?`:`${g.players[g.current].name} dob a bullra`):`${g.players[g.current].name}, ${k+1}. nyíl: ${abl.i!=null?"mi a helyes?":"mennyit dobott?"}`;
 $(".anyil",d).innerHTML=B?"":[0,1,2].map(j=>`<button class="${nyilOsztaly(v[j])} ${j===k?"kij":""}" data-i="${v[j]?v[j].i:""}" ${j>v.length?"disabled":""} aria-label="${j+1}. nyíl">${nyilFelirat(v[j])||`${j+1}.`}</button>`).join("");
 $$(".aszor button",d).forEach(b=>b.setAttribute("aria-pressed",+b.dataset.m===abl.m))}
document.addEventListener("click",e=>{const b=e.target.closest("#f [data-k]");if(b)ablakNyit(b.dataset.k)});

// Készenlét: a program fut, de a kamerák ki vannak kapcsolva. Innen indítható iPadről is.
function keszenlet(m){let d=$("#alszik");if(m.active){if(d)d.remove();return}if(d)return;
 document.body.insertAdjacentHTML("beforeend",'<div id="alszik"><img src="/ikon.png" alt="" width="180" height="180"><button class="fő">Darts indítása</button><p>A gép készenlétben van, a kamerák kikapcsolva.</p></div>');
 $("#alszik button").onclick=e=>{e.target.disabled=true;e.target.textContent="Indul…";kuld("wake");setTimeout(()=>{if(e.target.isConnected){e.target.disabled=false;e.target.textContent="Darts indítása"}},8000)}}

function leallit(){const g=allapot.game;if(g.winner!=null||g.stopped)return;if(confirm("Félbeszakítod és törlöd a futó meccset? A dobásai a statisztikából is kimaradnak, és nem lehet visszahozni."))kuld("stop")}
let rendT=0;function rendez(){if(Date.now()-rendT<1500)return;rendT=Date.now();uzenet("Frissítés… Ne nyúlj a táblához.");kuld("resync")}

// Kiszállás: megerősítő ablak, ahonnan a rosszul érzékelt dobás javítható vagy visszavonható.
function nyertAblak(g){let d=$("#nyert");const kell=g.legwon&&!g.stopped&&!(g.winner!=null&&g.ack)&&!abl;
 if(!kell){if(d&&d.open)d.close();return}
 if(!d){document.body.insertAdjacentHTML("beforeend",'<dialog id="nyert"></dialog>');d=$("#nyert");d.addEventListener("cancel",e=>e.preventDefault());
  d.onclick=e=>{const b=e.target.closest("button");if(!b)return;const a=b.dataset.a;if(a==="ok")kuld(allapot.game.winner!=null?"ack":"next");else if(a==="vissza")kuld("undo");else if(b.dataset.i)ablakNyit(b.dataset.i)}}
 const p=g.players[g.leg_winner],v=g.visit.filter(x=>!x.ignored),x01=g.config.mode==="x01",vege=g.winner!=null,csapat=p.members.length>1;
 const h=`<div class="ny-toll">${p.members.map(m=>toll(m,null,84)).join("")}</div><h2>${esc(p.name)} ${vege&&g.players.length>1?"megnyerte a meccset!":x01?"kiszállt!":"viszi a leget!"}</h2>
 ${x01?`<p>${csapat?esc(p.thrower)+" dobta. ":""}Kiszálló: <b>${v.reduce((s,q)=>s+q.n*q.m,0)}</b></p>`:""}<div class="anyil">${v.map((q,i)=>`<button class="${nyilOsztaly(q)}" data-i="${q.i}" aria-label="${i+1}. nyíl javítása">${nyilFelirat(q)}</button>`).join("")}</div>
 <button class="fő nagy" data-a="ok">${vege?"Rendben, vége":"Rendben, következő leg"}</button><p class="kis">Rosszul érzékelte? Koppints a hibás nyílra, és add meg a helyeset.</p><button data-a="vissza">Vissza: az utolsó nyíl törlése</button>`;
 if(d.dataset.h!==h){d.dataset.h=h;d.innerHTML=h}if(!d.open)d.showModal()}
