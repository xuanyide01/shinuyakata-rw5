"""Ensure every stage/event image referenced by reports/visual-truth.json exists.

Preserves all existing src/common/images/*.jpg files byte-for-byte (no unnecessary
recompression) and only converts missing files (e.g. ev10j.png -> event_ev10j.jpg).
Strictly read-only for D:/codex/移植项目/shinuyakata-rw5/可调用资源.
"""
from pathlib import Path
import json
import re
from PIL import Image

R = Path(__file__).resolve().parents[1]
REF = Path(r'D:\codex\移植项目\shinuyakata-rw5')
LIB_IMG = REF / '可调用资源' / 'images'
OUT = R / 'src/common/images'
OUT.mkdir(parents=True, exist_ok=True)
W, H = 432, 243
QUALITY = 62
CANDIDATES = ['data/bgimage', 'evimage', 'patch', 'data/main', 'data']


def find_image(name):
    for folder in CANDIDATES:
        p = LIB_IMG / folder / (name + '.png')
        if p.exists():
            return p
    hits = list(LIB_IMG.rglob(name + '.png'))
    return hits[0] if hits else None


def slug(kind, f):
    s = re.sub(r'[^0-9A-Za-z\u3040-\u30ff\u4e00-\u9fff]+', '_', f)
    return f'{kind}_{s}'[:60]


def to_watch(src):
    im = Image.open(src).convert('RGBA')
    im.thumbnail((W, H), Image.Resampling.LANCZOS)
    bg = Image.new('RGB', (im.width, im.height), (0, 0, 0))
    bg.paste(im, mask=im.getchannel('A'))
    return bg


def main():
    truth = json.loads((R / 'reports/visual-truth.json').read_text('utf8'))
    amap_path = R / 'converted/asset-map.json'
    amap = json.loads(amap_path.read_text('utf8'))
    assets = dict(amap.get('assets', {}))
    mapping = dict(amap.get('map', {}))

    if 'black' not in assets or not (R / 'src' / assets['black'].lstrip('/')).exists():
        Image.new('RGB', (W, H), (0, 0, 0)).save(OUT / 'bg_black.jpg', 'JPEG', quality=80)
        assets['black'] = '/common/images/bg_black.jpg'

    missing = []
    added = []
    for kind, files in [('stage', truth['stageFiles']), ('event', truth['eventFiles'])]:
        for f in files:
            key = f'{kind}:{f}:{{}}'
            if f.lower() in ('black', '', 'none'):
                mapping[key] = 'black'
                continue
            aid = slug(kind, f)
            dest = OUT / (aid + '.jpg')
            if not dest.exists():
                src = find_image(f)
                if not src:
                    missing.append(key)
                    continue
                to_watch(src).save(dest, 'JPEG', quality=QUALITY, optimize=True)
                added.append({'kind': kind, 'file': f, 'assetId': aid, 'bytes': dest.stat().st_size})
            assets[aid] = '/common/images/' + aid + '.jpg'
            mapping[key] = aid

    out_obj = {
        'assets': assets,
        'map': mapping,
        'missing': missing,
        'bytes': sum(p.stat().st_size for p in OUT.glob('*.jpg')),
    }
    amap_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=1), 'utf8')
    print(json.dumps({
        'images': len(assets),
        'added': added,
        'missing': len(missing),
        'totalMB': round(out_obj['bytes'] / 1e6, 2),
    }, ensure_ascii=False))
    if missing:
        raise SystemExit(f'Missing art files: {missing}')


if __name__ == '__main__':
    main()
