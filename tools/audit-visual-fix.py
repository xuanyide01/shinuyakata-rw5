"""Audit 0.3.8 visual alignment against ground truth AND non-visual invariance vs 0.3.7.

Usage:
  python -X utf8 tools/audit-visual-fix.py            # Stop 1: source/data audit -> reports/visual-audit.json
  python -X utf8 tools/audit-visual-fix.py --package  # Stop 2: also audit built RPK -> reports/package-audit.json
"""
from pathlib import Path
import argparse
import collections
import hashlib
import io
import json
import sys
import zipfile
from PIL import Image
from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rpk_signature import audit as audit_rpk  # noqa: E402
from prepare_portraits import pc_level_for_zpos, portrait_asset_id  # noqa: E402

R = Path(__file__).resolve().parents[1]
BASE037 = Path(r'D:\codex\移植项目\shinuyakata-rw5\源码-UI-0.3.7')
NON_VISUAL_OP_KEYS = ['id', 'type', 'speaker', 'text', 'translated', 'sourceStart', 'sourceEnd', 'items', 'omitted']
NON_VISUAL_SCENE_KEYS = ['id', 'name', 'group', 'file', 'length', 'next', 'chapterKey', 'entry', 'shortLabel', 'onExit', 'routes', 'ending']


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def audit_visual_and_invariance():
    before = json.loads((R / 'reports/visual-audit-before.json').read_text('utf8'))
    truth = json.loads((R / 'reports/visual-truth.json').read_text('utf8'))
    cur_cat = json.loads((R / 'converted/catalog.json').read_text('utf8'))
    old_cat = json.loads((BASE037 / 'converted/catalog.json').read_text('utf8'))
    pmap = json.loads((R / 'converted/portrait-map.json').read_text('utf8'))
    amap = json.loads((R / 'converted/asset-map.json').read_text('utf8'))

    # 1. Verify catalog non-visual invariance
    assert cur_cat['initial'] == old_cat['initial'], 'catalog.initial changed'
    assert len(cur_cat['scenes']) == len(old_cat['scenes']), 'catalog.scenes length changed'
    for a, b in zip(cur_cat['scenes'], old_cat['scenes']):
        for k in NON_VISUAL_SCENE_KEYS:
            assert a.get(k) == b.get(k), f'catalog scene {a.get("id")} key {k} changed'

    # 2. Verify every story file non-visual invariance + visual alignment
    assets = cur_cat['assets']
    non_visual_diffs = 0
    bg_diffs = 0
    pt_presence_diffs = 0
    sprite_list_diffs = 0
    cg_with_sprite = 0
    missing_assets = 0
    art_missing_ops = 0
    dup_sprite_lines = 0
    sprite_counts = collections.Counter()
    seen_truth_keys = set()
    after_samples = []
    total_text_ops = 0
    total_choice_ops = 0

    for sc in cur_cat['scenes']:
        cur_ops = json.loads((R / 'src/common/story' / sc['file']).read_text('utf8'))
        old_ops = json.loads((BASE037 / 'src/common/story' / sc['file']).read_text('utf8'))
        assert len(cur_ops) == len(old_ops), f'op count changed in {sc["file"]}'
        ck = sc.get('chapterKey')

        for cur_op, old_op in zip(cur_ops, old_ops):
            # Non-visual byte/value equality
            for k in NON_VISUAL_OP_KEYS:
                if cur_op.get(k) != old_op.get(k):
                    non_visual_diffs += 1
                    if len(after_samples) < 20:
                        after_samples.append({'type': 'non_visual_diff', 'op': cur_op.get('id'), 'key': k})

            if cur_op['type'] == 'choice':
                total_choice_ops += 1
            elif cur_op['type'] == 'text':
                total_text_ops += 1

            # Asset resolution checks
            bg = cur_op.get('background', '')
            if bg and (bg not in assets or not (R / 'src' / assets[bg].lstrip('/')).is_file()):
                missing_assets += 1
            pt = cur_op.get('portrait', '')
            if pt and (pt not in assets or not (R / 'src' / assets[pt].lstrip('/')).is_file()):
                missing_assets += 1
            sprites = cur_op.get('sprites', [])
            if cur_op.get('artMissing'):
                art_missing_ops += 1
            if bg.startswith('event_') and (pt or sprites):
                cg_with_sprite += 1
            aids = [s[0] for s in sprites]
            for aid in aids:
                if aid not in assets or not (R / 'src' / assets[aid].lstrip('/')).is_file():
                    missing_assets += 1
            if len(aids) != len(set(aids)):
                dup_sprite_lines += 1

            # Ground-truth alignment for every original text line
            if cur_op['type'] == 'text' and 'sourceStart' in cur_op:
                fkey = f'{ck}:{cur_op["sourceStart"]}'
                exp = truth['frames'][fkey]
                seen_truth_keys.add(fkey)
                if bg != exp['bg']:
                    bg_diffs += 1
                    if len(after_samples) < 20:
                        after_samples.append({'type': 'bg_diff', 'key': fkey, 'cur': bg, 'exp': exp['bg']})
                exp_aids = [portrait_asset_id(sp['char'], sp['pose'], sp['dress'], sp['face'], pc_level_for_zpos(sp['zpos'])[2]) for sp in exp['sprites'][:4]]
                if bool(sprites) != bool(exp_aids) or bool(pt) != bool(exp_aids):
                    pt_presence_diffs += 1
                    if len(after_samples) < 20:
                        after_samples.append({'type': 'pt_presence_diff', 'key': fkey, 'cur': aids, 'exp': exp_aids})
                if aids != exp_aids:
                    sprite_list_diffs += 1
                    if len(after_samples) < 20:
                        after_samples.append({'type': 'sprite_list_diff', 'key': fkey, 'cur': aids, 'exp': exp_aids})
                sprite_counts[len(sprites)] += 1

    assert len(seen_truth_keys) == truth['totalLines'], f'Truth coverage mismatch: {len(seen_truth_keys)} vs {truth["totalLines"]}'

    # Verify manifest UTF-8 name and version
    manifest = json.loads((R / 'src/manifest.json').read_text('utf8'))
    assert manifest['package'] == 'com.codex.yakata.rw5'
    assert manifest['name'] == '死馆', f'Manifest name corrupted: {manifest["name"]!r}'
    assert manifest['versionName'] == '0.3.9' and manifest['versionCode'] == 97

    # Check portrait & image counts on disk match asset registries and bounds
    portrait_files = sorted(p.name for p in (R / 'src/common/portraits').glob('*.png'))
    expected_portrait_files = sorted(Path(v).name for v in pmap['assets'].values())
    assert portrait_files == expected_portrait_files, 'Portrait files mismatch portrait-map.json'
    for pf in (R / 'src/common/portraits').glob('*.png'):
        with Image.open(pf) as pim:
            assert pim.width <= 432 and pim.height <= 243, (pf.name, pim.size)
    with Image.open(R / 'src/common/ui2/box.png') as bim:
        assert bim.size == (432, 271), ('box.png wrong size', bim.size)

    after = {
        'version': '0.3.9',
        'versionCode': manifest['versionCode'],
        'totalLines': len(seen_truth_keys),
        'totalTextOps': total_text_ops,
        'totalChoiceOps': total_choice_ops,
        'stageFiles': len(truth['stageFiles']),
        'eventFiles': len(truth['eventFiles']),
        'imageAssets': len(amap['assets']),
        'portraitAssets': len(pmap['assets']),
        'galleryGroups': len(cur_cat['gallery']),
        'missingArtCount': len(amap.get('missing', [])) + len(pmap.get('failures', [])) + missing_assets,
        'artMissingOps': art_missing_ops,
        'bgDiff': bg_diffs,
        'portraitPresenceDiff': pt_presence_diffs,
        'spriteListDiff': sprite_list_diffs,
        'cgWithPortraitOverlap': cg_with_sprite,
        'duplicateSpriteLines': dup_sprite_lines,
        'nonVisualDiffsVs037': non_visual_diffs,
        'spriteCounts': dict(sorted(sprite_counts.items())),
        'samples': after_samples,
    }

    report = {
        'result': 'passed' if all(after[k] == 0 for k in [
            'missingArtCount', 'artMissingOps', 'bgDiff', 'portraitPresenceDiff',
            'spriteListDiff', 'cgWithPortraitOverlap', 'duplicateSpriteLines', 'nonVisualDiffsVs037',
        ]) else 'failed',
        'before': {
            'version': '0.3.7',
            'missingArtCount': before['missingArtCount'],
            'missingEventFiles': before['missingEventFiles'],
            'artMissingOps': before['counts'].get('artMissingOps', 0),
            'bgDiff': before['counts'].get('bgDiff', 0),
            'portraitPresenceDiff': before['counts'].get('portraitPresenceDiff', 0),
            'multiCharMissingExtraSprites': before['counts'].get('multiCharMissingExtraSprites', 0),
            'bgDiffBreakdown': before['bgDiffBreakdown'],
            'portraitDiffBreakdown': before['portraitDiffBreakdown'],
            'rootCauses': before['rootCauses'],
            'samples': before['samples'][:25],
        },
        'after': after,
        'coordTable': pmap['coordTable'],
    }
    (R / 'reports/visual-audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf8')
    print(json.dumps({
        'result': report['result'],
        'before': {k: report['before'][k] for k in ['missingArtCount', 'artMissingOps', 'bgDiff', 'portraitPresenceDiff', 'multiCharMissingExtraSprites']},
        'after': {k: report['after'][k] for k in ['missingArtCount', 'artMissingOps', 'bgDiff', 'portraitPresenceDiff', 'spriteListDiff', 'cgWithPortraitOverlap', 'duplicateSpriteLines', 'nonVisualDiffsVs037', 'imageAssets', 'portraitAssets', 'galleryGroups']},
    }, ensure_ascii=False, indent=2))
    assert report['result'] == 'passed', 'Visual audit failed!'
    return report


def audit_package():
    m = json.loads((R / 'src/manifest.json').read_text('utf8'))
    f = R / 'dist' / f'{m["package"]}.debug.{m["versionName"]}.rpk'
    report = audit_rpk(f)
    assert report['bytes'] <= 25000000, f'Package exceeds 25MB: {report["bytes"]}'
    with zipfile.ZipFile(f) as z:
        assert json.loads(z.read('manifest-watch.json')) == m, 'manifest-watch.json mismatch'
        expected = {str(p.relative_to(R / 'src')).replace('\\', '/') for p in (R / 'src/common').rglob('*') if p.is_file() and p.suffix != '.js'}
        actual = {n for n in z.namelist() if n.startswith('common/') and not n.endswith('/')}
        assert actual == expected, (actual - expected, expected - actual)
        for n in actual:
            assert (R / 'src' / n).read_bytes() == z.read(n), f'Byte mismatch: {n}'
        assert not any(n.lower().endswith(('.xp3', '.scn', '.tlg', '.exe', '.dll', '.pem', '.key', '.ogg', '.wmv')) for n in z.namelist())
        cat = json.loads((R / 'converted/catalog.json').read_text('utf8'))
        allowed = (
            {v.replace('/common/', '') for v in cat.get('assets', {}).values() if str(v).startswith('/common/')}
            | {'logo.png', 'ui/logo.png', 'ui/title.jpg', 'ui/transparent.png', 'images/black.jpg'}
            | {str(x.relative_to(R / 'src/common')).replace('\\', '/') for x in (R / 'src/common/ui2').glob('*') if x.suffix in ('.png', '.jpg')}
        )
        images = {n[7:] for n in actual if n.endswith(('.png', '.jpg'))}
        assert images == allowed, (images - allowed, allowed - images)
        for name in images:
            im = Image.open(io.BytesIO(z.read('common/' + name)))
            im.load()
            assert im.width <= 432 and im.height <= (514 if name.startswith('ui2/') else 286), (name, im.size)
        icon = Image.open(io.BytesIO(z.read('common/logo.png')))
        assert icon.size == (192, 192) and icon.mode == 'RGBA'
        assert all(icon.getpixel(pt)[3] == 0 for pt in [(0, 0), (0, 191), (191, 0), (191, 191)])
        cmap = TTFont(io.BytesIO(z.read('common/watch.otf'))).getBestCmap()
        text = ''.join(p.read_text('utf8') for p in (R / 'src').rglob('*') if p.is_file() and p.suffix in {'.ux', '.js', '.txt', '.json'})
        missing_glyphs = sorted({c for c in text if not c.isspace() and ord(c) >= 32 and ord(c) not in cmap})
        assert not missing_glyphs, ('Missing glyphs', missing_glyphs[:20])
        report.update({
            'result': 'passed',
            'reviewedImageFiles': len(images),
            'circularIcon': True,
            'completeFontCoverage': True,
            'saveSlots': 30,
            'packageName': m['package'],
            'version': m['versionName'],
            'versionCode': m['versionCode'],
            'physicalDeviceTested': False,
        })
    (R / 'reports/package-audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--package', action='store_true')
    args = p.parse_args()
    audit_visual_and_invariance()
    if args.package:
        audit_package()


if __name__ == '__main__':
    main()
