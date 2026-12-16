"""Изтегля одобрените илюстративни снимки от Pexels и Unsplash (id с „u“) (img/ilu/list.txt) и прави уеб варианти + manifest.json.
Ред в list.txt: <категория>: <id> <id> ...   Лиценз: https://www.pexels.com/license/ (свободно ползване, без задължително авторство)."""
import io, shutil, json, os, re, sys, time, urllib.request
from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'img', 'ilu')
MAN = os.path.join(D, 'manifest.json')

def get(url):
    req = urllib.request.Request(url, headers={'user-agent': 'ptp24-bot/1.0 (https://ptp24.eu; info@ptp24.eu)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def _cthumb(u):
    # Commons: умален вариант 1280 px (стандартен размер на Wikimedia) (оригиналите са големи и Wikimedia ограничава честите изтегляния)
    u = (u or '').split('?')[0]
    m = re.match(r'(https://upload\.wikimedia\.org/wikipedia/commons)/(\w/\w\w)/(.+)$', u)
    return f'{m[1]}/thumb/{m[2]}/{m[3]}/1280px-{m[3]}' if m else u

def wide(pid, url, im=None):
    """<id>-g.jpg – 1200x675 (16:9) за Google Discover/Новини (og:image и schema.org); за Facebook остава <id>.jpg 1200x630."""
    out = os.path.join(D, pid + '-g.jpg')
    if os.path.exists(out): return False
    if im is None:
        im = Image.open(os.path.join(D, pid + '.webp')).convert('RGB')
        if im.width < 1200 or im.height < 675:      # висока или много широка снимка – от оригинала, за да не се разтяга
            try:
                big = ImageOps.exif_transpose(Image.open(io.BytesIO(get(url.replace('w=1600', 'w=2400'))))).convert('RGB')
                if big.width * big.height > im.width * im.height: im = big
                time.sleep(1.5 if pid.startswith('c') else 0.3)
            except Exception as e: print('16:9 – от запазената снимка', pid, e)
    ImageOps.fit(im, (1200, 675), Image.LANCZOS).save(out, 'JPEG', quality=80, optimize=True, progressive=True)
    return True

def main():
    global US
    try: US = json.load(open(os.path.join(D, 'unsplash.json'), encoding='utf-8'))
    except Exception: US = {}
    try: CM = json.load(open(os.path.join(D, 'commons.json'), encoding='utf-8'))
    except Exception: CM = {}
    cats = {}
    for ln in open(os.path.join(D, 'list.txt'), encoding='utf-8'):
        if ':' not in ln or ln.lstrip().startswith('#'):
            continue
        c, ids = ln.split(':', 1)
        cats[c.strip()] = [x for x in ids.split() if x.isdigit() or re.fullmatch(r'u\d+-[0-9a-f]+|c\d+', x)]
    try: man = json.load(open(MAN, encoding='utf-8'))
    except Exception: man = {}
    meta = man.get('meta', {})
    ok_cats = {}
    for c, ids in cats.items():
        ok_cats[c] = []
        for pid in ids:
            fn = os.path.join(D, pid + '.webp'); im = None
            url = (_cthumb(CM.get(pid, {}).get('url')) if pid.startswith('c') else f'https://images.unsplash.com/photo-{pid[1:]}?fm=jpg&q=80&w=1600' if pid.startswith('u')
                   else f'https://images.pexels.com/photos/{pid}/pexels-photo-{pid}.jpeg?auto=compress&cs=tinysrgb&w=1600')
            if not os.path.exists(fn):
                try:
                    im = Image.open(io.BytesIO(get(url)))
                    im = ImageOps.exif_transpose(im).convert('RGB')
                    a = im.copy(); a.thumbnail((1200, 1200)); a.save(fn, 'WEBP', quality=72, method=6)
                    b = im.copy(); b.thumbnail((480, 480)); b.save(os.path.join(D, pid + '-s.webp'), 'WEBP', quality=68, method=6)
                    ImageOps.fit(im, (1200, 630), Image.LANCZOS).save(os.path.join(D, pid + '.jpg'), 'JPEG', quality=78, optimize=True, progressive=True)
                    time.sleep(1.5 if pid.startswith('c') else 0.3)
                except Exception as e:
                    print('грешка', pid, e); continue
            try: wide(pid, url, im)
            except Exception as e: print('грешка 16:9', pid, e)
            if pid.startswith('c'):
                cm = CM.get(pid, {})
                meta.setdefault(pid, {'u': cm.get('page'), 'a': cm.get('a'), 'l': cm.get('l'), 'lu': cm.get('lu'), 'd': time.strftime('%Y-%m-%d')})
            elif pid.startswith('u'):
                meta.setdefault(pid, {'u': f'https://unsplash.com/photos/{US.get(pid, pid[1:])}', 'l': 'Unsplash License', 'd': time.strftime('%Y-%m-%d')})
            else:
                meta.setdefault(pid, {'u': f'https://www.pexels.com/photo/{pid}/', 'l': 'Pexels License', 'd': time.strftime('%Y-%m-%d')})
            ok_cats[c].append(pid)
        print(c, len(ok_cats[c]), 'от', len(ids))
    live = {x for v in ok_cats.values() for x in v}
    meta = {k: v for k, v in meta.items() if k in live}
    json.dump({'cats': ok_cats, 'meta': meta}, open(MAN, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    # почистване: файловете на снимки, махнати от list.txt, и временните кандидати за преглед
    n = 0
    for f in os.listdir(D):
        m = re.fullmatch(r'(.+?)(-s|-g)?\.(webp|jpg)', f)
        if m and m[1] not in live:
            os.remove(os.path.join(D, f)); n += 1
    shutil.rmtree(os.path.join(D, 'review'), ignore_errors=True)
    if os.path.exists(os.path.join(D, 'commons_cand.json')): os.remove(os.path.join(D, 'commons_cand.json'))
    print('изтрити неизползвани файлове:', n)

if __name__ == '__main__':
    main()
