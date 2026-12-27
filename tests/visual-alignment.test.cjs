const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const R = path.resolve(__dirname, '..');
const cat = JSON.parse(fs.readFileSync(path.join(R, 'converted/catalog.json'), 'utf8'));
const truth = JSON.parse(fs.readFileSync(path.join(R, 'reports/visual-truth.json'), 'utf8'));
const FW_DIGITS = {'０':'0','１':'1','２':'2','３':'3','４':'4','５':'5','６':'6','７':'7','８':'8','９':'9'};
const slug = s => (s || '').replace(/[０-９]/g, c => FW_DIGITS[c]).replace(/々/g, 'n').replace(/[^0-9A-Za-z\u3040-\u30ff\u4e00-\u9fff]+/g, '_').slice(0, 40);
const levelName = zpos => { const zres = 100 / (100 + zpos) * 100; if (zres <= 50 + 1e-6) return '3'; if (zres <= 100 + 1e-6) return '2'; if (zres <= 150 + 1e-6) return '1'; return '0'; };

test('all 17394 lines match ground truth with zero missing art, zero CG+portrait overlap, and zero duplicate slots', () => {
  let checked = 0;
  for (const sc of cat.scenes) {
    const ops = JSON.parse(fs.readFileSync(path.join(R, 'src/common/story', sc.file), 'utf8'));
    for (const op of ops) {
      assert.ok(!op.artMissing, `artMissing at ${op.id}`);
      if (op.background) assert.ok(cat.assets[op.background], `missing bg asset ${op.background} at ${op.id}`);
      if (op.portrait) assert.ok(cat.assets[op.portrait], `missing portrait asset ${op.portrait} at ${op.id}`);
      const sprites = op.sprites || [];
      assert.ok(sprites.length <= 4, `more than 4 sprites at ${op.id}`);
      const aids = sprites.map(s => s[0]);
      assert.equal(aids.length, new Set(aids).size, `duplicate sprite slot at ${op.id}`);
      if (op.background && op.background.startsWith('event_')) {
        assert.equal(op.portrait || '', '', `portrait shown on CG at ${op.id}`);
        assert.equal(sprites.length, 0, `sprites shown on CG at ${op.id}`);
      }
      if (op.type === 'text' && Number.isInteger(op.sourceStart)) {
        const exp = truth.frames[`${sc.chapterKey}:${op.sourceStart}`];
        assert.ok(exp, `missing truth frame ${sc.chapterKey}:${op.sourceStart}`);
        assert.equal(op.background, exp.bg, `bg mismatch at ${op.id}`);
        const expAids = exp.sprites.slice(0, 4).map(sp => `p_${slug(sp.char)}_${slug(sp.pose)}_${slug(sp.dress)}_${slug(sp.face)}_L${levelName(sp.zpos)}`);
        assert.deepEqual(aids, expAids, `sprite mismatch at ${op.id}`);
        checked++;
      }
    }
  }
  assert.equal(checked, 17394);
});

test('applySprites clears stale slots across 0 -> 1 -> 2 -> 4 -> CG -> 0 transitions', () => {
  const c = {console: {log() {}}, setTimeout: () => 1, clearTimeout() {}, Date, storage: {get(o) {o.success('');}, set(o) {o.success?.();}}, file: {readText() {}}, prompt: {showToast() {}}};
  vm.createContext(c);
  const miniAssets = {a:'/p/a.png', b:'/p/b.png', c:'/p/c.png', d:'/p/d.png'};
  const eng = fs.readFileSync(path.join(R, 'src/common/engine.js'), 'utf8').replace(/^import .*?;\r?\n/gm, '').replace(/export /g, '');
  const script = fs.readFileSync(path.join(R, 'src/pages/index/index.ux'), 'utf8').split('<script>')[1].split('</script>')[0].replace(/^import .*?;\r?\n/gm, '').replace('export default', 'const component=');
  vm.runInContext(`const catalog={initial:'t',scenes:[{id:'t',file:'t.txt',length:1}],assets:${JSON.stringify(miniAssets)},gallery:[]};\n${eng}\n${script}\nthis.component=component;`, c);
  const inst = {...c.component.private, ...c.component};
  inst.applySprites({sprites:[['a',150,254,10,32],['b',150,254,270,32],['c',120,186,80,100],['d',120,186,240,100]]});
  assert.deepEqual([inst.p0, inst.p1, inst.p2, inst.p3], ['/p/a.png', '/p/b.png', '/p/c.png', '/p/d.png']);
  inst.applySprites({sprites:[['b',150,243,-108,0]]});
  assert.deepEqual([inst.p0, inst.p1, inst.p2, inst.p3], ['/p/b.png', '', '', '']);
  assert.equal(inst.p0l, -108);
  inst.applySprites({background:'event_ev01a', portrait:''});
  assert.deepEqual([inst.p0, inst.p1, inst.p2, inst.p3, inst.portrait], ['', '', '', '', '']);
});
