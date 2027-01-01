// The one recorder of every arm: every event of HEAR in capture on the window, every field the event has and what the
// scene reads at that moment. The page keeps the list and hands it to the site when it is hidden or left.
(() => {
  const HEAR = __HEAR__;
  const READ = __READ__;
  const reads = READ.map(text => new Function('return (' + text + ')'));
  const rows = [];
  let n = 0;
  const where = window === window.top ? '' : 'frame:';
  const name = t => where + (!t ? '' : t === window ? 'window' : t === document ? 'document'
    : t.id ? '#' + t.id : (t.nodeName || t.constructor.name).toLowerCase());
  const value = v => v === undefined ? null : v !== null && typeof v === 'object' ? name(v) : v;
  const read = f => { try { const v = f(); return typeof v === 'number' ? v : String(v); } catch (e) { return 'throws ' + e.name; } };
  // The hand decides one point: every other coordinate is how far it is from clientX or clientY.
  const apart = e => {
    const out = {};
    for (const a of ['X', 'Y']) {
      const base = e['client' + a];
      for (const k of [a.toLowerCase(), 'page' + a, 'offset' + a, 'layer' + a]) if (typeof e[k] === 'number') out[k] = e[k] - base;
      if (typeof e['screen' + a] === 'number') out['screen' + a] = e['screen' + a] - base - window['mozInnerScreen' + a];
    }
    return out;
  };
  for (const type of HEAR) {
    addEventListener(type, e => {
      const row = {};
      for (const k in e) {
        if (k === k.toUpperCase() || k === 'timeStamp' || typeof e[k] === 'function') continue;
        row[k] = value(e[k]);
      }
      const t = e.target;
      const box = t && t.getBoundingClientRect ? t.getBoundingClientRect() : null;
      if (typeof e.clientX === 'number') {
        Object.assign(row, apart(e));
        row.inside = box ? e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top && e.clientY <= box.bottom : null;
      }
      rows.push(Object.assign(row, {
        type, target: name(t), n: n++, now: performance.timeOrigin + performance.now(),
        at: performance.timeOrigin + e.timeStamp, inner: where ? null : innerWidth + 'x' + innerHeight,
        reads: reads.map(read),
      }));
    }, true);
  }
  const send = () => { if (rows.length) navigator.sendBeacon('/heard' + location.search, JSON.stringify(rows.splice(0))); };
  addEventListener('pagehide', send);
  addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') send(); }, true);
})();
