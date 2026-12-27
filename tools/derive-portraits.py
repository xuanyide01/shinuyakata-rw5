"""Generate PC-exact per-level watch portraits & coordinates from reports/visual-truth.json.

Projects every sprite in every frame using the exact KiriKiri StandImage.tjs + world.tjs
affine transformation onto the 432x243 watch scene (scale k = 432/1280 = 243/720 = 0.3375).
NO artificial left >= 0 clamping or character pushing: edge characters clip naturally at
.art (overflow: hidden), matching the PC game layout pixel-for-pixel.
"""
from pathlib import Path
import collections
import json
import shutil
import time
from PIL import Image

from prepare_portraits import (
    SCALE_K,
    compose_pc_level,
    pc_level_for_zpos,
    portrait_asset_id,
)

R = Path(__file__).resolve().parents[1]
OUT = R / 'src/common/portraits'
OUT.mkdir(parents=True, exist_ok=True)


def save_quantized(im, dest, colors=255):
    im.quantize(
        colors=colors,
        method=Image.Quantize.FASTOCTREE,
        dither=Image.Dither.NONE,
    ).save(dest, 'PNG', optimize=True)


def main():
    t0 = time.time()
    truth = json.loads((R / 'reports/visual-truth.json').read_text('utf8'))

    # Collect all distinct (char, pose, dress, face, l_idx, lz, lname) actually rendered
    needed = {}
    for fr in truth['frames'].values():
        for sp in fr['sprites'][:4]:
            l_idx, lz, lname = pc_level_for_zpos(sp['zpos'])
            key = (sp['char'], sp['pose'], sp['dress'], sp['face'], lname)
            if key not in needed:
                needed[key] = (l_idx, lz, lname)

    # Verify zero ID collisions
    seen_aids = {}
    for key in needed:
        ch, pose, dress, face, lname = key
        aid = portrait_asset_id(ch, pose, dress, face, lname)
        assert aid not in seen_aids, f'Collision: {aid} <- {seen_aids[aid]} vs {key}'
        seen_aids[aid] = key

    print(f'Generating {len(needed)} PC-exact per-level portraits...', flush=True)
    temp_dir = R / 'reports/_portrait_stage'
    if temp_dir.exists():
        shutil.rmtree(temp_dir)
    temp_dir.mkdir(parents=True)

    metas = {}
    failures = []
    level_bytes = collections.Counter()
    level_counts = collections.Counter()
    raw_images_L1 = {}

    for i, key in enumerate(sorted(needed)):
        ch, pose, dress, face, lname = key
        l_idx, lz, _ = needed[key]
        aid = portrait_asset_id(ch, pose, dress, face, lname)
        im, meta = compose_pc_level(ch, pose, dress, face, l_idx, lz, lname)
        if im is None:
            failures.append({'key': list(key), 'reason': meta})
            continue
        dest = temp_dir / (aid + '.png')
        save_quantized(im, dest, colors=255)
        sz = dest.stat().st_size
        level_bytes[lname] += sz
        level_counts[lname] += 1
        metas[key] = {'aid': aid, **meta}
        if lname == '1':
            raw_images_L1[aid] = im
        if (i + 1) % 100 == 0:
            print(f'  {i+1}/{len(needed)} ({time.time()-t0:.1f}s)', flush=True)

    assert not failures, f'Portrait compose failures: {failures[:10]}'

    total_bytes = sum(level_bytes.values())
    # Reserve ~7.5 MB for images (6.33 MB) + story/fonts/ui/meta -> keep portraits <= 15.0 MB (total RPK <= 23 MB)
    recompressed = False
    if total_bytes > 14_500_000:
        print(f'Portraits {total_bytes/1e6:.2f} MB > 14.5 MB cap; quantizing _L1 close-ups to 128 colors...', flush=True)
        for aid, im in raw_images_L1.items():
            dest = temp_dir / (aid + '.png')
            old_sz = dest.stat().st_size
            save_quantized(im, dest, colors=128)
            level_bytes['1'] += dest.stat().st_size - old_sz
        total_bytes = sum(level_bytes.values())
        recompressed = True
    if total_bytes > 15_500_000:
        print(f'Portraits {total_bytes/1e6:.2f} MB > 15.5 MB cap; quantizing _L2 to 160 colors and _L1 to 96 colors...', flush=True)
        for key, m in metas.items():
            ch, pose, dress, face, lname = key
            if lname not in ('1', '2'):
                continue
            dest = temp_dir / (m['aid'] + '.png')
            old_sz = dest.stat().st_size
            with Image.open(dest).convert('RGBA') as im_q:
                save_quantized(im_q, dest, colors=96 if lname == '1' else 160)
            level_bytes[lname] += dest.stat().st_size - old_sz
        total_bytes = sum(level_bytes.values())
        recompressed = True

    # Atomically swap OUT directory
    for old_png in OUT.glob('*.png'):
        old_png.unlink()
    for new_png in temp_dir.glob('*.png'):
        shutil.move(str(new_png), str(OUT / new_png.name))
    shutil.rmtree(temp_dir)

    # Compute exact per-frame coordinates (NO clamping, NO pushing!)
    frame_sprites = {}
    legacy_map = {}
    sprite_counts = collections.Counter()
    for fkey, fr in truth['frames'].items():
        laid_out = []
        for sp in fr['sprites'][:4]:
            _, _, lname = pc_level_for_zpos(sp['zpos'])
            key = (sp['char'], sp['pose'], sp['dress'], sp['face'], lname)
            m = metas[key]
            cam = 100.0 / (100.0 + float(sp['zpos']))
            left = int(round(m['baseLeftWatch'] + float(sp['xpos']) * cam * SCALE_K))
            top = int(round(m['baseTopWatch'] - float(sp['ypos']) * cam * SCALE_K))
            laid_out.append([m['aid'], m['w'], m['h'], left, top])
        sprite_counts[len(laid_out)] += 1
        if laid_out:
            frame_sprites[fkey] = laid_out
            legacy_map[fkey] = laid_out[-1][0]

    assets = {m['aid']: '/common/portraits/' + m['aid'] + '.png' for m in metas.values()}
    coord_table = {
        'mode': 'pc-exact-affine-projection',
        'origCanvas': [1280, 720],
        'watchScene': [432, 243],
        'watchBgArea': {'left': 0, 'top': 0, 'width': 432, 'height': 243},
        'scaleK': SCALE_K,
        'clipping': 'overflow: hidden on .art (no artificial left>=0 clamping)',
        'formula': {
            'zres': '100 / (100 + zpos) * 100',
            'level': 'zres<=50 -> _3 (奥), zres<=100 -> _2 (前/中), zres<=150 -> _1 (手前), else _0',
            'ox_base': '640 + xoffset * (levelZoom/100) + leveloffset[l][0] - pageW_L/2',
            'oy_base': '360 + yoffset * (levelZoom/100) - leveloffset[l][1] - pageH_L/2',
            'crop': 'y in [0, 720] PC viewport, then tight alpha bbox, scaled by k=0.3375',
            'left': 'round(baseLeftWatch + xpos * (100/(100+zpos)) * 0.3375)',
            'top': 'round(baseTopWatch - ypos * (100/(100+zpos)) * 0.3375)',
        },
        'levels': {k: {'count': level_counts[k], 'bytes': level_bytes[k]} for k in sorted(level_counts)},
    }
    out_obj = {
        'schema': 3,
        'assets': assets,
        'map': legacy_map,
        'frames': frame_sprites,
        'coordTable': coord_table,
        'failures': [],
        'portraits': len(assets),
        'bytes': total_bytes,
    }
    (R / 'converted/portrait-map.json').write_text(
        json.dumps(out_obj, ensure_ascii=False, indent=1), 'utf8'
    )
    print(json.dumps({
        'portraits': len(assets),
        'levelCounts': dict(sorted(level_counts.items())),
        'levelMB': {k: round(v / 1e6, 2) for k, v in sorted(level_bytes.items())},
        'totalMB': round(total_bytes / 1e6, 2),
        'recompressed': recompressed,
        'mappedFrames': len(frame_sprites),
        'spriteCounts': dict(sorted(sprite_counts.items())),
        'elapsedSec': round(time.time() - t0, 1),
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
