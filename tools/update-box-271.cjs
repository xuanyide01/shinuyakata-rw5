// Redraw src/common/ui2/box.png at exact 432x271 (zero-gap below 432x243 CG area).
const fs = require('fs');
const path = require('path');
const R = path.resolve(__dirname, '..');
const REF = 'D:/codex/移植项目/shinuyakata-rw5';
const toolkit = process.env.WATCH_COMPAT_TOOLKIT || path.join(REF, '源码/tools/compat-toolkit/node_modules/aiot-toolkit');
const sharp = require(require.resolve('sharp', { paths: [toolkit] }));
const input = path.join(REF, '可调用资源/images/data/uipsd');
const out = path.join(R, 'src/common/ui2/box.png');
const svgOut = path.join(R, 'tools/ui-source/box.svg');

(async () => {
  const base = fs.readFileSync(path.join(input, 'message@base%base.png'));
  const motif = await sharp(base).extract({ left: 0, top: 24, width: 1280, height: 188 }).resize(432, 66).png().toBuffer();
  const embedded = 'data:image/png;base64,' + motif.toString('base64');
  const s = `<svg xmlns="http://www.w3.org/2000/svg" width="432" height="271" viewBox="0 0 432 271">`
    + `<defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="#191424"/><stop offset="1" stop-color="#0d0b15"/></linearGradient></defs>`
    + `<rect width="432" height="271" fill="url(#g)"/>`
    + `<image href="${embedded}" y="203" width="432" height="66" opacity=".13"/>`
    + `<path d="M0 .5H432 M22 42.5H410" stroke="#765775" stroke-opacity=".8"/>`
    + `<path d="M24 2H98" stroke="#b75c71"/>`
    + `<path d="M24 260H408" stroke="#5e4664" stroke-opacity=".5"/>`
    + `</svg>`;
  fs.writeFileSync(svgOut, s);
  await sharp(Buffer.from(s)).png({ compressionLevel: 9 }).toFile(out);
  const meta = await sharp(out).metadata();
  console.log('BOX_REDRAWN', meta.width, 'x', meta.height, fs.statSync(out).size, 'B');
})().catch(e => { console.error(e); process.exitCode = 1; });
