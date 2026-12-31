#!/usr/bin/env python3
"""review.py <edl.json> <film.mp4> <out.html> [--stage "Rough cut"] — one self-contained page laid out like a video editor,
for Joe to watch inside Claude Code: viewer, inspector (the reason for each cut, clip field "why"), transport, and a
timeline with a titles track, the video track with thumbnails, the audio waveform and a sound-effects track."""
import base64, html, json, os, subprocess, sys, tempfile

def ff(args):
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, check=True)

def b64(p):
    return base64.b64encode(open(p, "rb").read()).decode()

def main():
    edl = json.load(open(sys.argv[1])); film, out = sys.argv[2], sys.argv[3]
    stage = sys.argv[sys.argv.index("--stage") + 1] if "--stage" in sys.argv else "Edit"
    tmp = tempfile.mkdtemp(prefix="joe-review-")
    proxy = os.path.join(tmp, "p.mp4")
    ff(["-i", film, "-vf", "scale=-2:540", "-c:v", "libx264", "-preset", "fast", "-crf", "27", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", proxy])
    cuts, t = [], 0.0
    for i, c in enumerate(edl["clips"]):
        if "src" in c:
            d = (c["out"] - c["in"]) / float(c.get("speed", 1))
            kind = c.get("look", edl.get("look", "club")); label = os.path.basename(c["src"])
            src = "%.2f–%.2fs" % (c["in"], c["out"])
        else:
            d = c.get("black", c.get("bars")); kind = "gap"; label = "black" if "black" in c else "colour bars"; src = ""
        th = os.path.join(tmp, "%03d.jpg" % i)
        ff(["-ss", "%.3f" % (t + d / 2), "-i", film, "-frames:v", "1", "-vf", "scale=-2:120", "-q:v", "6", th])
        cuts.append({"n": i + 1, "t": round(t, 3), "d": round(d, 3), "kind": kind, "label": label, "src": src,
                     "fx": c.get("fx") or "", "speed": c.get("speed", 1), "why": c.get("why", ""), "img": b64(th)})
        t += d
    def dur(path):
        pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                            capture_output=True, text=True)
        return float(pr.stdout.strip() or 0.5)
    titles = [{"t": x["start"], "d": x["end"] - x["start"], "txt": x["text"]} for x in edl.get("titles", [])]
    same = {}
    for x in titles:
        same.setdefault((x["t"], x["d"]), []).append(x["txt"])
    titles = [{"t": k[0], "d": k[1], "txt": " · ".join(v)} for k, v in sorted(same.items())]
    sfx = [{"t": x["at"], "d": dur(x["src"]), "txt": os.path.splitext(os.path.basename(x["src"]))[0]} for x in edl.get("sfx", [])]
    wave = os.path.join(tmp, "w.png")
    ff(["-i", film, "-filter_complex", "aformat=channel_layouts=mono,showwavespic=s=2400x96:colors=0x58b0a6", "-frames:v", "1", wave])
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate,width,height",
                         "-of", "csv=p=0", film], capture_output=True, text=True).stdout.strip().split(",")
    n, dd = pr[2].split("/")
    data = json.dumps({"cuts": cuts, "titles": titles, "sfx": sfx, "total": round(t, 3), "fps": round(float(n) / float(dd)),
                       "res": pr[0] + "x" + pr[1], "wave": b64(wave)})
    name = html.escape(os.path.splitext(os.path.basename(edl["out"]))[0])
    page = PAGE.replace("__NAME__", name).replace("__STAGE__", html.escape(stage)).replace("__DATA__", data).replace("__VIDEO__", b64(proxy))
    open(out, "w").write(page)
    print(out, "%.1f MB" % (os.path.getsize(out) / 1e6), len(cuts), "cuts")

PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__ — __STAGE__</title><style>
:root{--bg:#131416;--panel:#1b1d21;--panel2:#22252a;--line:#2e3138;--ink:#e6e7ea;--dim:#8a909b;--club:#c9486c;--room:#3d9d96;--street:#c99a3e;--none:#6b7280;--gap:#3a3d44;--title:#8a6fd1;--sfx:#4f9a58;--accent:#f2a03d}
*{box-sizing:border-box}html,body{height:100%}body{margin:0;background:var(--bg);color:var(--ink);font:12px/1.4 ui-sans-serif,system-ui,sans-serif;display:grid;grid-template-rows:34px minmax(0,1fr) 42px 236px;overflow:hidden;user-select:none}
header{display:flex;align-items:center;gap:12px;padding:0 12px;background:var(--panel);border-bottom:1px solid var(--line)}header b{font-size:13px}header span{color:var(--dim)}.stage{margin-left:auto;background:var(--panel2);border:1px solid var(--line);padding:2px 10px;border-radius:99px;color:var(--ink)}
.top{display:grid;grid-template-columns:minmax(0,1fr) 270px;min-height:0}
.viewer{background:#000;display:flex;align-items:center;justify-content:center;min-height:0;min-width:0}video{max-width:100%;max-height:100%;display:block}
.insp{background:var(--panel);border-left:1px solid var(--line);padding:12px;overflow:auto}.insp h2{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--dim);margin:0 0 10px}
.insp .big{font-size:15px;font-weight:600;margin-bottom:8px}.kv{display:grid;grid-template-columns:70px 1fr;gap:4px 8px;margin-bottom:12px}.kv span:nth-child(odd){color:var(--dim)}
.note{background:var(--panel2);border:1px solid var(--line);border-radius:6px;padding:9px;font-size:13px;line-height:1.45;user-select:text}.chip{display:inline-block;padding:0 7px;border-radius:99px;color:#111;font-weight:600}
.bar{display:flex;align-items:center;gap:6px;padding:0 12px;background:var(--panel);border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
button{background:var(--panel2);color:var(--ink);border:1px solid var(--line);border-radius:5px;height:26px;min-width:32px;font-size:13px;cursor:pointer}button:hover{border-color:var(--dim)}button:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.tc{font:600 15px ui-monospace,Menlo,monospace;letter-spacing:.03em;margin:0 10px;font-variant-numeric:tabular-nums}.tc small{color:var(--dim);font-weight:400}.sp{flex:1}.bar label{color:var(--dim)}input[type=range]{width:120px;accent-color:var(--accent)}
.tl{display:grid;grid-template-columns:54px minmax(0,1fr);min-height:0;background:var(--bg)}
.heads{border-right:1px solid var(--line);background:var(--panel)}.heads div{display:flex;align-items:center;justify-content:center;color:var(--dim);font-weight:600;border-bottom:1px solid var(--line)}
.scroll{overflow-x:auto;overflow-y:hidden;position:relative}.inner{position:relative;height:100%;min-width:100%;cursor:pointer}
.ruler,.heads .r{height:22px}.t2,.heads .a2{height:30px}.t1{height:30px}.heads .v2{height:30px}.v1,.heads .hv1{height:76px}.a1,.heads .ha1{height:56px}
.ruler{position:relative;border-bottom:1px solid var(--line);background:var(--panel)}.tick{position:absolute;top:0;bottom:0;border-left:1px solid var(--line);padding-left:3px;color:var(--dim);font-size:10px;line-height:22px;font-variant-numeric:tabular-nums}
.track{position:relative;border-bottom:1px solid var(--line)}.clip{position:absolute;top:3px;bottom:3px;border-radius:4px;overflow:hidden;border:1px solid rgba(0,0,0,.5)}
.v1 .clip{background-size:auto 100%;background-repeat:repeat-x}.v1 .clip i{position:absolute;left:0;right:0;bottom:0;height:5px}.v1 .clip.on{outline:2px solid #fff;outline-offset:-2px;z-index:2}
.v1 .clip em{position:absolute;left:3px;top:2px;font-style:normal;font-size:10px;font-weight:700;background:rgba(0,0,0,.6);padding:0 4px;border-radius:3px}
.tx{background:var(--title);color:#fff;padding:0 6px;line-height:22px;white-space:nowrap;font-weight:600}.fx{background:var(--sfx);color:#fff;padding:0 5px;line-height:22px;white-space:nowrap;font-weight:600;min-width:14px}
.a1{background-size:100% 100%;background-repeat:no-repeat;background-color:#182422}
.ph{position:absolute;top:0;bottom:0;width:0;border-left:2px solid var(--accent);z-index:5;pointer-events:none}.ph:before{content:"";position:absolute;left:-7px;top:0;border:6px solid transparent;border-top:9px solid var(--accent)}
.legend{display:flex;gap:10px;color:var(--dim)}.sw{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:4px}
@media(max-width:720px){.top{grid-template-columns:1fr}.insp{display:none}}</style></head><body>
<header><b>__NAME__</b><span id="meta"></span><span class="legend" id="lg"></span><span class="stage">__STAGE__</span></header>
<div class="top"><div class="viewer"><video id="v" playsinline preload="auto" src="data:video/mp4;base64,__VIDEO__"></video></div>
<aside class="insp"><h2>Inspector</h2><div class="big" id="it">—</div><div class="kv" id="kv"></div><h2>Why this cut</h2><div class="note" id="why"></div></aside></div>
<div class="bar"><button id="prev" title="Previous cut (←)" aria-label="Previous cut">⏮</button><button id="play" title="Play / pause (Space)" aria-label="Play or pause">▶</button><button id="next" title="Next cut (→)" aria-label="Next cut">⏭</button>
<span class="tc"><span id="tc">00:00:00:00</span> <small id="dur"></small></span><span class="sp"></span><label for="z">Zoom</label><input id="z" type="range" min="1" max="8" step="0.25" value="1"></div>
<div class="tl"><div class="heads"><div class="r"></div><div class="v2">V2</div><div class="hv1">V1</div><div class="ha1">A1</div><div class="a2">A2</div></div>
<div class="scroll" id="sc"><div class="inner" id="in"><div class="ruler" id="ru"></div><div class="track t1" id="t1"></div><div class="track v1" id="v1"></div><div class="track a1" id="a1"></div><div class="track t2" id="a2"></div><div class="ph" id="ph"></div></div></div></div>
<script>
const D=__DATA__,$=i=>document.getElementById(i),v=$('v'),inner=$('in'),sc=$('sc');
const col=k=>getComputedStyle(document.documentElement).getPropertyValue('--'+k).trim()||'#888',pc=t=>(t/D.total*100)+'%';
const tc=t=>{const f=Math.floor(t*D.fps+1e-6),p=n=>String(n).padStart(2,'0');return p(Math.floor(f/D.fps/3600))+':'+p(Math.floor(f/D.fps/60)%60)+':'+p(Math.floor(f/D.fps)%60)+':'+p(f%D.fps)};
$('meta').textContent=D.res+' · '+D.fps+' fps · '+D.cuts.length+' cuts · avg shot '+(D.total/D.cuts.length).toFixed(2)+'s';$('dur').textContent='/ '+tc(D.total);
$('lg').innerHTML=[...new Set(D.cuts.map(c=>c.kind))].map(k=>'<span><span class="sw" style="background:'+col(k)+'"></span>'+k+'</span>').join('');
const step=D.total>90?10:D.total>40?5:2;for(let s=0;s<D.total;s+=step){const e=document.createElement('div');e.className='tick';e.style.left=pc(s);e.textContent=tc(s).slice(3,8);$('ru').appendChild(e)}
const add=(tr,cls,t,d,txt)=>{const e=document.createElement('div');e.className='clip '+cls;e.style.left=pc(t);e.style.width=pc(d);if(txt){e.textContent=txt;e.title=txt}$(tr).appendChild(e);return e};
D.cuts.forEach(c=>{const e=add('v1','',c.t,c.d);e.style.backgroundImage='url(data:image/jpeg;base64,'+c.img+')';e.title='Cut '+c.n+' · '+c.d.toFixed(2)+'s · '+c.kind;e.innerHTML='<em>'+c.n+'</em><i style="background:'+col(c.kind)+'"></i>'});
D.titles.forEach(x=>add('t1','tx',x.t,x.d,'T  '+x.txt));D.sfx.forEach(x=>add('a2','fx',x.t,x.d,'♪ '+x.txt));$('a1').style.backgroundImage='url(data:image/png;base64,'+D.wave+')';
const at=t=>{let i=D.cuts.findIndex(c=>t>=c.t&&t<c.t+c.d);return i<0?D.cuts.length-1:i};
const go=t=>{v.currentTime=Math.max(0,Math.min(D.total-0.02,t))};
$('play').onclick=()=>v.paused?v.play():v.pause();v.onplay=()=>$('play').textContent='⏸';v.onpause=()=>$('play').textContent='▶';v.onclick=$('play').onclick;
$('next').onclick=()=>{const i=at(v.currentTime);go(i+1<D.cuts.length?D.cuts[i+1].t+0.001:D.total)};
$('prev').onclick=()=>{const i=at(v.currentTime),c=D.cuts[i];go(v.currentTime-c.t>0.3||i===0?c.t+0.001:D.cuts[i-1].t+0.001)};
let drag=false;const scrub=e=>{const r=inner.getBoundingClientRect();go((e.clientX-r.left)/r.width*D.total)};
inner.onpointerdown=e=>{drag=true;inner.setPointerCapture(e.pointerId);scrub(e)};inner.onpointermove=e=>drag&&scrub(e);inner.onpointerup=()=>drag=false;
$('z').oninput=e=>{inner.style.width=(e.target.value*100)+'%'};
document.onkeydown=e=>{if(e.target.tagName==='INPUT')return;if(e.code==='Space'){e.preventDefault();$('play').onclick()}else if(e.code==='ArrowRight')$('next').onclick();else if(e.code==='ArrowLeft')$('prev').onclick()};
let cur=-1;(function tick(){const t=v.currentTime;$('ph').style.left=pc(Math.min(t,D.total));$('tc').textContent=tc(t);
 if(!v.paused&&!drag){const x=t/D.total*inner.scrollWidth;if(x<sc.scrollLeft||x>sc.scrollLeft+sc.clientWidth-40)sc.scrollLeft=x-60}
 const i=at(t);if(i!==cur){cur=i;[...$('v1').children].forEach((b,j)=>b.classList.toggle('on',j===i));const c=D.cuts[i];$('it').textContent='Cut '+c.n+' of '+D.cuts.length;
 const rows=[['Source',c.label],['Used',c.src||'—'],['Length',c.d.toFixed(2)+'s'],['Starts',tc(c.t)],['Look',''],['Effect',c.fx||'none'],['Speed',Math.round(c.speed*100)+'%']];
 $('kv').innerHTML='';rows.forEach(([k,val])=>{const a=document.createElement('span'),b=document.createElement('span');a.textContent=k;if(k==='Look'){b.innerHTML='<span class="chip"></span>';b.firstChild.style.background=col(c.kind);b.firstChild.textContent=c.kind}else b.textContent=val;$('kv').append(a,b)});
 $('why').textContent=c.why||'No note for this cut.'}requestAnimationFrame(tick)})();
</script></body></html>"""

if __name__ == "__main__":
    main()
