"""PC-exact STAND portrait composer (StandImage.tjs + world.tjs + standlevel.tjs).

Projects each (character, pose, dress, face, level) from the original 1280x720 PC viewport
directly to the 432x243 watch scene at exact uniform scale k = 432/1280 = 243/720 = 0.3375.
"""
import math
import re
import zlib
from pathlib import Path
from PIL import Image

R = Path(__file__).resolve().parents[1]
REF = Path(r'D:\codex\移植项目\shinuyakata-rw5')
RAW = REF / '原始资源解码'
LIBTXT = REF / '可调用资源' / 'text'
LIBIMG = REF / '可调用资源' / 'images' / 'fgimage'
OUT = R / 'src/common/portraits'

PC_W = 1280.0
PC_H = 720.0
WATCH_W = 432
WATCH_H = 243
SCALE_K = WATCH_W / PC_W  # 0.3375 exact (== 243 / 720)
LEVELS = [(50.0, '3'), (100.0, '2'), (150.0, '1'), (200.0, '0')]
FW_DIGITS = str.maketrans('０１２３４５６７８９', '0123456789')

_stand_cache = {}
_table_cache = {}
_info_cache = {}


def slug(s):
    s = (s or '').translate(FW_DIGITS).replace('々', 'n')
    return re.sub(r'[^0-9A-Za-z\u3040-\u30ff\u4e00-\u9fff]+', '_', s)[:40]


def pc_level_for_zpos(zpos):
    zres = 100.0 / (100.0 + float(zpos)) * 100.0
    for idx, (lz, lname) in enumerate(LEVELS):
        if zres <= lz + 1e-6:
            return idx, lz, lname
    return 3, 200.0, '0'


def split_tjs_array(text):
    out = []
    pos = 0
    while True:
        k = text.find('%[', pos)
        if k < 0:
            break
        i = k + 2
        depth = 1
        start = i
        while i < len(text):
            c = text[i]
            if c == '[':
                depth += 1
            elif c == ']':
                depth -= 1
                if depth == 0:
                    out.append(text[start:i])
                    break
            i += 1
        pos = i + 1
    return out


def stand_entries(character):
    if character in _stand_cache:
        return _stand_cache[character]
    p = LIBTXT / 'patch' / f'{character}.stand.utf8.txt'
    if not p.exists():
        p = LIBTXT / 'fgimage' / f'{character}.stand.utf8.txt'
    if not p.exists():
        _stand_cache[character] = []
        return []
    entries = []
    for body in split_tjs_array(p.read_text('utf8')):
        name = re.search(r'"name"\s*=>\s*"([^"]*)"', body)
        fn = re.search(r'"filename"\s*=>\s*"([^"]*)"', body)
        xo = re.search(r'"xoffset"\s*=>\s*int\s+(-?\d+)', body)
        yo = re.search(r'"yoffset"\s*=>\s*int\s+(-?\d+)', body)
        lo = re.findall(r'\[\s*int\s+(-?\d+)\s*,\s*int\s+(-?\d+)\s*\]', body)
        if name and fn:
            entries.append({
                'pose': name.group(1),
                'base': fn.group(1),
                'xoffset': int(xo.group(1)) if xo else 0,
                'yoffset': int(yo.group(1)) if yo else 0,
                'leveloffset': [(int(a), int(b)) for a, b in lo],
            })
    _stand_cache[character] = entries
    return entries


def layer_table(base, level_name='0'):
    key = (base, level_name)
    if key in _table_cache:
        return _table_cache[key]
    p = RAW / 'fgimage' / f'{base}_{level_name}.txt'
    if not p.exists():
        hits = list((RAW / 'fgimage').rglob(f'{base}_{level_name}.txt'))
        if not hits:
            _table_cache[key] = (None, None)
            return None, None
        p = hits[0]
    b = p.read_bytes()
    i = b.find(b'\x78\x9c')
    if i < 0:
        _table_cache[key] = (None, None)
        return None, None
    lines = [l for l in zlib.decompress(b[i:]).decode('utf-16-le').splitlines() if l.strip()]
    header = lines[0].lstrip('#').split('\t')
    rows = []
    for row_idx, line in enumerate(lines[2:]):
        cells = line.split('\t')
        if len(cells) < len(header):
            continue
        row = dict(zip(header, cells))
        row['_row_idx'] = row_idx
        rows.append(row)
    nums = [int(x) for x in lines[1].split('\t') if x.strip().isdigit()]
    canvas_wh = (nums[0], nums[1]) if len(nums) >= 2 else (3543, 6200)
    _table_cache[key] = (rows, canvas_wh)
    return rows, canvas_wh


def info(base):
    if base in _info_cache:
        return _info_cache[base]
    p = LIBTXT / 'patch' / f'{base}_info.txt.utf8.txt'
    if not p.exists():
        p = LIBTXT / 'fgimage' / f'{base}_info.txt.utf8.txt'
    if not p.exists():
        _info_cache[base] = None
        return None
    dress, face = [], []
    for line in p.read_text('utf8').splitlines():
        cells = line.split('\t')
        if cells and cells[0] == 'dress' and len(cells) >= 5:
            dress.append((cells[1].strip(), cells[4].strip()))
        elif cells and cells[0] == 'face' and len(cells) >= 4:
            face.append((cells[1].strip(), cells[3].strip()))
    _info_cache[base] = {'dress': dress, 'face': face}
    return _info_cache[base]


def pick_base(character, pose, dress):
    entries = stand_entries(character)
    if dress:
        for want in (pose + '・' + dress, pose):
            for e in entries:
                if e['pose'] == want:
                    return e
    else:
        for e in entries:
            if e['pose'] == pose:
                return e
    for e in entries:
        if e['pose'].startswith(pose):
            return e
    return entries[0] if entries else None


def alpha_composite_offset(dst, src, x, y):
    sx0 = max(0, -x)
    sy0 = max(0, -y)
    dx0 = max(0, x)
    dy0 = max(0, y)
    w = min(src.width - sx0, dst.width - dx0)
    h = min(src.height - sy0, dst.height - dy0)
    if w <= 0 or h <= 0:
        return False
    crop = src.crop((sx0, sy0, sx0 + w, sy0 + h)) if (sx0, sy0, w, h) != (0, 0, src.width, src.height) else src
    dst.alpha_composite(crop, (dx0, dy0))
    return True


def compose_pc_level(character, pose, dress, face, l_idx, level_zoom, level_name):
    """Compose a single (key, level) cropped to PC vertical viewport [0, 720] and scaled to watch.

    Returns (watch_img, meta_dict) or (None, reason_str).
    """
    e = pick_base(character, pose, dress)
    if not e:
        return None, 'no-stand'
    rows, canvas_wh = layer_table(e['base'], level_name)
    meta = info(e['base'])
    used_level = level_name
    if not rows:
        rows, canvas_wh = layer_table(e['base'], '0')
        used_level = '0'
    if not rows or not meta:
        return None, 'no-table'

    dl = [l for n, l in meta['dress'] if n == dress] or ([meta['dress'][0][1]] if meta['dress'] else [])
    fl = [l for n, l in meta['face'] if n == face] or ([meta['face'][0][1]] if meta['face'] else [])
    want = dl + fl
    if not want:
        return None, 'no-match'

    byname = {r['name'].strip(): r for r in rows}
    seen_ids = set()
    selected = []
    for name in want:
        r = byname.get(name)
        if not r or r['layer_id'] in seen_ids:
            continue
        seen_ids.add(r['layer_id'])
        selected.append(r)
    selected.sort(key=lambda r: -r['_row_idx'])  # PSD bottom-to-top

    pw, ph = canvas_wh
    # Compute canvas origin on 1280x720 PC screen at xpos=0, ypos=0, zres=level_zoom
    cam = level_zoom / 100.0
    lo = e['leveloffset']
    if lo:
        lx, ly = lo[l_idx] if l_idx < len(lo) else lo[-1]
    else:
        lx, ly = 0, 0

    if used_level == level_name:
        s_img = 1.0
        ox_base = PC_W / 2.0 + e['xoffset'] * cam + lx - pw / 2.0
        oy_base = PC_H / 2.0 + e['yoffset'] * cam - ly - ph / 2.0
    else:
        # Fallback if level PNGs missing: scale _0 canvas to target level height
        _, (pw0, ph0) = layer_table(e['base'], level_name)
        s_img = ph0 / ph if ph else 1.0
        ox_base = PC_W / 2.0 + e['xoffset'] * cam + lx - (pw * s_img) / 2.0
        oy_base = PC_H / 2.0 + e['yoffset'] * cam - ly - (ph * s_img) / 2.0

    # Composite full level canvas
    canvas = Image.new('RGBA', (pw, ph), (0, 0, 0, 0))
    rows0_by_name = None
    used = 0
    for r in selected:
        png = LIBIMG / character / f"{e['base']}_{used_level}_{r['layer_id']}.tlg.png"
        if not png.exists() and used_level != '0':
            # Fallback single missing layer from _0 scaled down
            if rows0_by_name is None:
                r0, wh0 = layer_table(e['base'], '0')
                rows0_by_name = ({x['name'].strip(): x for x in r0}, wh0) if r0 else ({}, (pw, ph))
            r0_map, wh0 = rows0_by_name
            rr = r0_map.get(r['name'].strip())
            if rr:
                png0 = LIBIMG / character / f"{e['base']}_0_{rr['layer_id']}.tlg.png"
                if png0.exists():
                    layer = Image.open(png0).convert('RGBA')
                    sx = pw / wh0[0]
                    sy = ph / wh0[1]
                    layer = layer.resize((max(1, round(layer.width * sx)), max(1, round(layer.height * sy))), Image.Resampling.LANCZOS)
                    op = int(rr.get('opacity') or 255)
                    if op != 255:
                        layer.putalpha(layer.getchannel('A').point(lambda n: n * op // 255))
                    if alpha_composite_offset(canvas, layer, round(int(rr['left']) * sx), round(int(rr['top']) * sy)):
                        used += 1
                    continue
        if not png.exists():
            continue
        layer = Image.open(png).convert('RGBA')
        op = int(r.get('opacity') or 255)
        if op != 255:
            layer.putalpha(layer.getchannel('A').point(lambda n: n * op // 255))
        if alpha_composite_offset(canvas, layer, int(r['left']), int(r['top'])):
            used += 1
    if not used:
        return None, 'no-layer'

    if s_img != 1.0:
        canvas = canvas.resize((max(1, round(pw * s_img)), max(1, round(ph * s_img))), Image.Resampling.LANCZOS)
        pw, ph = canvas.size

    # Crop vertically to the exact PC viewport y in [0, 720] (plus small headroom? Keep exact [0, 720]!)
    # Note: slight positive ypos raises sprite; allow tiny bottom margin only when needed? No: exact [0, 720]
    y0 = max(0, int(math.floor(-oy_base)))
    y1 = min(ph, int(math.ceil(PC_H - oy_base)))
    if y1 <= y0:
        y0, y1 = 0, ph
    cropped = canvas.crop((0, y0, pw, y1))
    bb = cropped.getbbox()
    if not bb:
        return None, 'empty'
    bx0, by0, bx1, by1 = bb
    tight = cropped.crop(bb)

    # Exact PC -> Watch uniform scale
    w = max(1, round(tight.width * SCALE_K))
    h = min(WATCH_H, max(1, round(tight.height * SCALE_K)))
    watch_im = tight.resize((w, h), Image.Resampling.LANCZOS)
    dx_trim = 0
    if watch_im.width > WATCH_W:
        # Rare extra-wide close-up (_L1): center-trim to keep PNG <= 432px wide
        dx_trim = (watch_im.width - WATCH_W) // 2
        watch_im = watch_im.crop((dx_trim, 0, dx_trim + WATCH_W, watch_im.height))

    base_left_watch = (ox_base + bx0) * SCALE_K + dx_trim
    base_top_watch = (oy_base + y0 + by0) * SCALE_K
    return watch_im, {
        'w': watch_im.width,
        'h': watch_im.height,
        'baseLeftWatch': round(base_left_watch, 3),
        'baseTopWatch': round(base_top_watch, 3),
        'levelName': level_name,
        'usedLevel': used_level,
    }


def portrait_asset_id(character, pose, dress, face, level_name):
    return 'p_' + '_'.join(slug(x) for x in [character, pose, dress, face]) + f'_L{level_name}'


if __name__ == '__main__':
    print('PC-exact prepare_portraits loaded.')
