// Tanimundo — tiny static server for local and LAN testing (no dependencies).
//   node tools/serve.js            → http://localhost:8765
//   node tools/serve.js 3000       → another port
// Other devices on the same Wi-Fi can open the "LAN" address it prints.
const http = require('http'), fs = require('fs'), path = require('path'), os = require('os');

const root = path.resolve(__dirname, '..');
const port = +process.argv[2] || 8765;
const TYPES = {'.html':'text/html; charset=utf-8', '.js':'text/javascript', '.css':'text/css', '.png':'image/png',
               '.json':'application/json', '.pdf':'application/pdf', '.svg':'image/svg+xml'};

http.createServer((req, res) => {
  let rel = decodeURIComponent((req.url || '/').split('?')[0]);
  if (rel === '/' || rel === '') rel = '/index.html';
  const file = path.resolve(root, '.' + rel);
  if (!file.startsWith(root + path.sep) && file !== root){ res.writeHead(403); return res.end('Forbidden'); }   // walang labas sa folder
  fs.readFile(file, (err, data) => {
    if (err){ res.writeHead(404); return res.end('Not found'); }
    res.writeHead(200, {'Content-Type': TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream', 'Cache-Control':'no-store'});
    res.end(data);
  });
}).listen(port, '0.0.0.0', () => {
  console.log(`Tanimundo is running:\n  This PC: http://localhost:${port}`);
  for (const list of Object.values(os.networkInterfaces()))
    for (const a of list || []) if (a.family === 'IPv4' && !a.internal) console.log(`  LAN:     http://${a.address}:${port}`);
  console.log('Press Ctrl+C to stop.');
});
