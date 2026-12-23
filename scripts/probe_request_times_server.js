// Probe server (not part of the suite): plain HTTP/1.1, HTTPS HTTP/1.1 and HTTPS HTTP/2 on their own ports.
// usage: node probe_request_times_server.js cert.pem key.pem page.html  ->  prints "<plain> <h1> <h2>"
const fs = require('fs'), http = require('http'), https = require('https'), http2 = require('http2');
const [cert, key, pagePath] = process.argv.slice(2);
const tls = { cert: fs.readFileSync(cert), key: fs.readFileSync(key) };
const page = fs.readFileSync(pagePath);

function handle(req, res) {
  const path = req.url.split('?')[0];
  const headers = { 'cache-control': 'no-store', 'content-type': path === '/page' ? 'text/html' : 'text/plain' };
  const body = path === '/page' ? page : Buffer.from('ok');
  headers['content-length'] = body.length;
  const two = req.httpVersionMajor === 2;
  if (path === '/c' && !two) headers['connection'] = 'close';
  // A cold request next: HTTP/2 has no "close" header, the session says goodbye once the answer is out.
  // (The session is taken now: a finished stream no longer says whose it was.)
  const session = two ? req.stream.session : null;
  if (path === '/c' && two) res.on('finish', () => session.close());
  res.writeHead(200, headers);
  res.end(body);
}

const servers = [
  http.createServer(handle),
  https.createServer({ ...tls, ALPNProtocols: ['http/1.1'] }, handle),
  http2.createSecureServer(tls, handle),
];
let left = servers.length;
for (const s of servers) {
  s.keepAliveTimeout = 60000;
  s.listen(0, '127.0.0.1', () => { if (!--left) console.log(servers.map(x => x.address().port).join(' ')); });
}
