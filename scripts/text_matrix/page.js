// Draws the drawings of matrix.py and posts, for each, what a page reads: the measureText fields and the bytes of getImageData (deflated, base64).
// The same functions run in the page and in a worker (OffscreenCanvas); the worker's source is made from their text.
'use strict';

const TM = ['width', 'actualBoundingBoxLeft', 'actualBoundingBoxRight', 'actualBoundingBoxAscent', 'actualBoundingBoxDescent',
  'fontBoundingBoxAscent', 'fontBoundingBoxDescent', 'emHeightAscent', 'emHeightDescent', 'hangingBaseline', 'alphabeticBaseline', 'ideographicBaseline'];

function metricsOf(g, text) {
  const m = g.measureText(text);
  return TM.map(k => m[k]);
}

function b64(u8) {
  let s = '';
  for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
  return btoa(s);
}

async function pack(data) {
  const stream = new Blob([data]).stream().pipeThrough(new CompressionStream('deflate-raw'));
  return b64(new Uint8Array(await new Response(stream).arrayBuffer()));
}

function paint(g, s) {
  const o = s.ops;
  if (s.bg !== 't') { g.fillStyle = '#fff'; g.fillRect(0, 0, s.w, s.h); }
  if (o.under) { g.fillStyle = o.under; g.fillRect(0, 0, s.w, s.h); }
  g.font = s.font;
  g.fillStyle = o.fill || '#000';
  if (o.globalAlpha !== undefined) g.globalAlpha = o.globalAlpha;
  if (o.textRendering) g.textRendering = o.textRendering;
  if (o.letterSpacing) g.letterSpacing = o.letterSpacing;
  if (o.fontKerning) g.fontKerning = o.fontKerning;
  if (o.shadow) { g.shadowColor = 'rgba(0,0,0,.5)'; g.shadowBlur = o.shadow; g.shadowOffsetX = 2; g.shadowOffsetY = 2; }
  if (o.gradient) {
    const gr = g.createLinearGradient(0, 0, s.w, 0);
    gr.addColorStop(0, '#c00'); gr.addColorStop(1, '#00c');
    g.fillStyle = gr;
  }
  if (o.rotate) { g.translate(s.x, s.y); g.rotate(o.rotate * Math.PI / 180); g.translate(-s.x, -s.y); }
  if (o.scale) { g.translate(s.x, s.y); g.scale(o.scale, o.scale); g.translate(-s.x, -s.y); }
  if (o.shape) {
    g.beginPath(); g.arc(s.w / 2, s.h / 2, s.w * 0.4, 0.3, 5.9); g.fill();
    g.lineWidth = 1.5; g.beginPath(); g.moveTo(3.3, 7.1); g.lineTo(s.w - 5.8, s.h - 12.1); g.stroke();
    return;
  }
  let x = s.x;
  if (o.prefix !== undefined) x += g.measureText(o.prefix).width;
  if (o.stroke) { g.strokeStyle = g.fillStyle; g.lineWidth = o.stroke; g.strokeText(s.text, x, s.y); }
  else g.fillText(s.text, x, s.y);
}

async function drawOn(canvas, s) {
  const g = canvas.getContext('2d', s.bg === 'o' ? {alpha: false} : undefined);
  paint(g, s);
  const out = {w: s.w, h: s.h, m: metricsOf(g, s.text)};
  out.z = await pack(g.getImageData(0, 0, s.w, s.h).data);
  return out;
}

function drawSvg(s) {
  return new Promise((done, fail) => {
    const src = `<svg xmlns="http://www.w3.org/2000/svg" width="${s.w}" height="${s.h}"><text x="${s.x}" y="${s.y}" font-family="${s.family}" font-size="${s.px}" ${s.ops.attr || ''}>${s.text}</text></svg>`;
    const im = new Image();
    im.onload = async () => {
      try {
        const c = document.createElement('canvas');
        c.width = s.w; c.height = s.h;
        const g = c.getContext('2d');
        g.drawImage(im, 0, 0);
        done({w: s.w, h: s.h, z: await pack(g.getImageData(0, 0, s.w, s.h).data)});
      } catch (e) { fail(e); }
    };
    im.onerror = () => fail(new Error('svg image did not load'));
    im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(src);
  });
}

function measureOnly(s) {
  const g = document.createElement('canvas').getContext('2d');
  g.font = s.font;
  return {m: s.texts.map(t => metricsOf(g, t))};
}

function inWorker(specs) {
  const code = [`const TM = ${JSON.stringify(TM)};`, metricsOf, b64, pack, paint, drawOn].map(String).join('\n') + `
    onmessage = async e => {
      const out = {};
      let n = 0;
      postMessage({beat: n});
      for (const s of e.data) {
        try { out[s.id] = await drawOn(new OffscreenCanvas(s.w, s.h), s); } catch (err) { out[s.id] = {err: String(err)}; }
        if (++n % 10 === 0) postMessage({beat: n});
      }
      postMessage({out});
    };`;
  return new Promise((done, fail) => {
    const w = new Worker(URL.createObjectURL(new Blob([code], {type: 'text/javascript'})));
    w.onmessage = e => {
      if (e.data.beat) { say('worker drawn ' + e.data.beat + ' of ' + specs.length); return; }
      done(e.data.out);
      w.terminate();
    };
    w.onerror = e => fail(new Error('worker: ' + e.message));
    w.postMessage(specs);
  });
}

// Retail answers some family names in two states, before and after its font loader ran (tests/_font_loader.py): ours answers as after it.
async function startFontLoader(wait) {
  const names = ['Segoe UI Variable', 'SegoeUIVariable', 'Segoe UI Variable Text', 'Segoe UI Variable Small', 'SitkaText', 'Sitka Text', 'SitkaTextItalic',
    'Sitka Small', 'Sans Serif Collection', 'Arial'];
  let id = 0;
  const local = name => new FontFace('f' + (id++), 'local("' + name + '")').load().then(() => true, () => false);
  const read = async () => JSON.stringify(await Promise.all(names.map(local)));
  const before = await read();
  document.body.style.fontFamily = '"Arial Nome",monospace';
  void document.body.offsetWidth;
  let changed = false;
  if (wait) {
    let n = 0;
    for (const end = Date.now() + 30000; Date.now() < end && !changed;) {
      changed = (await read()) !== before;
      if (!changed) await new Promise(r => setTimeout(r, 500));
      if (++n % 10 === 0) await say('font loader, ' + n + ' reads');
    }
  }
  document.body.style.fontFamily = '';
  return changed;
}

// The beats: what the server that started the browser knows of where the page is.
const say = text => fetch('/log', {method: 'POST', body: text}).catch(() => {});
addEventListener('error', e => say('error: ' + e.message));
addEventListener('unhandledrejection', e => say('error: ' + String(e.reason)));

(async () => {
  const specs = JSON.parse(document.getElementById('spec').textContent);
  const out = {meta: {userAgent: navigator.userAgent, devicePixelRatio: window.devicePixelRatio}, items: {}};
  await say('loaded, ' + specs.length + ' drawings');
  out.meta.fontLoaderChanged = await startFontLoader(location.search.includes('retail=1'));
  let group = null;
  let drawn = 0;
  for (const s of specs) {
    if (s.group !== group) { group = s.group; await say('group ' + group); }
    if (s.kind === 'worker') continue;
    try {
      if (s.kind === 'metrics') out.items[s.id] = measureOnly(s);
      else if (s.kind === 'svg') out.items[s.id] = await drawSvg(s);
      else { const c = document.createElement('canvas'); c.width = s.w; c.height = s.h; out.items[s.id] = await drawOn(c, s); }
    } catch (e) { out.items[s.id] = {err: String(e)}; }
    if (++drawn % 50 === 0) await say('drawn ' + drawn + ', in group ' + group);
  }
  await say('worker');
  const workers = specs.filter(s => s.kind === 'worker');
  try { Object.assign(out.items, await inWorker(workers)); }
  catch (e) { say('error: ' + e); for (const s of workers) out.items[s.id] = {err: String(e)}; }
  await say('posting');
  await fetch('/out', {method: 'POST', body: JSON.stringify(out)});
})().catch(e => fetch('/out', {method: 'POST', body: JSON.stringify({error: String((e && e.stack) || e)})}));
