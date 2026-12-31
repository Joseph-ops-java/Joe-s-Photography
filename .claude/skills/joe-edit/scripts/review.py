#!/usr/bin/env python3
"""review.py <edl.json> <film.mp4> <out.html> [--stage "Rough cut"] — one self-contained page Joe can watch inside Claude Code:
the film (small proxy, embedded), a clickable timeline of every cut coloured by look, title/SFX markers, and the cut list
with a thumbnail and the reason for each choice (clip field "why")."""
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
    marks = [{"t": x["start"], "k": "title", "txt": x["text"]} for x in edl.get("titles", [])] + \
            [{"t": x["at"], "k": "sfx", "txt": os.path.splitext(os.path.basename(x["src"]))[0]} for x in edl.get("sfx", [])]
    merged = {}
    for m in marks:
        merged.setdefault((m["t"], m["k"]), []).append(m["txt"])
    marks = [{"t": k[0], "k": k[1], "txt": " / ".join(v)} for k, v in sorted(merged.items())]
    data = json.dumps({"cuts": cuts, "marks": marks, "total": round(t, 3)})
    name = html.escape(os.path.splitext(os.path.basename(edl["out"]))[0])
    page = PAGE.replace("__NAME__", name).replace("__STAGE__", html.escape(stage)).replace("__DATA__", data).replace("__VIDEO__", b64(proxy))
    open(out, "w").write(page)
    print(out, "%.1f MB" % (os.path.getsize(out) / 1e6), len(cuts), "cuts")

PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__ — __STAGE__</title><style>
:root{--bg:#111214;--panel:#1a1c20;--line:#2a2d33;--ink:#ececec;--dim:#9096a0;--club:#d6456b;--room:#3fa7a0;--street:#d9a441;--none:#6b7280;--gap:#3a3d44;--accent:#f2a03d}
@media(prefers-color-scheme:light){:root{--bg:#f6f5f2;--panel:#fff;--line:#dedbd4;--ink:#1b1b1b;--dim:#666b73;--gap:#c9c6bf}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 ui-sans-serif,system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:20px}h1{font-size:20px;margin:0 0 2px}.sub{color:var(--dim);margin-bottom:14px}
.top{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:16px;align-items:start}@media(max-width:800px){.top{grid-template-columns:1fr}}
video{width:100%;max-height:62vh;background:#000;border-radius:8px;display:block}
.now{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:14px}.now h2{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim);margin:0 0 8px}
.now .big{font-size:17px;font-weight:600}.now p{margin:6px 0 0;color:var(--dim)}.chip{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;color:#111;font-weight:600;margin-right:4px}
.tl{position:relative;margin:18px 0 6px;padding-top:22px}.bars{display:flex;height:46px;border-radius:6px;overflow:hidden;gap:1px;background:var(--line)}
.bar{height:100%;cursor:pointer;opacity:.72;min-width:2px}.bar:hover,.bar.on{opacity:1}.bar.on{outline:2px solid var(--ink);outline-offset:-2px}
.head{position:absolute;top:18px;bottom:0;width:2px;background:var(--ink);pointer-events:none}
.mk{position:absolute;top:0;font-size:11px;transform:translateX(-50%);white-space:nowrap;color:var(--dim);cursor:pointer}.mk.title{color:var(--accent)}
.legend{color:var(--dim);font-size:12px;display:flex;gap:14px;flex-wrap:wrap;margin-bottom:18px}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);border-radius:8px;overflow:hidden}
td,th{padding:7px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}th{font-size:12px;color:var(--dim);font-weight:600}
tr.row{cursor:pointer}tr.row.on{background:color-mix(in srgb,var(--accent) 14%,transparent)}td img{height:44px;border-radius:4px;display:block}.num{font-variant-numeric:tabular-nums;color:var(--dim)}
.scroll{overflow-x:auto}</style></head><body><main>
<h1>__NAME__</h1><div class="sub">__STAGE__ · <span id="meta"></span> · click any cut to jump to it</div>
<div class="top"><video id="v" controls playsinline src="data:video/mp4;base64,__VIDEO__"></video>
<div class="now"><h2>Playing now</h2><div class="big" id="nt">—</div><div id="nc"></div><p id="nw"></p></div></div>
<div class="tl" id="tl"><div class="bars" id="bars"></div><div class="head" id="head"></div></div>
<div class="legend" id="lg"></div>
<div class="scroll"><table><thead><tr><th>#</th><th></th><th>At</th><th>Length</th><th>Source</th><th>Look</th><th>Why</th></tr></thead><tbody id="tb"></tbody></table></div>
</main><script>
const D=__DATA__,v=document.getElementById('v'),bars=document.getElementById('bars'),tb=document.getElementById('tb'),tl=document.getElementById('tl');
const col=k=>getComputedStyle(document.documentElement).getPropertyValue('--'+k).trim()||'#888';
const f=s=>s.toFixed(2)+'s';
document.getElementById('meta').textContent=D.cuts.length+' cuts · '+D.total.toFixed(1)+'s · average shot '+(D.total/D.cuts.length).toFixed(2)+'s';
const seek=t=>{v.currentTime=t+0.01;v.play().catch(()=>{})};
D.cuts.forEach((c,i)=>{const b=document.createElement('div');b.className='bar';b.style.flex=c.d+' 0 0';b.style.background=col(c.kind);b.title='#'+c.n+' '+f(c.d);b.onclick=()=>seek(c.t);bars.appendChild(b);
 const r=document.createElement('tr');r.className='row';r.onclick=()=>seek(c.t);
 r.innerHTML='<td class="num">'+c.n+'</td><td><img alt="" src="data:image/jpeg;base64,'+c.img+'"></td><td class="num">'+f(c.t)+'</td><td class="num">'+f(c.d)+'</td><td></td><td></td><td></td>';
 r.children[4].textContent=c.label+(c.src?' '+c.src:'');r.children[5].textContent=c.kind+(c.fx?' + '+c.fx:'')+(c.speed!=1?' · '+Math.round(c.speed*100)+'%':'');r.children[6].textContent=c.why;tb.appendChild(r)});
D.marks.forEach(m=>{const e=document.createElement('div');e.className='mk '+m.k;e.style.left=Math.max(4,Math.min(96,m.t/D.total*100))+'%';e.textContent=(m.k==='sfx'?'♪ ':'T ')+m.txt;e.onclick=()=>seek(m.t);tl.appendChild(e)});
const kinds=[...new Set(D.cuts.map(c=>c.kind))];document.getElementById('lg').innerHTML=kinds.map(k=>'<span><span class="sw" style="background:'+col(k)+'"></span>'+k+' look</span>').join('')+'<span>T title · ♪ sound effect</span>';
let cur=-1;function tick(){const t=v.currentTime;document.getElementById('head').style.left=Math.min(100,t/D.total*100)+'%';
 let i=D.cuts.findIndex(c=>t>=c.t&&t<c.t+c.d);if(i<0)i=D.cuts.length-1;if(i!==cur){cur=i;[...bars.children].forEach((b,j)=>b.classList.toggle('on',j===i));[...tb.children].forEach((r,j)=>r.classList.toggle('on',j===i));
 const c=D.cuts[i];document.getElementById('nt').textContent='Cut '+c.n+' of '+D.cuts.length;document.getElementById('nc').innerHTML='<span class="chip" style="background:'+col(c.kind)+'">'+c.kind+'</span>'+f(c.d);document.getElementById('nw').textContent=c.why||c.label+' '+c.src}
 requestAnimationFrame(tick)}tick();
</script></body></html>"""

if __name__ == "__main__":
    main()
