"""Extract line-by-line visual ground truth from KiriKiri scn.json (env at t[5], showmode & 1).

Outputs:
  - reports/visual-truth.json
  - reports/visual-audit-before.json (0.3.7 baseline vs ground truth)

Strictly read-only for D:/codex/移植项目/shinuyakata-rw5/可调用资源.
"""
from pathlib import Path
import collections
import json
import re

R = Path(__file__).resolve().parents[1]
REF = Path(r'D:\codex\移植项目\shinuyakata-rw5')
LIB = REF / '可调用资源'
LAYOUT_BROKEN_PATCH = {'s304_1.txt'}

# From patch/envinit.tjs.utf8.txt ("positions")
POS_XPOS_FALLBACK = {
    '左800': -800, '左750': -750, '左700': -700, '左650': -650, '左600': -600,
    '左550': -550, '左500': -500, '左450': -450, '左端': -450, '左400': -400,
    '左外': -400, '左350': -350, '左300': -300, '左前': -300, '左': -400,
    '左手前': -300, '左250': -250, '左200': -200, '左大': -180, '左150': -150,
    '左中': -150, '左100': -100, '左50': -50, '中': 0,
    '右50': 50, '右100': 100, '右150': 150, '右中': 150, '右大': 180,
    '右200': 200, '右250': 250, '右': 400, '右手前': 300, '右前': 300,
    '右300': 300, '右350': 350, '右400': 400, '右外': 400, '右450': 450,
    '右端': 450, '右500': 500, '右550': 550, '右600': 600, '右650': 650,
    '右700': 700, '右750': 750, '右800': 800, '右奥': 500, '左奥': -500,
}


def canonical(storage, index):
    return 'n_' + storage[:-4].replace('-', '_') + '_' + str(index)


def slug_art(kind, f):
    if not f or f.lower() in ('black', 'none'):
        return 'black'
    s = re.sub(r'[^0-9A-Za-z\u3040-\u30ff\u4e00-\u9fff]+', '_', f)
    return f'{kind}_{s}'[:60]


def safe_num(v, fallback=0.0):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return fallback
    return fallback


def parse_actions(action_list):
    out = {}
    for item in (action_list or []):
        if isinstance(item, list) and len(item) >= 2:
            out[item[0]] = item[1]
    return out


def build_coord_table():
    """Original 1280x720 / KAGEX world coords -> Watch 432x286 scene area."""
    rows = []
    for label, zpos, target_h in [('奥', 100.0, 186), ('前/中', 0.0, 254), ('手前', -33.3333, 272)]:
        cam_scale = 100.0 / (100.0 + zpos)
        for xpos in [-600, -400, -300, -200, 0, 200, 300, 400, 600]:
            watch_cx = round(216.0 + xpos * cam_scale * (432.0 / 1280.0), 1)
            rows.append({
                'level': label,
                'origZpos': round(zpos, 2),
                'cameraScale': round(cam_scale, 3),
                'origXpos': xpos,
                'watchCenterX': watch_cx,
                'watchTargetHeight': target_h,
                'watchBottomY': 286,
            })
    return {
        'origCanvas': [1280, 720],
        'watchScene': [432, 286],
        'watchBgArea': {'left': 0, 'top': 21, 'width': 432, 'height': 243},
        'formula': {
            'cameraScale': '100.0 / (100.0 + zpos)',
            'watchCenterX': '216.0 + xpos * cameraScale * (432.0 / 1280.0)',
            'heightByZpos': 'zpos>=50 -> 186; -10<=zpos<50 -> 254; zpos<-10 -> 272 (scaled by relative character stature)',
            'top': '286 - height (clamped >= 0)',
            'left': 'clamp(round(watchCenterX - width / 2), 0, max(0, 432 - width))',
        },
        'samples': rows,
    }


def main():
    lib_cat = json.loads((LIB / 'resource_catalog.json').read_text('utf8'))
    effective = {}
    for row in lib_cat['resources']:
        if row['kind'] != 'json' or not re.search(r'/s\d[^/]*\.txt\.scn$', row['originalPath']):
            continue
        name = Path(row['originalPath']).name[:-4].lower()
        if name in LAYOUT_BROKEN_PATCH and row['originalPath'].startswith('patch/'):
            continue
        if name not in effective or row['originalPath'].startswith('patch/'):
            effective[name] = row

    frames = {}
    stage_files = set()
    event_files = set()
    char_keys = set()
    unexpected_showmodes = []
    anim_xpos_fallbacks = 0
    stats = collections.Counter()

    for name, row in sorted(effective.items()):
        obj = json.loads((LIB / row['path']).read_text('utf-8-sig'))
        for si, s in enumerate(obj.get('scenes', [])):
            sid = canonical(name, si)
            prev_slot_xpos = {}
            for i, t in enumerate(s.get('texts', [])):
                stats['totalLines'] += 1
                assert len(t) > 5 and isinstance(t[5], dict), f'Missing env at t[5]: {name}[{si}][{i}]'
                env = t[5]
                stage_file = None
                event_file = None
                stage_on = False
                event_on = False
                sprites_by_slot = {}
                layer_order = []

                for layer in env.get('data', []):
                    if not isinstance(layer, list) or len(layer) < 3 or not isinstance(layer[2], dict):
                        continue
                    lname, kind, d = layer[0], layer[1], layer[2]
                    sm = d.get('showmode')
                    if kind in ('stage', 'event', 'character', 'layer', 'cinesco', 'cdowncls'):
                        if sm not in (0, 3):
                            unexpected_showmodes.append((name, si, i, lname, kind, sm))
                    if sm is None or (sm & 1) == 0:
                        continue
                    rd = d.get('redraw') if isinstance(d.get('redraw'), dict) else {}
                    img = rd.get('imageFile') if isinstance(rd.get('imageFile'), dict) else {}
                    f = str(img.get('file') or '')
                    if kind == 'stage':
                        stage_on = True
                        if f:
                            stage_file = f
                    elif kind == 'event':
                        event_on = True
                        if f:
                            event_file = f
                    elif kind == 'character':
                        pos_name = rd.get('posName') or ''
                        if pos_name == '顔':
                            stats['faceWindowIgnored'] += 1
                            continue
                        opts = img.get('options') or {}
                        act = parse_actions(d.get('action'))
                        raw_xpos = act.get('xpos')
                        if isinstance(raw_xpos, (int, float, str)):
                            xpos = safe_num(raw_xpos, 0.0)
                        else:
                            # e.g. [{'handler': 'wait'}] animation object
                            if raw_xpos is not None:
                                anim_xpos_fallbacks += 1
                            xpos = prev_slot_xpos.get(lname, float(POS_XPOS_FALLBACK.get(pos_name, 0)))
                        prev_slot_xpos[lname] = xpos
                        ypos = safe_num(act.get('ypos'), 0.0)
                        zpos = safe_num(act.get('zpos'), 0.0)
                        order = safe_num(act.get('order'), 0.0)
                        ch = f[:-6] if f.endswith('.stand') else f
                        pose = opts.get('pose') or '基本'
                        dress = opts.get('dress') or ''
                        face = opts.get('face') or ''
                        if lname not in sprites_by_slot:
                            layer_order.append(lname)
                        else:
                            stats['slotUpdatedInPlace'] += 1
                        sprites_by_slot[lname] = {
                            'slot': lname,
                            'char': ch,
                            'pose': pose,
                            'dress': dress,
                            'face': face,
                            'xpos': round(xpos, 1),
                            'ypos': round(ypos, 1),
                            'zpos': round(zpos, 2),
                            'order': round(order, 1),
                            'posName': pos_name,
                        }

                # Determine effective visual background and stage sprites
                if event_on and event_file:
                    bg_kind = 'event'
                    bg_file = event_file
                    bg_id = slug_art('event', event_file)
                    event_files.add(event_file)
                    visible_sprites = []
                    stats['eventFrames'] += 1
                    if sprites_by_slot:
                        stats['spritesHiddenByEvent'] += 1
                elif stage_on and stage_file:
                    bg_kind = 'stage'
                    bg_file = stage_file
                    bg_id = slug_art('stage', stage_file)
                    stage_files.add(stage_file)
                    visible_sprites = list(sprites_by_slot.values())
                    stats['stageFrames'] += 1
                else:
                    bg_kind = 'black'
                    bg_file = 'black'
                    bg_id = 'black'
                    visible_sprites = list(sprites_by_slot.values())
                    stats['blackFrames'] += 1

                # Sort back-to-front: higher zpos is further away; lower order is behind
                visible_sprites.sort(key=lambda sp: (-sp['zpos'], sp['order'], sp['slot']))
                for sp in visible_sprites:
                    char_keys.add((sp['char'], sp['pose'], sp['dress'], sp['face']))
                if len(visible_sprites) == 0:
                    stats['spriteCount0'] += 1
                elif len(visible_sprites) == 1:
                    stats['spriteCount1'] += 1
                else:
                    stats['spriteCountMulti'] += 1
                    stats[f'spriteCount{len(visible_sprites)}'] += 1

                frames[f'{sid}:{i}'] = {
                    'bgKind': bg_kind,
                    'bgFile': bg_file,
                    'bg': bg_id,
                    'sprites': visible_sprites,
                }

    assert not unexpected_showmodes, f'Unexpected showmode values: {unexpected_showmodes[:10]}'

    # Save visual truth
    truth = {
        'schema': 1,
        'scripts': len(effective),
        'scenes': len({k.rsplit(':', 1)[0] for k in frames}),
        'totalLines': len(frames),
        'stageFiles': sorted(stage_files),
        'eventFiles': sorted(event_files),
        'uniqueCharKeys': [list(k) for k in sorted(char_keys)],
        'animXposFallbacks': anim_xpos_fallbacks,
        'stats': dict(stats),
        'coordTable': build_coord_table(),
        'frames': frames,
    }
    truth_path = R / 'reports/visual-truth.json'
    truth_path.parent.mkdir(parents=True, exist_ok=True)
    truth_path.write_text(json.dumps(truth, ensure_ascii=False, separators=(',', ':')), 'utf8')

    # Compare 0.3.7 baseline against ground truth
    rcat = json.loads((R / 'converted/catalog.json').read_text('utf8'))
    amap = json.loads((R / 'converted/asset-map.json').read_text('utf8'))
    ops037 = {}
    for sc in rcat['scenes']:
        ck = sc.get('chapterKey')
        if not ck:
            continue
        for op in json.loads((R / 'src/common/story' / sc['file']).read_text('utf8')):
            if op['type'] == 'text' and 'sourceStart' in op:
                ops037[(ck, op['sourceStart'])] = op

    stage_in_037 = {k.split(':')[1] for k in amap['map'] if k.startswith('stage:')}
    event_in_037 = {k.split(':')[1] for k in amap['map'] if k.startswith('event:')}
    missing_stage_037 = sorted(stage_files - stage_in_037)
    missing_event_037 = sorted(event_files - event_in_037)

    before_stats = collections.Counter()
    bg_diff_kinds = collections.Counter()
    pt_diff_kinds = collections.Counter()
    diff_samples = []

    for fkey, exp in frames.items():
        sid, idx_str = fkey.rsplit(':', 1)
        idx = int(idx_str)
        op = ops037.get((sid, idx))
        if not op:
            before_stats['missingOp'] += 1
            continue
        cur_bg = op.get('background', '')
        cur_pt = op.get('portrait', '')
        if op.get('artMissing'):
            before_stats['artMissingOps'] += 1
        if cur_bg != exp['bg']:
            before_stats['bgDiff'] += 1
            if cur_bg.startswith('event_') and exp['bgKind'] == 'stage':
                k = 'stale_cg_hiding_stage'
            elif cur_bg.startswith('stage_') and exp['bgKind'] == 'event':
                k = 'missing_or_late_cg'
            elif cur_bg.startswith('event_') and exp['bgKind'] == 'event':
                k = 'wrong_cg_variant'
            elif cur_bg.startswith('stage_') and exp['bgKind'] == 'stage':
                k = 'wrong_stage'
            elif cur_bg == 'black' and exp['bg'] != 'black':
                k = 'black_instead_of_art'
            elif cur_bg != 'black' and exp['bg'] == 'black':
                k = 'art_instead_of_black'
            else:
                k = 'other'
            bg_diff_kinds[k] += 1
            if len(diff_samples) < 50:
                diff_samples.append({
                    'key': fkey, 'type': 'bg:' + k,
                    'curBg': cur_bg, 'expBg': exp['bg'],
                    'curPt': cur_pt, 'expSprites': len(exp['sprites']),
                })
        exp_has_pt = len(exp['sprites']) > 0
        cur_has_pt = bool(cur_pt)
        if cur_has_pt != exp_has_pt:
            before_stats['portraitPresenceDiff'] += 1
            if cur_has_pt and not exp_has_pt:
                pk = 'ghost_portrait_on_cg' if exp['bgKind'] == 'event' else 'ghost_portrait_should_be_hidden'
            else:
                pk = 'missing_portrait_due_to_stale_cg' if cur_bg.startswith('event_') else 'missing_portrait'
            pt_diff_kinds[pk] += 1
            if len(diff_samples) < 50:
                diff_samples.append({
                    'key': fkey, 'type': 'pt:' + pk,
                    'curBg': cur_bg, 'expBg': exp['bg'],
                    'curPt': cur_pt, 'expSprites': len(exp['sprites']),
                })
        elif len(exp['sprites']) >= 2:
            before_stats['multiCharMissingExtraSprites'] += 1

    before_report = {
        'baselineVersion': '0.3.7',
        'totalLines': len(frames),
        'missingStageFiles': missing_stage_037,
        'missingEventFiles': missing_event_037,
        'missingArtCount': len(missing_stage_037) + len(missing_event_037),
        'counts': dict(before_stats),
        'bgDiffBreakdown': dict(bg_diff_kinds),
        'portraitDiffBreakdown': dict(pt_diff_kinds),
        'rootCauses': [
            'tools/build-story.py:135 & tools/derive-portraits.py:53 read t[-1] instead of t[5] (6502 lines with len==9 lost env)',
            'tools/build-story.py:139-156 treated showmode==0 event/stage presence as visible (3065 stale CG, 74 blacked-out stage, 43 false artMissing)',
            'tools/derive-portraits.py:55-68 revived hidden characters (showmode==0) via elif layer[0] in known (767 ghost portraits)',
            'tools/derive-portraits.py ignored posName==顔 msgwin face filter',
            'index.ux had single portrait slot while 4627 frames have 2-4 simultaneous stage sprites',
            'prepare_portraits.py had 12 slug collisions, wrong blood pose priority, wrong canvas parse, layer order/dedup and negative offset bugs',
        ],
        'samples': diff_samples,
    }
    (R / 'reports/visual-audit-before.json').write_text(
        json.dumps(before_report, ensure_ascii=False, indent=2), 'utf8'
    )
    print(json.dumps({
        'truthLines': len(frames),
        'stageFiles': len(stage_files),
        'eventFiles': len(event_files),
        'uniqueCharKeys': len(char_keys),
        'animXposFallbacks': anim_xpos_fallbacks,
        'missingArt037': before_report['missingArtCount'],
        'missingEvent037': missing_event_037,
        'counts037': dict(before_stats),
        'bgDiff037': dict(bg_diff_kinds),
        'ptDiff037': dict(pt_diff_kinds),
        'stats': dict(stats),
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
