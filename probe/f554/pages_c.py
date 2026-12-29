"""F554: what a page reads when it opens more than one audio output, the same pages for retail Firefox and for our engine.
   c: a context in the click; one at another rate while it runs; an <audio> while both run; then all closed and a new context
      after each of GAPS seconds with no output of the page.
   d: an <audio> alone, the first output of the page."""
import pages

GAPS = [0.5, 2, 5, 12, 30]

WAV = """const wav = (secs) => {
  const rate = 48000, n = Math.round(rate * secs), b = new DataView(new ArrayBuffer(44 + n * 2));
  const text = (at, s) => { for (let i = 0; i < s.length; i++) b.setUint8(at + i, s.charCodeAt(i)); };
  text(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); text(8, 'WAVEfmt '); b.setUint32(16, 16, true);
  b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, rate, true); b.setUint32(28, rate * 2, true);
  b.setUint16(32, 2, true); b.setUint16(34, 16, true); text(36, 'data'); b.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([b.buffer], {type: 'audio/wav'}));
};
const sleep = (s) => new Promise(r => setTimeout(r, s * 1000));
const got = {};
const end = () => { document.body.dataset.got = JSON.stringify(got); };
const run = async (ctx) => {
  const t = performance.now();
  await ctx.resume();
  return {ms: performance.now() - t, state: ctx.state, rate: ctx.sampleRate};
};
const element = async (secs) => {
  const audio = new Audio(wav(secs)), r = {}, t = performance.now();
  const ended = new Promise(ok => { audio.onended = ok; });
  audio.onplaying = () => { r.playing = performance.now() - t; };
  audio.ontimeupdate = () => { if (r.moved === undefined && audio.currentTime > 0) r.moved = performance.now() - t; };
  await audio.play();
  r.played = performance.now() - t;
  await ended;
  r.ended = performance.now() - t;
  audio.removeAttribute('src');
  audio.load();
  return r;
};
"""

C = ("<!doctype html><meta charset=utf-8><button id=go>go</button><script>\n" + WAV + """
document.getElementById('go').onclick = async () => {
  const a = new AudioContext();
  got.a = await run(a);
  await sleep(1);
  const b = new AudioContext({sampleRate: 44100});
  got.b = await run(b);
  await sleep(1);
  got.audio = await element(0.3);
  await a.close();
  await b.close();
  got.after = [];
  for (const gap of %s) {
    await sleep(gap);
    const c = new AudioContext();
    got.after.push(Object.assign({gap}, await run(c)));
    await sleep(0.5);
    await c.close();
  }
  end();
};
</script>""" % GAPS)

D = ("<!doctype html><meta charset=utf-8><button id=go>go</button><script>\n" + WAV + """
document.getElementById('go').onclick = async () => {
  got.audio = await element(0.5);
  end();
};
</script>""")

pages.PAGES.update({"c": C, "d": D})
pages.WAIT.update({"c": 0.0, "d": 0.0})
serve = pages.serve
