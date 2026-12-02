// Serves the web edition (tools/build_pwa.py output) on 127.0.0.1 for the PC app. A fixed port keeps the page's origin,
// and with it the saves in IndexedDB, the same from one launch to the next.
const http = require('node:http'), fs = require('node:fs'), path = require('node:path');

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.webmanifest': 'application/manifest+json',
  '.wasm': 'application/wasm', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
  '.gif': 'image/gif', '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.avif': 'image/avif', '.woff': 'font/woff',
  '.woff2': 'font/woff2', '.ttf': 'font/ttf', '.otf': 'font/otf', '.mp3': 'audio/mpeg', '.wav': 'audio/wav',
  '.ogg': 'audio/ogg', '.flac': 'audio/flac', '.m4a': 'audio/mp4', '.mp4': 'video/mp4', '.webm': 'video/webm',
  '.txt': 'text/plain; charset=utf-8', '.md': 'text/plain; charset=utf-8', '.gz': 'application/gzip', '.zip': 'application/zip',
};

function handler(root) {
  const base = path.resolve(root);
  return (req, res) => {
    if (req.method !== 'GET' && req.method !== 'HEAD') { res.writeHead(405).end(); return; }
    let rel;
    try { rel = decodeURIComponent(new URL(req.url, 'http://127.0.0.1').pathname); } catch { res.writeHead(400).end(); return; }
    if (rel.endsWith('/')) rel += 'index.html';
    const file = path.resolve(base, '.' + rel);
    if (file !== base && !file.startsWith(base + path.sep)) { res.writeHead(403).end(); return; }
    fs.stat(file, (err, st) => {
      if (err || !st.isFile()) { res.writeHead(404, { 'Content-Type': 'text/plain' }).end('Not found'); return; }
      const headers = { 'Content-Type': TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream',
        'Cache-Control': 'no-cache', 'Accept-Ranges': 'bytes' };
      const range = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range || '');
      let start = 0, end = st.size - 1, status = 200;
      if (range && st.size) {
        start = range[1] === '' ? Math.max(0, st.size - Number(range[2])) : Number(range[1]);
        end = range[1] !== '' && range[2] !== '' ? Math.min(Number(range[2]), st.size - 1) : st.size - 1;
        if (start > end || start >= st.size) { res.writeHead(416, { 'Content-Range': `bytes */${st.size}` }).end(); return; }
        status = 206; headers['Content-Range'] = `bytes ${start}-${end}/${st.size}`;
      }
      headers['Content-Length'] = st.size ? end - start + 1 : 0;
      res.writeHead(status, headers);
      if (req.method === 'HEAD' || !st.size) { res.end(); return; }
      fs.createReadStream(file, { start, end }).pipe(res);
    });
  };
}

/** Starts the server on the first free port of `ports`; resolves to {server, port}. */
function serve(root, ports) {
  return ports.reduce((tried, port) => tried.catch(() => new Promise((resolve, reject) => {
    const server = http.createServer(handler(root));
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => resolve({ server, port }));
  })), Promise.reject(new Error('no port tried')));
}

module.exports = { serve };

if (require.main === module) {  // node desktop/server.js <web folder> [port]: preview without Electron
  serve(process.argv[2], [Number(process.argv[3] || 47913)]).then(({ port }) => console.log(`http://127.0.0.1:${port}/`));
}
