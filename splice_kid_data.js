// Puts freshly generated character sprites into the game.
// Replaces everything between "// KID-DATA-BEGIN" and "// KID-DATA-END" in index.html
// with the kid_data.js written by tools/blender/tanimundo_kid_sprites.py.
//   node tools/splice_kid_data.js build/sprites/kid_data.js index.html
const fs = require('fs');
const [dataFile, htmlFile = 'index.html'] = process.argv.slice(2);
if (!dataFile){ console.error('Usage: node tools/splice_kid_data.js <kid_data.js> [index.html]'); process.exit(1); }

const data = fs.readFileSync(dataFile, 'utf8').replace(/\r\n/g, '\n');
const html = fs.readFileSync(htmlFile, 'utf8');
const a = html.indexOf('// KID-DATA-BEGIN'), endTok = '// KID-DATA-END\n', b = html.indexOf(endTok, a);
if (a < 0 || b < 0){ console.error('KID-DATA markers not found in ' + htmlFile); process.exit(1); }
if (!data.startsWith('// KID-DATA-BEGIN') || !data.trimEnd().endsWith('// KID-DATA-END')){ console.error(dataFile + ' does not look like kid_data.js'); process.exit(1); }

fs.writeFileSync(htmlFile, html.slice(0, a) + data + html.slice(b + endTok.length));
console.log('Sprites updated in ' + htmlFile);
