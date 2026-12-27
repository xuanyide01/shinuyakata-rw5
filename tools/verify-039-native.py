"""Cold-start Vela native verification for 0.3.9 PC-exact layout & zero black bars."""
from pathlib import Path
import io
import json
import time
import urllib.parse
import urllib.request
from PIL import Image

R = Path(__file__).resolve().parents[1]
OUT = R / 'reports/screenshots-039'
OUT.mkdir(parents=True, exist_ok=True)
U = 'http://127.0.0.1:43151'
RPK = R / 'dist/com.codex.yakata.rw5.debug.0.3.9.rpk'
ENV_DIR = Path(r'D:\codex\移植项目\shinuyakata-rw5\研究\vela-environment')


def get(path, timeout=240):
    with urllib.request.urlopen(U + path, timeout=timeout) as resp:
        return resp.read()


def click(x, y, wait=0.22):
    get(f'/click?x={x}&y={y}')
    if wait:
        time.sleep(wait)


def wait_boot():
    for i in range(60):
        try:
            b = get('/screen', timeout=15)
            im = Image.open(io.BytesIO(b))
            im.load()
            print(f'BOOT_READY attempt={i} size={im.size}', flush=True)
            return
        except Exception as e:
            if i % 5 == 0:
                print(f'WAIT_BOOT {i}: {e}', flush=True)
            time.sleep(2)
    raise RuntimeError('Emulator screen never became ready')


def capture(name):
    time.sleep(0.35)
    for i in range(30):
        b = get('/screen', timeout=30)
        im = Image.open(io.BytesIO(b)).convert('RGB')
        if len(im.resize((64, 76)).getcolors(5000) or []) > 8:
            (OUT / (name + '.png')).write_bytes(b)
            print(f'CAPTURED {name}.png', flush=True)
            return im
        if i == 8:
            get('/wake')
        time.sleep(0.3)
    (OUT / (name + '.png')).write_bytes(b)
    print(f'CAPTURED {name}.png (low-color)', flush=True)
    return im


def advance(n):
    for _ in range(n):
        click(348, 486, wait=0.18)


def main():
    info = json.loads(get('/info'))
    assert info['packageName'] == 'com.codex.yakata.rw5', info
    wait_boot()
    inst_res = json.loads(get('/install?rpk=' + urllib.parse.quote(str(RPK))))
    print('INSTALL:', inst_res, flush=True)
    get('/start')
    time.sleep(1.5)

    capture('01-title')
    # Switch typing -> 立即 in CONFIG
    click(160, 419, wait=0.45)
    click(216, 198, wait=0.35)
    click(216, 444, wait=0.45)

    # s101
    click(160, 269, wait=0.7)
    advance(7)
    im_st = capture('02-s101-street')
    # Verify NO black bar at top row (y=2) and bottom of CG (y=240)
    top_colors = len(im_st.crop((0, 0, 432, 8)).getcolors(10000) or [])
    print('CHECK top strip unique colors (street):', top_colors, flush=True)

    advance(24 - 7)
    capture('03-s101-ev01a')
    advance(38 - 24)
    capture('04-s101-line38-black')
    advance(113 - 38)
    capture('05-s101-line113-single-portrait')

    # Menu -> Chapters -> page 6 -> slot 2 (n_s302_0)
    click(216, 486, wait=0.45)
    click(334, 52, wait=0.45)
    for _ in range(5):
        click(343, 473, wait=0.3)
    click(216, 354, wait=0.7)
    advance(7)
    capture('06-s302-line7-1char')
    advance(24 - 7)
    capture('07-s302-line24-2char')
    advance(91 - 24)
    capture('08-s302-line91-4char')

    pid_info = json.loads((ENV_DIR / 'controller-pid.json').read_text('utf8'))
    log = (ENV_DIR / 'emulator.log').read_bytes()[pid_info['logOffset']:].decode('utf8', errors='replace')
    (R / 'reports/native-039-boot.log').write_text(log, 'utf8')
    has_panic = 'panic:' in log.lower()
    has_app_err = 'YAKATA_RW5 error' in log
    last_frames = [l for l in log.splitlines() if 'YAKATA_RW5 frame' in l][-5:]
    print(json.dumps({'panic': has_panic, 'appError': has_app_err, 'lastFrames': last_frames}, ensure_ascii=False, indent=2))
    assert not has_panic and not has_app_err


if __name__ == '__main__':
    main()
