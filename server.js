// Tanimundo — game + multiplayer server. No dependencies (Node.js 18 or newer).
//
//   node server.js                  → http://localhost:8765
//   node server.js 3000             → another port (or set PORT=3000)
//   node server.js 8765 D:\saves    → keep the online worlds in another folder (or set DATA_DIR)
//
// It serves index.html and runs the online worlds over a WebSocket at /ws.
// Online worlds are saved in data/worlds/<NAME>.json, players (ID, hashed secret, name) in data/players.json.
// The server checks every world change (locks, owners, unbreakable blocks, speed) before everyone else sees it.
// Backpacks and gems are still kept in each player's browser.
'use strict';
const http = require('http'), fs = require('fs'), path = require('path'), os = require('os'), crypto = require('crypto');

const ROOT = __dirname;
const PORT = +process.env.PORT || +process.argv[2] || 8765;
const DATA = path.resolve(process.env.DATA_DIR || process.argv[3] || path.join(ROOT, 'data'));
const WORLDS = path.join(DATA, 'worlds');
fs.mkdirSync(WORLDS, {recursive:true});

const PROTO = 1;                              // dapat kapareho ng NET_PROTO sa index.html
const MAX_MSG = 1 << 20, MAX_CLIENTS = 300, MAX_WORLDS = 5000, MAX_CELLS = 600;
const EDIT_RATE = 40, EDIT_BURST = 400;       // pagbabago sa world bawat segundo (ang suntok ay ~5 bawat segundo)

/* ---------- blocks: binabasa mula sa index.html para laging tugma sa laro ---------- */
const GAME = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const BL = [null];
for (const raw of GAME.split('\n')){
  const line = raw.trim(), m = /^defBlock\(\{key:'(\w+)'/.exec(line);
  if (!m) continue;
  const str = re => (re.exec(line) || [])[1];
  BL.push({id:BL.length, key:m[1], lock:str(/lock:'(\w+)'/) || null, radius:+(str(/radius:(\d+)/) || 0),
           meta:str(/meta:'(\w+)'/) || null, noSeed:/noSeed:true/.test(line),
           fixed:/hard:Infinity/.test(line) && !/bucket:true/.test(line)});   // Bedrock at Main Door: hindi nababago
}
const cfg = /TILE:\s*\d+,\s*W:\s*(\d+),\s*H:\s*(\d+)/.exec(GAME);
if (BL.length < 2 || !cfg) throw new Error('Could not read the blocks from index.html');
const W = +cfg[1], H = +cfg[2], N = W*H, TREE = 255;
const byKey = k => BL.find(b => b && b.key === k);
const LEAF = (byKey('leaf') || {}).id, DIRT = (byKey('dirt') || {}).id;
const VERSION = (/prototype v([\d.]+)/i.exec(GAME) || [])[1] || '?';

/* ---------- helpers (kapareho ng nasa laro) ---------- */
const cleanName = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 16);
const cleanId = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 12);
const cleanAdmins = a => Array.isArray(a) ? a.map(s => String(s).toUpperCase().trim().slice(0, 16)).filter(Boolean).slice(0, 10) : [];
const cleanText = (s, n) => String(s == null ? '' : s).replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, n);
const cleanPlayerName = s => cleanText(String(s || '').replace(/~[a-z0-9]/gi, '').replace(/[<>]/g, ''), 16);
const clampInt = (v, a, b) => Math.max(a, Math.min(b, Math.round(+v) || 0));
const sha = s => crypto.createHash('sha256').update(String(s)).digest('hex');
const blockOf = id => id && id !== TREE ? BL[id] || null : null;
function rle(arr){ const out = []; for (let i = 0; i < arr.length;){ let j = i; while (j < arr.length && arr[j] === arr[i] && j - i < 65535) j++; out.push(arr[i], j - i); i = j; } return out; }
function unrle(list, n){
  if (!Array.isArray(list)) throw new Error('bad rle');
  const a = new Uint8Array(n); let p = 0;
  for (let i = 0; i + 1 < list.length; i += 2){
    const v = list[i], k = list[i+1];
    if (!Number.isInteger(v) || v < 0 || v > 255 || !Number.isInteger(k) || k < 1 || p + k > n) throw new Error('bad rle');
    a.fill(v, p, p + k); p += k;
  }
  if (p !== n) throw new Error('bad rle');
  return a;
}
function cleanTree(t){
  if (!Array.isArray(t)) return null;
  const [s, time, f, sp] = t, b = BL[s];
  if (!b || b.noSeed || !Number.isFinite(time) || time < 0 || time > Date.now() + 864e5) return null;
  return [s, Math.round(time), clampInt(f, 1, 20), sp ? 1 : 0];
}
function cleanMeta(id, m){
  const b = blockOf(id);
  if (!b || !b.meta || !m || typeof m !== 'object') return null;
  if (b.meta === 'sign') return {text:cleanText(m.text, 100)};
  if (b.meta === 'door') return {target:cleanName(m.target), dest:cleanId(m.dest), id:cleanId(m.id), label:cleanText(m.label, 20)};
  if (b.meta === 'lock') return m.owner ? {owner:String(m.owner).slice(0, 40), ownerName:cleanText(m.ownerName, 16) || '?', pub:!!m.pub, admins:cleanAdmins(m.admins)} : null;
  if (b.meta === 'pdoor') return {pub:!!m.pub};
  return null;
}
const defaultMeta = b => b.meta === 'sign' ? {text:''} : b.meta === 'door' ? {target:'', dest:'', id:'', label:''} : b.meta === 'pdoor' ? {pub:false} : null;

/* ---------- worlds ---------- */
function parseWorld(str, name){
  const s = typeof str === 'string' ? JSON.parse(str) : str;
  if (!s || s.v !== 2 || s.W !== W || s.H !== H) throw new Error('incompatible world');
  const fg = unrle(s.fg, N), bg = unrle(s.bg, N);
  for (let i = 0; i < N; i++){
    if (fg[i] !== TREE && !BL[fg[i]]) fg[i] = 0;
    if (!BL[bg[i]]) bg[i] = 0;
  }
  if (!s.gr && LEAF && DIRT) for (let i = 0; i < N; i++) if (fg[i] === LEAF) fg[i] = DIRT;   // lumang solid na Grass → Dirt (gaya sa laro)
  const w = {seed:s.seed | 0, name, doorX:clampInt(s.doorX, 0, W - 1), doorY:clampInt(s.doorY, 0, H - 1), fg, bg,
             trees:new Map(), meta:new Map(), owner:null, ownerName:null, lockOpt:{pub:false, admins:[]}};
  for (const e of Array.isArray(s.trees) ? s.trees : []){
    if (!Array.isArray(e)) continue;
    const i = e[0], t = cleanTree(e.slice(1));
    if (Number.isInteger(i) && i >= 0 && i < N && t && fg[i] === TREE) w.trees.set(i, t);
  }
  for (let i = 0; i < N; i++) if (fg[i] === TREE && !w.trees.has(i)) fg[i] = 0;
  for (const e of Array.isArray(s.meta) ? s.meta : []){
    if (!Array.isArray(e)) continue;
    const [i, m] = e;
    if (Number.isInteger(i) && i >= 0 && i < N){ const c = cleanMeta(fg[i], m); if (c) w.meta.set(i, c); }
  }
  if (s.owner){
    w.owner = String(s.owner).slice(0, 40); w.ownerName = cleanText(s.ownerName, 16) || '?';
    w.lockOpt = {pub:!!(s.lockOpt && s.lockOpt.pub), admins:cleanAdmins(s.lockOpt && s.lockOpt.admins)};
  }
  for (let i = 0; i < N; i++){ const b = blockOf(fg[i]); if (b && b.lock === 'area' && !w.meta.has(i)) fg[i] = 0; }   // kandadong walang may-ari
  return w;
}
const serialize = w => JSON.stringify({v:2, gr:1, seed:w.seed, name:w.name, W, H, doorX:w.doorX, doorY:w.doorY, fg:rle(w.fg), bg:rle(w.bg),
  trees:[...w.trees].map(([i, t]) => [i, ...t]), meta:[...w.meta], owner:w.owner, ownerName:w.ownerName, lockOpt:w.lockOpt, drops:[]});
const cellOf = (w, i) => [i, w.fg[i], w.bg[i], w.trees.get(i) || 0, w.meta.get(i) || 0];
const worldFields = w => ({owner:w.owner, ownerName:w.ownerName, lockOpt:w.lockOpt});

// mga kandado (kapareho ng lockCovering / lockAllows sa laro)
function areaLocks(w){
  const out = [];
  for (const [i, m] of w.meta){ const b = blockOf(w.fg[i]); if (b && b.lock === 'area' && m.owner) out.push({i, x:i % W, y:(i / W) | 0, b, m}); }
  return out;
}
const lockRect = (b, x, y) => [x - b.radius, y - b.radius, x + b.radius, y + b.radius];
const rectsOverlap = (a, b) => a[0] <= b[2] && b[0] <= a[2] && a[1] <= b[3] && b[1] <= a[3];
function coverLock(w, x, y){
  if (w.owner) return {owner:w.owner, pub:w.lockOpt.pub, admins:w.lockOpt.admins};
  for (const L of areaLocks(w)){ const r = lockRect(L.b, L.x, L.y); if (x >= r[0] && x <= r[2] && y >= r[1] && y <= r[3]) return L.m; }
  return null;
}
const allows = (m, c) => m.pub || m.owner === c.uid || (m.admins || []).includes(c.name.toUpperCase());

const rooms = new Map();
const worldFile = name => path.join(WORLDS, name + '.json');
let worldCount = 0;
try { worldCount = fs.readdirSync(WORLDS).filter(f => f.endsWith('.json')).length; } catch(e){}
function writeFileSafe(file, text){ const tmp = file + '.tmp'; fs.writeFileSync(tmp, text); fs.renameSync(tmp, file); }
function loadWorld(name){
  try { return parseWorld(fs.readFileSync(worldFile(name), 'utf8'), name); }
  catch(e){ if (e.code !== 'ENOENT') console.warn('Could not load world ' + name + ': ' + e.message); return null; }
}
function saveRoom(r){
  if (!r.world || !r.dirty) return;
  try { writeFileSafe(worldFile(r.name), serialize(r.world)); r.dirty = false; }
  catch(e){ console.warn('Could not save world ' + r.name + ': ' + e.message); }
}
function getRoom(name){
  let r = rooms.get(name);
  if (!r){ r = {name, world:loadWorld(name), clients:new Set(), dirty:false}; rooms.set(name, r); }
  return r;
}

/* ---------- players ---------- */
const PLAYERS_FILE = path.join(DATA, 'players.json');
let PLAYERS = {};
try { PLAYERS = JSON.parse(fs.readFileSync(PLAYERS_FILE, 'utf8')) || {}; } catch(e){}
const NAMES = new Map();
for (const [uid, p] of Object.entries(PLAYERS)) if (p && p.name) NAMES.set(p.name.toUpperCase(), uid);
let playersDirty = false;
function savePlayers(){
  if (!playersDirty) return;
  try { writeFileSafe(PLAYERS_FILE, JSON.stringify(PLAYERS)); playersDirty = false; }
  catch(e){ console.warn('Could not save players: ' + e.message); }
}
const nameFree = (name, uid) => { const o = NAMES.get(name.toUpperCase()); return !o || o === uid; };
function setName(uid, name){
  const p = PLAYERS[uid];
  if (p.name && NAMES.get(p.name.toUpperCase()) === uid) NAMES.delete(p.name.toUpperCase());
  p.name = name; NAMES.set(name.toUpperCase(), uid); playersDirty = true;
}
// pag-login: kung may gamit na ng pangalan, dadagdagan ng numero
function claimName(uid, want){
  let name = cleanPlayerName(want) || 'Player';
  if (!nameFree(name, uid)){
    const base = name.slice(0, 12);
    for (let k = 0; k < 500; k++){ const n = base + (10 + Math.floor(Math.random()*9990)); if (nameFree(n, uid)){ name = n; break; } }
  }
  setName(uid, name);
  return name;
}

/* ---------- WebSocket (RFC 6455, text frames lang) ---------- */
const clients = new Set();
let nextId = 1;
const onlineCount = () => { let n = 0; for (const c of clients) if (c.uid) n++; return n; };
function sendFrame(c, op, payload){
  if (c.closed) return;
  const len = payload.length;
  let head;
  if (len < 126) head = Buffer.from([0x80 | op, len]);
  else if (len < 65536){ head = Buffer.alloc(4); head[0] = 0x80 | op; head[1] = 126; head.writeUInt16BE(len, 2); }
  else { head = Buffer.alloc(10); head[0] = 0x80 | op; head[1] = 127; head.writeUInt32BE(0, 2); head.writeUInt32BE(len, 6); }
  c.sock.write(Buffer.concat([head, payload]));
  if (c.sock.writableLength > 8 << 20) c.sock.destroy();   // masyadong mabagal ang koneksyon
}
const send = (c, obj) => sendFrame(c, 1, Buffer.from(JSON.stringify(obj)));
function toRoom(r, obj, except){ const data = Buffer.from(JSON.stringify(obj)); for (const o of r.clients) if (o !== except && o.ready) sendFrame(o, 1, data); }
function toAll(obj, except){ const data = Buffer.from(JSON.stringify(obj)); for (const o of clients) if (o !== except && o.uid) sendFrame(o, 1, data); }
function closeClient(c, code, reason){
  if (c.closed) return;
  const r = Buffer.from(String(reason || '').slice(0, 100)), p = Buffer.alloc(2 + r.length);
  p.writeUInt16BE(code || 1000, 0); r.copy(p, 2);
  try { sendFrame(c, 8, p); } catch(e){}
  c.closed = true;
  c.sock.end(); setTimeout(() => c.sock.destroy(), 1000).unref();
  dropClient(c);
}
function bye(c, code, msg){ send(c, {t:'bye', code, msg}); closeClient(c, 4000, code); }
function dropClient(c){
  if (c.gone) return;
  c.gone = true; c.closed = true;
  clients.delete(c);
  leaveRoom(c);
  if (c.uid){ console.log(`[-] ${c.name} left (${onlineCount()} online)`); toAll({t:'n', n:onlineCount()}); }
}
function readFrames(c){
  let buf = Buffer.alloc(0), frags = [], fragLen = 0;
  c.sock.on('data', chunk => {
    buf = buf.length ? Buffer.concat([buf, chunk]) : chunk;
    while (!c.closed){
      if (buf.length < 2) return;
      const fin = buf[0] & 0x80, op = buf[0] & 0x0f, masked = buf[1] & 0x80;
      let len = buf[1] & 0x7f, off = 2;
      if (len === 126){ if (buf.length < 4) return; len = buf.readUInt16BE(2); off = 4; }
      else if (len === 127){ if (buf.length < 10) return; if (buf.readUInt32BE(2)) return closeClient(c, 1009, 'too big'); len = buf.readUInt32BE(6); off = 10; }
      if (!masked) return closeClient(c, 1002, 'unmasked');
      if (len > MAX_MSG) return closeClient(c, 1009, 'too big');
      if (buf.length < off + 4 + len) return;
      const mask = buf.subarray(off, off + 4), data = Buffer.from(buf.subarray(off + 4, off + 4 + len));
      for (let i = 0; i < len; i++) data[i] ^= mask[i & 3];
      buf = buf.subarray(off + 4 + len);
      if (op === 8) return closeClient(c, 1000, 'bye');
      if (op === 9){ sendFrame(c, 10, data); continue; }
      if (op === 10){ c.alive = true; continue; }
      if (op !== 0 && op !== 1 && op !== 2) return closeClient(c, 1002, 'bad opcode');
      frags.push(data); fragLen += len;
      if (fragLen > MAX_MSG) return closeClient(c, 1009, 'too big');
      if (!fin) continue;
      const text = Buffer.concat(frags).toString('utf8'); frags = []; fragLen = 0;
      c.alive = true;
      onMessage(c, text);
    }
  });
}

/* ---------- mga mensahe ---------- */
function onMessage(c, text){
  let m; try { m = JSON.parse(text); } catch(e){ return; }
  if (!m || typeof m.t !== 'string') return;
  if (!c.uid && m.t !== 'hello') return;
  const h = HANDLERS[m.t];
  if (h) try { h(c, m); } catch(e){ console.warn('Error handling ' + m.t + ':', e); }
}
function leaveRoom(c){
  const r = c.room; if (!r) return;
  r.clients.delete(c); c.room = null;
  if (c.ready) toRoom(r, {t:'pl', id:c.id});
  c.ready = false;
  if (!r.clients.size){ saveRoom(r); rooms.delete(r.name); }
}
function sendWorld(c, r){
  c.ready = true;
  send(c, {t:'world', name:r.name, data:serialize(r.world), now:Date.now(),
           players:[...r.clients].filter(o => o !== c && o.ready).map(o => ({id:o.id, name:o.name, s:o.st}))});
  toRoom(r, {t:'pj', id:c.id, name:c.name}, c);
}
function takeTokens(c, n){
  const now = Date.now();
  c.tokens = Math.min(EDIT_BURST, c.tokens + (now - c.tokAt) / 1000 * EDIT_RATE); c.tokAt = now;
  if (c.tokens < n) return false;
  c.tokens -= n; return true;
}
function chatOk(c){
  const now = Date.now();
  c.chats = c.chats.filter(t => now - t < 6000);
  if (c.chats.length >= 6) return false;
  c.chats.push(now); return true;
}

// Isang pagbabago sa isang tile. Ibinabalik ang true, o ang dahilan kung bakit hindi pinayagan.
function applyCell(r, c, cell){
  const w = r.world, [i, bf, bb, nf0, nb0, tr, me, bt] = cell, x = i % W, y = (i / W) | 0;
  const nf = nf0 | 0, nb = nb0 | 0, of = w.fg[i], ob = w.bg[i];
  if (!(nf === 0 || nf === TREE || BL[nf]) || !(nb === 0 || BL[nb])) return 'bad';
  // ibang tao ang naunang nagbago dito
  const ot = w.trees.get(i);
  if (of !== bf || ob !== bb || (of === TREE && (ot ? ot[0]*2 + ot[3] : 0) !== (bt | 0))) return 'conflict';
  const fgCh = of !== nf, bgCh = ob !== nb, ofb = blockOf(of), nfb = blockOf(nf);
  if (!takeTokens(c, fgCh || bgCh ? 1 : 0.1)) return 'rate';
  if (fgCh && ((ofb && ofb.fixed) || (nfb && nfb.fixed))) return 'fixed';
  const L = coverLock(w, x, y);
  if (L && !allows(L, c)) return 'locked';
  if (fgCh && ofb && ofb.lock){   // pagtanggal ng kandado: may-ari lang
    const owner = ofb.lock === 'world' ? w.owner : (w.meta.get(i) || {}).owner;
    if (owner && owner !== c.uid) return 'owner';
  }
  if (fgCh && nfb && nfb.lock){   // paglagay ng kandado
    if (w.owner) return 'lock';
    if (nfb.lock === 'world'){ if (areaLocks(w).some(A => A.m.owner !== c.uid)) return 'lock'; }
    else { const rr = lockRect(nfb, x, y); if (areaLocks(w).some(A => rectsOverlap(rr, lockRect(A.b, A.x, A.y)))) return 'lock'; }
  }
  const om = w.meta.get(i);
  if (!fgCh && ofb && ofb.lock === 'area' && om && om.owner !== c.uid){   // ayos ng kandado: may-ari lang
    const nm = cleanMeta(nf, me);
    if (!nm || nm.pub !== om.pub || JSON.stringify(nm.admins) !== JSON.stringify(om.admins)) return 'owner';
  }
  let tree = null;
  if (nf === TREE){ tree = cleanTree(tr); if (!tree) return 'bad'; }
  // tanggap: ilapat
  w.fg[i] = nf; w.bg[i] = nb;
  if (tree) w.trees.set(i, tree); else w.trees.delete(i);
  if (nfb && nfb.meta === 'lock'){
    if (fgCh) w.meta.set(i, {owner:c.uid, ownerName:c.name, pub:false, admins:[]});
    else if (om && om.owner === c.uid){ const nm = cleanMeta(nf, me); if (nm) w.meta.set(i, {...nm, owner:c.uid, ownerName:c.name}); }
  } else if (nfb && nfb.meta) w.meta.set(i, cleanMeta(nf, me) || (fgCh || !om ? defaultMeta(nfb) : om));
  else w.meta.delete(i);
  if (fgCh && nfb && nfb.lock === 'world'){ w.owner = c.uid; w.ownerName = c.name; w.lockOpt = {pub:false, admins:[]}; r.wchg = true; }
  if (fgCh && ofb && ofb.lock === 'world'){ w.owner = null; w.ownerName = null; w.lockOpt = {pub:false, admins:[]}; r.wchg = true; }
  return true;
}

const HANDLERS = {
  hello(c, m){
    if (c.uid) return;
    if (m.ver !== PROTO) return bye(c, 'version', 'The game on this page is a different version from the server — reload the page.');
    const uid = String(m.uid || ''), sk = String(m.sk || '');
    if (!/^u[a-z0-9]{4,40}$/.test(uid) || sk.length < 16 || sk.length > 100) return bye(c, 'bad', 'Your profile could not be read.');
    const h = sha(sk);
    if (PLAYERS[uid] && PLAYERS[uid].h !== h) return bye(c, 'taken', 'This player ID is already used by someone else on this server.');
    if (!PLAYERS[uid]){ PLAYERS[uid] = {h, name:'', at:Date.now()}; playersDirty = true; }
    for (const o of clients) if (o !== c && o.uid === uid) bye(o, 'elsewhere', 'You opened Tanimundo somewhere else, so this window went offline.');
    c.uid = uid;
    c.name = claimName(uid, m.name);
    send(c, {t:'welcome', id:c.id, name:c.name, now:Date.now(), online:onlineCount(), ver:VERSION});
    toAll({t:'n', n:onlineCount()}, c);
    console.log(`[+] ${c.name} connected (${onlineCount()} online)`);
  },
  join(c, m){
    const name = cleanName(m.world); if (!name) return;
    leaveRoom(c);
    const r = getRoom(name);
    c.room = r; r.clients.add(c); c.st = null;
    if (!r.world) return send(c, {t:'world', name, need:true});   // wala pa sa server: ipapadala ng player ang kopya niya
    sendWorld(c, r);
  },
  upload(c, m){
    const r = c.room;
    if (!r || cleanName(m.name) !== r.name) return;
    if (r.world){ if (!c.ready) sendWorld(c, r); return; }
    const now = Date.now();
    if (now - c.upAt < 3000 || worldCount >= MAX_WORLDS) return send(c, {t:'error', msg:'The server cannot make more worlds right now.'});
    c.upAt = now;
    let w;
    try { w = parseWorld(String(m.data || ''), r.name); }
    catch(e){ return send(c, {t:'error', msg:'The server could not read this world (' + e.message + ').'}); }
    r.world = w; r.dirty = true; worldCount++;
    saveRoom(r);
    console.log(`[*] New online world ${r.name} (from ${c.name})`);
    sendWorld(c, r);
  },
  edit(c, m){
    const r = c.room; if (!r || !r.world || !c.ready) return;
    const out = [], rej = [];
    let why = null;
    r.wchg = false;
    for (const cell of Array.isArray(m.cells) ? m.cells.slice(0, MAX_CELLS) : []){
      if (!Array.isArray(cell) || !Number.isInteger(cell[0]) || cell[0] < 0 || cell[0] >= N) continue;
      const res = applyCell(r, c, cell);
      if (res === true) out.push(cellOf(r.world, cell[0]));
      else { rej.push(cellOf(r.world, cell[0])); why = why || res; }
    }
    const w = r.world;
    if (m.opt && typeof m.opt === 'object'){
      if (w.owner === c.uid){ w.lockOpt = {pub:!!m.opt.pub, admins:cleanAdmins(m.opt.admins)}; r.wchg = true; }
      else if (!why) why = 'owner';
    }
    const wf = r.wchg || (m.opt && w.owner !== c.uid) ? worldFields(w) : undefined;
    send(c, {t:'ack', seq:m.seq, rej, why, w:wf});
    if (out.length || r.wchg){ r.dirty = true; toRoom(r, {t:'cells', by:c.id, cells:out, w:r.wchg ? worldFields(w) : undefined}, c); }
  },
  st(c, m){
    const r = c.room; if (!r || !c.ready || !m.s || typeof m.s !== 'object') return;
    const now = Date.now(); if (now - c.stAt < 40) return;
    if (JSON.stringify(m.s).length > 700) return;
    c.st = m.s; c.stAt = now;
    toRoom(r, {t:'st', id:c.id, s:m.s}, c);
  },
  chat(c, m){
    const r = c.room; if (!r || !c.ready) return;
    const text = cleanText(m.text, 120); if (!text) return;
    if (!chatOk(c)) return send(c, {t:'error', msg:'You are chatting too fast.'});
    toRoom(r, {t:'chat', id:c.id, name:c.name, text, kind:m.kind === 'me' ? 'me' : 'chat', b:m.kind === 'me' ? cleanText(m.b, 60) : undefined}, c);
  },
  bc(c, m){
    const text = cleanText(m.text, 120); if (!text) return;
    const now = Date.now();
    if (now - c.bcAt < 10000) return send(c, {t:'error', msg:'You can shout once every 10 seconds.'});
    c.bcAt = now;
    toAll({t:'bc', name:c.name, text, world:c.room ? c.room.name : ''}, c);
  },
  msg(c, m){
    const to = cleanPlayerName(m.to).toUpperCase(), text = cleanText(m.text, 120);
    if (!to || !text) return;
    if (!chatOk(c)) return send(c, {t:'error', msg:'You are chatting too fast.'});
    const o = [...clients].find(x => x.uid && x.name.toUpperCase() === to);
    if (!o) return send(c, {t:'msgerr', to:cleanPlayerName(m.to)});
    send(o, {t:'msg', from:c.name, text});
    send(c, {t:'msgok', to:o.name, text});
  },
  name(c, m){
    const want = cleanPlayerName(m.name);
    if (!want) return send(c, {t:'name', ok:false, name:c.name, why:'empty'});
    if (!nameFree(want, c.uid)) return send(c, {t:'name', ok:false, name:c.name, why:'taken'});
    setName(c.uid, want); c.name = want;
    send(c, {t:'name', ok:true, name:want});
    const r = c.room;
    if (r && c.ready){
      toRoom(r, {t:'pn', id:c.id, name:want}, c);
      if (r.world && r.world.owner === c.uid){ r.world.ownerName = want; r.dirty = true; toRoom(r, {t:'cells', by:c.id, cells:[], w:worldFields(r.world)}); }
    }
  },
  worlds(c){
    const list = [...rooms.values()].filter(r => r.world && r.clients.size).sort((a, b) => b.clients.size - a.clients.size)
      .slice(0, 30).map(r => [r.name, [...r.clients].filter(o => o.ready).length, r.world.ownerName || null]);
    send(c, {t:'worlds', list, online:onlineCount()});
  },
};

/* ---------- HTTP: ang laro mismo + /health ---------- */
const TYPES = {'.html':'text/html; charset=utf-8', '.js':'text/javascript', '.css':'text/css', '.png':'image/png', '.json':'application/json',
               '.pdf':'application/pdf', '.svg':'image/svg+xml', '.md':'text/plain; charset=utf-8', '.ico':'image/x-icon'};
const server = http.createServer((req, res) => {
  const url = (req.url || '/').split('?')[0];
  if (url === '/health'){ res.writeHead(200, {'Content-Type':'application/json', 'Cache-Control':'no-store'}); return res.end(JSON.stringify({ok:true, online:onlineCount(), rooms:rooms.size, version:VERSION})); }
  let rel;
  try { rel = decodeURIComponent(url); } catch(e){ res.writeHead(400); return res.end('Bad request'); }
  if (rel === '/' || rel === '') rel = '/index.html';
  const file = path.resolve(ROOT, '.' + rel);
  const inside = file.startsWith(ROOT + path.sep), hidden = rel.split(/[\\/]/).some(p => p.startsWith('.') && p !== '.');
  if (!inside || hidden || file === DATA || file.startsWith(DATA + path.sep)){ res.writeHead(403); return res.end('Forbidden'); }   // walang labas sa folder, walang data/
  fs.readFile(file, (err, data) => {
    if (err){ res.writeHead(404); return res.end('Not found'); }
    res.writeHead(200, {'Content-Type':TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream', 'Cache-Control':'no-store'});
    res.end(data);
  });
});
server.on('upgrade', (req, sock) => {
  const key = req.headers['sec-websocket-key'];
  if ((req.url || '').split('?')[0] !== '/ws' || String(req.headers.upgrade || '').toLowerCase() !== 'websocket' || !key || clients.size >= MAX_CLIENTS){
    sock.end('HTTP/1.1 400 Bad Request\r\n\r\n'); return;
  }
  const accept = crypto.createHash('sha1').update(key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
  sock.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + '\r\n\r\n');
  sock.setNoDelay(true);
  const c = {id:nextId++, sock, uid:null, name:'', room:null, ready:false, st:null, stAt:0, tokens:EDIT_BURST, tokAt:Date.now(),
             chats:[], bcAt:0, upAt:0, alive:true, closed:false, gone:false};
  clients.add(c);
  sock.on('close', () => dropClient(c));
  sock.on('error', () => dropClient(c));
  readFrames(c);
});

// ping bawat 25 s (isinasara ang patay na koneksyon), save bawat 10 s
setInterval(() => {
  for (const c of clients){ if (!c.alive){ c.sock.destroy(); dropClient(c); continue; } c.alive = false; sendFrame(c, 9, Buffer.alloc(0)); }
}, 25000).unref();
setInterval(() => { for (const r of rooms.values()) saveRoom(r); savePlayers(); }, 10000).unref();
function shutdown(){
  for (const r of rooms.values()) saveRoom(r);
  savePlayers();
  console.log('\nSaved. Bye!');
  process.exit(0);
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

server.listen(PORT, '0.0.0.0', () => {
  console.log(`Tanimundo v${VERSION} server (${BL.length - 1} blocks, ${worldCount} online worlds saved)`);
  console.log(`  This PC: http://localhost:${PORT}`);
  for (const list of Object.values(os.networkInterfaces()))
    for (const a of list || []) if (a.family === 'IPv4' && !a.internal) console.log(`  LAN:     http://${a.address}:${PORT}`);
  console.log(`  Saves:   ${DATA}`);
  console.log('Press Ctrl+C to stop (the worlds are saved first).');
});
