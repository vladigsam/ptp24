"""ПТП 24 – снимка-карта на участъка за новините по данни на АПИ.
Карта от OpenStreetMap (плочки tile.openstreetmap.org) с червено очертан участък на АПИ и точка на мястото.
Записва се като снимка от библиотеката: img/ilu/<pid>.webp (1200x800), <pid>-s.webp (480x320),
<pid>.jpg (1200x630, Facebook) и <pid>-g.jpg (1200x675, Google). Нужна е Pillow (pip install pillow).
Ако нещо не стане (няма Pillow, плочките не се свалят) – новината остава с обикновената илюстрация.
Сателитно изображение: ако е зададен MAPBOX_TOKEN (тайна в GitHub), подложката е Mapbox Satellite Streets
(плочки от Static Tiles API). Ако Mapbox не отговори – картата се прави както досега от OpenStreetMap.
Източникът се записва в <pid>.src ('mapbox' или 'osm') – за надписа под снимката."""
import io, math, os, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'img', 'ilu')
W, H, T = 1200, 800, 256
UA = {'User-Agent': 'ptp24.eu news map (https://ptp24.eu; redakcia@ptp24.eu)'}
TILE = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
CREDIT = '© OpenStreetMap contributors · участък: АПИ'
SAT_TILE = 'https://api.mapbox.com/styles/v1/mapbox/satellite-streets-v12/tiles/256/{z}/{x}/{y}?access_token={t}'
SAT_CREDIT = '© Mapbox © OpenStreetMap · участък: АПИ'

def sat_token():
    return (os.environ.get('MAPBOX_TOKEN') or '').strip()

def _px(lat, lon, z):
    n = T * 2 ** z
    s = math.sin(math.radians(max(-85.0, min(85.0, lat))))
    return (lon + 180.0) / 360.0 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n

def _points(geo):
    pts = [tuple(p) for l in (geo.get('l') or []) for p in l]
    if geo.get('p'): pts.append(tuple(geo['p']))
    return [(float(a), float(b)) for a, b in pts]

def _zoom(pts, pad=110, zmax=14):
    for z in range(zmax, 6, -1):                      # най-много 14 – да се виждат и съседните селища
        xs, ys = zip(*(_px(a, b, z) for a, b in pts))
        if max(xs) - min(xs) <= W - 2 * pad and max(ys) - min(ys) <= H - 2 * pad:
            return z
    return 7

def _tile(z, x, y, get, tok=''):
    n = 2 ** z
    if tok:
        return get(SAT_TILE.format(z=z, x=x % n, y=y, t=tok))
    return get(TILE.format(z=z, x=x % n, y=y))

def _get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read()

def render(geo, pid, get=_get, out=D, tok=None):
    """Прави снимката-карта (сателитна при MAPBOX_TOKEN, иначе OpenStreetMap). Връща True при успех."""
    tok = sat_token() if tok is None else tok
    if tok:
        try:
            return _render(geo, pid, get, out, tok)
        except Exception as e:                      # Mapbox не отговаря / лимит – карта от OpenStreetMap
            print('сателитна карта – неуспех, OpenStreetMap:', pid, str(e).replace(tok, '***'))
    return _render(geo, pid, get, out, '')

def _render(geo, pid, get, out, tok):
    from PIL import Image, ImageDraw, ImageFont
    pts = _points(geo or {})
    if not pts:
        return False
    z = _zoom(pts, zmax=15 if tok else 14)
    xs, ys = zip(*(_px(a, b, z) for a, b in pts))
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    x0, y0 = cx - W / 2, cy - H / 2
    img = Image.new('RGB', (W, H), (236, 236, 236))
    for tx in range(int(x0 // T), int((x0 + W) // T) + 1):
        for ty in range(int(y0 // T), int((y0 + H) // T) + 1):
            if ty < 0 or ty >= 2 ** z: continue
            im = Image.open(io.BytesIO(_tile(z, tx, ty, get, tok))).convert('RGB')
            img.paste(im, (int(tx * T - x0), int(ty * T - y0)))
    d = ImageDraw.Draw(img)
    loc = lambda a, b: (_px(a, b, z)[0] - x0, _px(a, b, z)[1] - y0)
    for l in (geo.get('l') or []):
        line = [loc(float(a), float(b)) for a, b in l]
        if len(line) > 1:
            d.line(line, fill=(255, 255, 255), width=16, joint='curve')
            d.line(line, fill=(214, 0, 0), width=10, joint='curve')
    if geo.get('p'):
        x, y = loc(*map(float, geo['p']))
        d.ellipse((x - 17, y - 17, x + 17, y + 17), fill=(255, 255, 255))
        d.ellipse((x - 12, y - 12, x + 12, y + 12), fill=(214, 0, 0))
    def cr(im, size=18):
        im = im.copy(); dd = ImageDraw.Draw(im)
        f, txt = None, (SAT_CREDIT if tok else CREDIT)
        for fp in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/dejavu/DejaVuSans.ttf'):
            try: f = ImageFont.truetype(fp, size); break
            except Exception: pass
        if f is None:                               # без шрифт с кирилица – само латиница
            txt = '© Mapbox © OpenStreetMap' if tok else '© OpenStreetMap contributors'
            try: f = ImageFont.load_default(size=size)
            except Exception: f = ImageFont.load_default()
        tw = dd.textlength(txt, font=f); w, h = im.size
        dd.rectangle((w - tw - 2 * size // 3 - 6, h - size - 14, w, h), fill=(255, 255, 255))
        dd.text((w - tw - size // 2 - 2, h - size - 10), txt, fill=(60, 60, 60), font=f)
        return im
    os.makedirs(out, exist_ok=True)
    b = os.path.join(out, pid)
    cr(img).save(b + '.webp', 'WEBP', quality=82)
    cr(img.resize((480, 320), Image.LANCZOS), 11).save(b + '-s.webp', 'WEBP', quality=80)
    cr(img.crop((0, (H - 630) // 2, W, (H - 630) // 2 + 630))).save(b + '.jpg', 'JPEG', quality=86)
    cr(img.crop((0, (H - 675) // 2, W, (H - 675) // 2 + 675))).save(b + '-g.jpg', 'JPEG', quality=86)
    with open(b + '.src', 'w') as f:
        f.write('mapbox' if tok else 'osm')
    return True

def source(pid, out=D):
    try:
        return open(os.path.join(out, str(pid) + '.src')).read().strip()
    except Exception:
        return 'osm'


def map_id(item):
    """id на снимката-карта за новината: m + последните 8 знака от id на новината."""
    return 'm' + ''.join(ch for ch in str(item.get('id', '')) if ch.isalnum())[-8:]
