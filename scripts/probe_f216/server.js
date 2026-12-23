// TLS + HTTP/2 server of the F216 study. One certificate per name (no connection coalescing), local only.
const fs = require('fs'), http2 = require('http2'), tls = require('tls');
const [dir, port, log] = process.argv.slice(2);
const contexts = {};
function context(name) {
  if (!contexts[name]) contexts[name] = tls.createSecureContext({
    key: fs.readFileSync(`${dir}/leaf.key`), cert: fs.readFileSync(`${dir}/${name}.pem`) });
  return contexts[name];
}
const server = http2.createSecureServer({
  key: fs.readFileSync(`${dir}/leaf.key`), cert: fs.readFileSync(`${dir}/a.probe.test.pem`),
  SNICallback: (name, done) => { try { done(null, context(name)); } catch (e) { done(e); } },
});
server.on('request', (req, res) => {
  fs.appendFileSync(log, `${req.httpVersion} ${req.headers[':authority']} ${req.url}\n`);
  const url = new URL(req.url, 'https://x');
  const p = url.searchParams.get('p') || '';
  const names = ['a', 'b', 'c'].map(n => `${p}${n}.probe.test`);
  const head = (status, type, more) => res.writeHead(status, { 'content-type': type, 'cache-control': 'no-store', ...more });
  if (url.pathname === '/page') {
    let body = '<!doctype html><link rel="icon" href="data:,">';
    for (let i = 0; i < 10; i++) {
      const src = `https://${names[i % 3]}:${port}/r.js?i=${i}&n=${url.searchParams.get('n')}`;
      body += `<script src="${src}"></script>`;
    }
    body += `<img src="https://${names[0]}:${port}/redirect?p=${p}">`;
    head(200, 'text/html'); res.end(body);
  } else if (url.pathname === '/redirect') {
    head(302, 'text/plain', { location: `https://${names[1]}:${port}/r.js?after=1` }); res.end();
  } else { head(200, 'text/javascript'); res.end('0;'); }
});
server.listen(Number(port), '::', () => console.log('listening'));
