"""The phone page: anyone on the Wi-Fi can run the party, the setup tab needs the PIN.

    http://lightceiling.local:8080/

Party tab: the same eight buttons as MPK Bank B, plus a brightness slider. Strobe and Blackout
are hold buttons; the phone repeats the hold every 0.4 s and the server lets go after HOLD_S
without one, so a phone that locks or walks out of Wi-Fi range mid-hold can't leave the room
strobing or dark.

Setup tab (PIN from the Potato screen): fixtures with name, type, address and group; add (next
free address filled in), edit, delete, identify (flashes that fixture white), and a map of the
512 channels. Every change saves to dmx.json at once; an overlap or bad value is refused with a
message saying which fixtures collide, and nothing changes.

Python standard library only, so nothing new to install on the Potato.
"""
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config as patch
from . import profiles

HOLD_S = 1.2
MAX_BODY = 64 * 1024


class _Holds:
    """Strobe/Blackout held from phones: each expires unless renewed."""

    def __init__(self, room):
        self.room = room
        self.until = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="web-holds").start()

    def set(self, what, down):
        with self.lock:
            if down:
                self.until[what] = time.monotonic() + HOLD_S
            else:
                self.until.pop(what, None)
        self.room.hold(what, down, source="phone")

    def _run(self):
        while not self.stop.wait(0.2):
            now = time.monotonic()
            with self.lock:
                expired = [w for w, t in self.until.items() if t < now]
                for w in expired:
                    del self.until[w]
            for w in expired:
                self.room.hold(w, False, source="phone")


def _public_state(room):
    snap = room.snapshot()
    snap.pop("pin", None)                       # the PIN is on the Potato screen, not the Wi-Fi
    snap["pads"] = [dict(label=l, state=st, kind=k) for l, st, k in room.pad_states()]
    return snap


def _setup_state(room):
    config = room.patch()
    config.pop("pin", None)
    used = []
    for i, f in enumerate(config["fixtures"]):
        lo, hi = patch.footprint(f)
        used.append(dict(index=i, first=lo, last=hi))
    return dict(patch=config, used=used,
                profiles=[dict(id=pid, name=p["name"], group=p["group"], channels=len(p["channels"]),
                               notes=p.get("notes", ""))
                          for pid, p in sorted(profiles.all_profiles().items())],
                profile_errors=profiles.errors())


def make_handler(room, holds):
    class Handler(BaseHTTPRequestHandler):
        server_version = "LightCeiling"

        def log_message(self, *args):          # quiet: the panel log is for lifecycle lines
            pass

        def _send(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("Request too large")
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw or b"{}")
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            return data

        def _pin_ok(self):
            given = self.headers.get("X-Pin", "")
            return hmac.compare_digest(given.encode(), room.patch()["pin"].encode())

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif self.path == "/api/state":
                self._send(200, _public_state(room))
            elif self.path == "/api/setup":
                if not self._pin_ok():
                    self._send(403, {"error": "Wrong PIN. It is on the panel screen, bottom left."})
                else:
                    self._send(200, _setup_state(room))
            else:
                self._send(404, {"error": "Not found"})

        def do_POST(self):
            try:
                data = self._body()
                if self.path == "/api/party":
                    self._party(data)
                    self._send(200, _public_state(room))
                    return
                if not self.path.startswith("/api/setup"):
                    self._send(404, {"error": "Not found"})
                    return
                if not self._pin_ok():
                    self._send(403, {"error": "Wrong PIN. It is on the panel screen, bottom left."})
                    return
                if self.path == "/api/setup/fixtures":
                    fixtures = data.get("fixtures")
                    if not isinstance(fixtures, list):
                        raise ValueError("fixtures must be a list")
                    room.save_patch(fixtures)
                elif self.path == "/api/setup/identify":
                    room.identify(int(data.get("index", -1)))
                elif self.path == "/api/setup/next":
                    profile = str(data.get("profile", ""))
                    profiles.get(profile)
                    self._send(200, {"address": patch.next_free_address(room.patch(), profile)})
                    return
                else:
                    self._send(404, {"error": "Not found"})
                    return
                self._send(200, _setup_state(room))
            except (ValueError, KeyError, TypeError) as exc:
                message = exc.args[0] if exc.args and isinstance(exc.args[0], str) else str(exc)
                self._send(400, {"error": message})

        def _party(self, data):
            action = data.get("action")
            value = data.get("value")
            if action == "look":
                if value not in ("chill", "groove", "party", "hype"):
                    raise ValueError("Unknown look")
                room.set_look(value)
            elif action == "auto":
                room.set_auto(bool(value))
            elif action == "chase":
                room.set_chase(bool(value))
            elif action == "theme":
                room.set_theme(str(value))
            elif action == "brightness":
                room.set_brightness(float(value))
            elif action in ("strobe", "blackout"):
                holds.set(action, bool(value))
            elif action == "pad":
                index = int(value)
                if not 0 <= index < 8:
                    raise ValueError("Pad 1-8")
                if index == 5:
                    holds.set("strobe", True)
                elif index == 6:
                    holds.set("blackout", True)
                else:
                    room.pad(index, True)
                    room.pad(index, False)
            else:
                raise ValueError("Unknown action")

    return Handler


class WebServer:
    def __init__(self, room, port, host="0.0.0.0"):
        self.holds = _Holds(room)
        self.httpd = ThreadingHTTPServer((host, port), make_handler(room, self.holds))
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True, name="web")
        self.thread.start()

    def shutdown(self):
        self.holds.stop.set()
        self.httpd.shutdown()
        self.httpd.server_close()


def serve(room, port=8080, host="0.0.0.0"):
    return WebServer(room, port, host)


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>Room lights</title>
<style>
:root{--bg:#161413;--cell:#232120;--ink:#F8F4F4;--dim:#9B9797;--green:#78DC8C;--red:#FF563C;--amber:#FFB042;--bad:#F06464}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--ink);font:600 16px system-ui,sans-serif;user-select:none;-webkit-user-select:none}
header{display:flex;gap:4px;padding:8px}
header button{flex:1;padding:12px;border:0;background:var(--cell);color:var(--dim);font:800 15px system-ui;letter-spacing:.1em}
header button.on{background:var(--green);color:var(--bg)}
main{padding:0 8px 24px}
#look{font:800 40px system-ui;margin:8px 0 2px}
#status{color:var(--dim);font-size:13px;letter-spacing:.06em;margin-bottom:10px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.pad{height:84px;border:2px solid #33302E;background:var(--cell);color:var(--ink);font:800 22px system-ui;text-align:left;padding:10px;position:relative}
.pad small{position:absolute;left:10px;bottom:8px;font:700 12px system-ui;letter-spacing:.08em;opacity:.7}
.pad.on{background:var(--green);border-color:var(--green);color:var(--bg)}
.pad.hold{border-color:var(--amber);color:var(--amber)}
.pad.held{background:var(--amber);color:var(--bg)}
label{display:block;margin:16px 0 6px;color:var(--dim);font-size:13px;letter-spacing:.1em}
input[type=range]{width:100%;height:44px;accent-color:var(--green)}
.err{color:var(--bad);margin:8px 0;min-height:1em}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{padding:6px 4px;border-bottom:1px solid #2A2725;text-align:left}
input,select{background:var(--cell);color:var(--ink);border:1px solid #37332F;padding:8px;font:600 15px system-ui;width:100%}
.btn{background:var(--cell);color:var(--ink);border:1px solid #37332F;padding:10px 12px;font:700 14px system-ui}
.btn.go{background:var(--green);color:var(--bg);border:0}
.btn.bad{color:var(--bad)}
#map{display:grid;grid-template-columns:repeat(32,1fr);gap:1px;margin-top:8px}
#map div{height:10px;background:#2A2725}
#map div.u{background:var(--green)}#map div.x{background:var(--bad)}
.row{display:flex;gap:6px;align-items:center;margin:6px 0}
</style></head><body>
<header><button id="tParty" class="on">PARTY</button><button id="tSetup">SETUP</button></header>
<main>
<section id="party">
  <div id="look">…</div><div id="status"></div>
  <div class="grid" id="pads"></div>
  <label>BRIGHTNESS</label><input id="bright" type="range" min="0" max="100" step="1">
  <label>COLOURS</label><div class="grid" id="themes"></div>
</section>
<section id="setup" hidden>
  <div id="pinbox"><label>SETUP PIN (ON THE PANEL SCREEN)</label>
    <div class="row"><input id="pin" inputmode="numeric" maxlength="4"><button class="btn go" id="pinGo">OPEN</button></div></div>
  <div id="setupBody" hidden>
    <div class="err" id="serr"></div>
    <table><thead><tr><th>Name</th><th>Type</th><th>DMX</th><th>On</th><th></th></tr></thead><tbody id="fx"></tbody></table>
    <label>ADD A FIXTURE</label>
    <div class="row"><select id="newType"></select></div>
    <div class="row"><input id="newName" placeholder="Name"><input id="newAddr" type="number" min="1" max="512" placeholder="Address"><button class="btn go" id="add">ADD</button></div>
    <label>CHANNEL MAP (1-512)</label><div id="map"></div>
  </div>
</section>
</main>
<script>
const $=id=>document.getElementById(id);
let pin=localStorage.getItem('pin')||'', setup=null, dragging=false, holdTimer=null;
const ORDER=[4,5,6,7,0,1,2,3];   // MPK layout: 5-8 on top, 1-4 below
async function api(path,body,useSetup){
  const h={'Content-Type':'application/json'}; if(useSetup)h['X-Pin']=pin;
  const r=await fetch(path,body===undefined?{headers:h}:{method:'POST',headers:h,body:JSON.stringify(body)});
  const j=await r.json(); if(!r.ok)throw new Error(j.error||r.status); return j;
}
function party(action,value){return api('/api/party',{action,value}).then(draw).catch(()=>{})}
function draw(s){
  $('look').textContent=s.look_name.toUpperCase()+(s.auto?' · AUTO':'');
  $('status').textContent=(s.blackout?'BLACKOUT · ':'')+(s.strobe?'STROBE · ':'')+(s.connected?'DMX LIVE':(s.backend==='preview'?'PREVIEW':'DMX ADAPTER NOT FOUND'))+(s.cues?' · MUSIC':' · NO CEILING CUES');
  const pads=$('pads');
  if(!pads.children.length){
    ORDER.forEach(i=>{const b=document.createElement('button');b.className='pad';b.dataset.i=i;pads.appendChild(b);
      const hold=(i===5||i===6), what=i===5?'strobe':'blackout';
      if(hold){
        const down=e=>{e.preventDefault();party(what,true);clearInterval(holdTimer);holdTimer=setInterval(()=>party(what,true),400)};
        const up=e=>{e.preventDefault();clearInterval(holdTimer);party(what,false)};
        b.addEventListener('pointerdown',down);['pointerup','pointercancel','pointerleave'].forEach(n=>b.addEventListener(n,up));
      } else b.addEventListener('click',()=>party('pad',i));
    });
  }
  [...pads.children].forEach(b=>{const p=s.pads[b.dataset.i];
    b.innerHTML=p.label+(p.state?'<small>'+p.state+'</small>':'');
    b.className='pad'+(p.kind==='on'?' on':p.kind==='selected'?' held':p.kind==='reserved'?' hold':'')});
  if(!dragging)$('bright').value=Math.round(s.brightness*100);
  const names={ceiling:'Follow ceiling',christmas:'Christmas'};
  $('themes').innerHTML=s.themes.map(t=>`<button class="pad${t===s.theme?' on':''}" data-t="${t}" style="height:56px">${names[t]||t}</button>`).join('');
  $('themes').querySelectorAll('[data-t]').forEach(b=>b.onclick=()=>party('theme',b.dataset.t));
}
$('bright').addEventListener('input',e=>{dragging=true;party('brightness',e.target.value/100)});
$('bright').addEventListener('change',()=>{dragging=false});
setInterval(()=>api('/api/state').then(draw).catch(()=>{}),700); api('/api/state').then(draw);
// tabs
$('tParty').onclick=()=>{$('party').hidden=false;$('setup').hidden=true;$('tParty').className='on';$('tSetup').className=''};
$('tSetup').onclick=()=>{$('party').hidden=true;$('setup').hidden=false;$('tSetup').className='on';$('tParty').className='';if(pin)openSetup()};
$('pinGo').onclick=()=>{pin=$('pin').value.trim();openSetup()};
async function openSetup(){
  try{setup=await api('/api/setup',undefined,true);localStorage.setItem('pin',pin);$('pinbox').hidden=true;$('setupBody').hidden=false;$('serr').textContent='';drawSetup()}
  catch(e){$('pinbox').hidden=false;$('setupBody').hidden=true;$('serr').textContent='';alertPin(e.message)}
}
function alertPin(m){let el=$('pinErr');if(!el){el=document.createElement('div');el.id='pinErr';el.className='err';$('pinbox').appendChild(el)}el.textContent=m}
function esc(t){return String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function drawSetup(){
  const fx=setup.patch.fixtures, types=setup.profiles;
  const opts=sel=>types.map(t=>`<option value="${t.id}"${t.id===sel?' selected':''}>${esc(t.name)}</option>`).join('');
  $('fx').innerHTML=fx.map((f,i)=>`<tr><td><input data-i="${i}" data-k="name" value="${esc(f.name)}"></td>
    <td><select data-i="${i}" data-k="profile">${opts(f.profile)}</select></td>
    <td><input data-i="${i}" data-k="address" type="number" min="1" max="512" value="${f.address}" style="width:72px"></td>
    <td><input data-i="${i}" data-k="enabled" type="checkbox"${f.enabled?' checked':''} style="width:auto"></td>
    <td><button class="btn" data-id="${i}">FIND</button> <button class="btn bad" data-del="${i}">✕</button></td></tr>`).join('');
  $('fx').querySelectorAll('[data-k]').forEach(el=>el.addEventListener('change',()=>{
    const list=JSON.parse(JSON.stringify(fx)), f=list[el.dataset.i], k=el.dataset.k;
    if(k==='enabled')f.enabled=el.checked; else if(k==='address')f.address=parseInt(el.value,10);
    else if(k==='profile'){f.profile=el.value;f.group=types.find(t=>t.id===el.value).group;
      for(const key of ['pan_range','tilt_range','pan_invert','tilt_invert'])delete f[key];}
    else f[k]=el.value;
    save(list)}));
  $('fx').querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>api('/api/setup/identify',{index:+b.dataset.id},true).catch(e=>$('serr').textContent=e.message));
  $('fx').querySelectorAll('[data-del]').forEach(b=>b.onclick=()=>{const f=fx[b.dataset.del];
    if(confirm('Remove '+f.name+'?')){const list=fx.filter((_,i)=>i!=b.dataset.del);save(list)}});
  $('newType').innerHTML=opts($('newType').value||types[0].id);
  suggest();
  const map=$('map');map.innerHTML='';const count=new Array(513).fill(0);
  setup.used.forEach(u=>{for(let c=u.first;c<=Math.min(512,u.last);c++)count[c]++});
  for(let c=1;c<=512;c++){const d=document.createElement('div');if(count[c])d.className=count[c]>1?'x':'u';d.title=c;map.appendChild(d)}
}
async function save(list){
  try{setup=await api('/api/setup/fixtures',{fixtures:list},true);$('serr').textContent='Saved.'}
  catch(e){$('serr').textContent=e.message}
  drawSetup();
}
async function suggest(){
  try{const r=await api('/api/setup/next',{profile:$('newType').value},true);$('newAddr').value=r.address}
  catch(e){$('newAddr').value='';$('serr').textContent=e.message}
}
$('newType').onchange=suggest;
$('add').onclick=()=>{const t=setup.profiles.find(p=>p.id===$('newType').value);
  const name=$('newName').value.trim()||(t.name.split(' (')[0]+' '+(setup.patch.fixtures.length+1));
  const list=setup.patch.fixtures.concat([{name,profile:t.id,address:parseInt($('newAddr').value,10),group:t.group,enabled:true}]);
  $('newName').value='';save(list)};
</script></body></html>
"""
