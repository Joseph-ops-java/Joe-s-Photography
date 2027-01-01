#!/usr/bin/env node
// titles.js <spec.json> | --check : animated title as transparent PNG frames (the intro only; render.py holds the
// last frame and fades it out). Needs Node + Playwright with Chromium; render.py falls back to drawtext without it.
// spec: {template: "stagger"|"wipe"|"lowerthird"|"track"|"blur"|"outline", text, sub, pos: left|right|center|sub,
//        y (0..1, optional), size (px), color, accent, font (ttf path), fallback (ttf path, optional: draws the
//        characters the font lacks), shift ([dx, dy] px, optional), w, h, fps, out (folder)}
// Templates are deliberately restrained (rules.md rule 5): one move, about half a second, no bounce.
//   stagger: letters rise one after another. wipe: revealed left to right. lowerthird: bar, name, role.
//   track: the letters come together from wide spacing. blur: comes into focus. outline: drawn as an outline,
//   then filled. A leaving move is render.py's ("exit": true plays these frames backwards at the end).
// Playwright is looked for as the module 'playwright', then at $JOE_PLAYWRIGHT (path to the module folder).
const fs = require('fs');
function pw() {
  for (const m of ['playwright', process.env.JOE_PLAYWRIGHT || '', '/opt/node22/lib/node_modules/playwright', '/usr/lib/node_modules/playwright', '/usr/local/lib/node_modules/playwright']) {
    if (!m) continue;
    try { return require(m); } catch (e) { /* next */ }
  }
  return null;
}
if (process.argv.length < 3 || process.argv[2] === '-h' || process.argv[2] === '--help') {
  console.log(fs.readFileSync(__filename, 'utf8').split('\n').slice(1, 11).map(l => l.replace(/^\/\/ ?/, '')).join('\n'));
  process.exit(process.argv.length < 3 ? 2 : 0);
}
const lib = pw();
if (process.argv[2] === '--check') {        // can a title be drawn here? the module AND the browser it starts
  if (!lib) { console.error('playwright not found (npm i playwright, or set JOE_PLAYWRIGHT to the module folder)'); process.exit(1); }
  let exe = '';
  try { exe = lib.chromium.executablePath(); } catch (e) { /* no browser registered */ }
  let shell = false;                        // newer Playwright starts a separate headless build: that counts too
  try {
    const root = require('path').resolve(exe, '..', '..', '..');
    shell = fs.readdirSync(root).some(d => d.startsWith('chromium_headless_shell') && fs.readdirSync(root + '/' + d).length > 0);
  } catch (e) { /* no browser folder */ }
  if (!exe || !(fs.existsSync(exe) || shell)) {
    console.error(`playwright is installed but its Chromium is not (${exe || 'no path'}): npx playwright install chromium`);
    process.exit(1);
  }
  process.exit(0);
}
if (!lib) { console.error('playwright not found'); process.exit(1); }
const s = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const esc = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const W = s.w, H = s.h, port = H > W, size = Math.round(s.size);
const ease = 'cubic-bezier(.2,.8,.2,1)';
let box;                                   // where the block sits; mirrors render.py's drawtext positions
const inset = typeof s.inset === 'number' ? s.inset : 0.05;   // a left/right title's distance from its edge (title-safe 5%)
if (s.template === 'lowerthird') box = `left:${W * 0.05}px;bottom:${H * (port ? 0.30 : 0.14)}px;text-align:left`;
else if (port && s.pos !== 'sub') box = `left:0;width:${W}px;top:${s.pos === 'right' ? H * 0.38 + size * 0.95 : s.pos === 'left' ? H * 0.38 : H * 0.5 - size / 2}px;text-align:center`;
else if (s.pos === 'left') box = `left:${W * inset}px;top:50%;transform:translateY(-50%);text-align:left`;
else if (s.pos === 'right') box = `right:${W * inset}px;top:50%;transform:translateY(-50%);text-align:right`;
else if (s.pos === 'sub') box = `left:0;width:${W}px;top:${H * (port ? 0.70 : 0.80)}px;text-align:center`;
else box = `left:0;width:${W}px;top:50%;transform:translateY(-50%);text-align:center`;
if (typeof s.y === 'number' && s.template !== 'lowerthird') {   // "y": the block's vertical centre, 0..1 of the frame
  if (port && s.pos !== 'sub') box = box.replace(/top:[^;]+/, `top:${H * s.y - size / 2 + (s.pos === 'right' ? size * 0.95 : 0)}px`);
  else if (s.pos === 'sub') box = box.replace(/top:[^;]+/, `top:${H * s.y}px`);
  else box = box.replace('top:50%', `top:${s.y * 100}%`);
}
let body, dur;
const br = t => esc(t).replace(/\r?\n/g, '<br>');       // a line break in the text is a line break on screen
if (s.template === 'stagger') {
  let i = 0;                               // each line is its own mask, so letters rise inside their own line
  const lines = String(s.text).split(/\r?\n/).map(line => `<span class="m">${[...line].map(c =>
    `<span class="c" style="animation-delay:${(i++ * 0.035).toFixed(3)}s">${c === ' ' ? '&nbsp;' : esc(c)}</span>`).join('')}</span>`);
  body = `<div class="t" style="${box}">${lines.join('<br>')}</div>`;
  dur = 0.36 + i * 0.035;
} else if (s.template === 'track' || s.template === 'blur' || s.template === 'outline') {
  body = `<div class="t" style="${box}"><span class="${s.template}">${br(s.text)}</span></div>`;
  dur = s.template === 'outline' ? 0.56 : 0.5;
} else if (s.template === 'wipe') {
  body = `<div class="t" style="${box}"><span class="w">${br(s.text)}</span></div>`;
  dur = 0.4;
} else {
  body = `<div class="t lt" style="${box}"><div class="bar"></div><div class="n"><span class="w">${br(s.text)}</span></div>` +
    (s.sub ? `<div class="r"><span class="w2">${esc(s.sub)}</span></div>` : '') + `</div>`;
  dur = 0.6;
}
if (Array.isArray(s.shift)) body = `<div style="position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform:translate(${+s.shift[0] || 0}px,${+s.shift[1] || 0}px)">${body}</div>`;
const sw = Math.max(1.5, size * 0.03);      // the outline template's line
const html = `<html><style>@font-face{font-family:T;src:url(file://${s.font})}${s.fallback ? `@font-face{font-family:F;src:url(file://${s.fallback})}` : ''}
html,body{margin:0;width:${W}px;height:${H}px;background:transparent;overflow:hidden}
.t{position:absolute;font-family:T,F,sans-serif;font-size:${size}px;line-height:1;color:${s.color};white-space:nowrap;text-shadow:0 ${Math.max(1, size / 24)}px ${Math.max(3, size / 10)}px rgba(0,0,0,.6),0 0 ${Math.max(2, size / 30)}px rgba(0,0,0,.55)}
.m{display:inline-block;overflow:hidden;padding:${size * 0.06}px ${size * 0.12}px;margin:0 ${-size * 0.12}px;vertical-align:top}
.c{display:inline-block;animation:up .36s ${ease} both}
.w{display:inline-block;clip-path:inset(0 100% 0 0);animation:wipe .4s ${ease} forwards}
.w2{display:inline-block;clip-path:inset(0 100% 0 0);animation:wipe .35s .22s ${ease} forwards}
.lt .bar{height:${Math.max(3, size * 0.07)}px;width:0;background:${s.accent};margin-bottom:${size * 0.12}px;animation:bar .3s ${ease} forwards}
.lt .n .w{animation-delay:.12s}
.lt .r{font-size:${size * 0.5}px;color:#fff;margin-top:${size * 0.08}px}
.track{display:inline-block;animation:track .5s ${ease} both}
.blur{display:inline-block;animation:blur .5s ${ease} both}
.outline{display:inline-block;-webkit-text-stroke:${sw}px ${s.color};paint-order:stroke fill;animation:ol .56s ${ease} both}
@keyframes track{from{letter-spacing:${(size * 0.32).toFixed(1)}px;opacity:0}to{letter-spacing:0;opacity:1}}
@keyframes blur{from{filter:blur(${(size * 0.18).toFixed(1)}px);opacity:0}to{filter:blur(0);opacity:1}}
@keyframes ol{0%{color:transparent;opacity:0;-webkit-text-stroke-width:${sw}px}35%{color:transparent;opacity:1;-webkit-text-stroke-width:${sw}px}100%{color:${s.color};opacity:1;-webkit-text-stroke-width:0}}
@keyframes up{from{transform:translateY(105%)}to{transform:none}}
@keyframes wipe{to{clip-path:inset(0 0 0 0)}}
@keyframes bar{to{width:${size * 1.6}px}}
</style><body>${body}</body></html>`;
(async () => {
  const b = await lib.chromium.launch();
  const pg = await b.newPage({ viewport: { width: W, height: H } });
  fs.writeFileSync(s.out + '/title.html', html);
  await pg.goto('file://' + s.out + '/title.html');
  await pg.evaluate(() => document.fonts.ready);
  const n = Math.ceil(dur * s.fps) + 1;
  for (let i = 0; i < n; i++) {
    await pg.evaluate(t => document.getAnimations().forEach(a => { a.pause(); a.currentTime = t; }), i * 1000 / s.fps);
    await pg.screenshot({ path: `${s.out}/${String(i).padStart(4, '0')}.png`, omitBackground: true });
  }
  await b.close();
  console.log(n);
})().catch(e => { console.error(String(e)); process.exit(1); });
