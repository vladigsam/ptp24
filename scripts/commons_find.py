"""Търси в Wikimedia Commons снимки на български полицейски коли, линейки и пожарни със свободен лиценз
(CC0, обществено достояние, CC BY, CC BY-SA – без NC/ND) и прави малки визуализации за преглед в img/ilu/review/.
Метаданните (автор, лиценз, страница) са в img/ilu/commons_cand.json. Нищо от тук не се ползва на сайта до одобрение."""
import io, json, os, re, time, urllib.parse, urllib.request
from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'img', 'ilu')
R = os.path.join(D, 'review')
API = 'https://commons.wikimedia.org/w/api.php'
UA = {'User-Agent': 'ptp24-bot/1.0 (https://ptp24.eu; info@ptp24.eu)'}
FILES_Q = ['Bulgaria police car', 'Bulgarian police car', 'Bulgarian traffic police', 'Пътна полиция', 'полицейски автомобил България',
           'Bulgaria ambulance', 'Bulgarian ambulance', 'линейка София', 'Спешна помощ линейка', 'ЦСМП',
           'Bulgaria fire engine', 'Bulgarian fire truck', 'пожарна кола', 'Пожарна безопасност и защита на населението', 'ГДПБЗН',
           'Bulgaria emergency vehicle', 'Bulgaria road accident', 'катастрофа България']
CATS_Q = ['Police Bulgaria', 'Police cars Bulgaria', 'Ambulances Bulgaria', 'Fire engines Bulgaria', 'Fire service Bulgaria',
          'Emergency vehicles Bulgaria', 'Emergency medical services Bulgaria', 'Road accidents Bulgaria']
OKLIC = re.compile(r'^(cc0|public domain|pd\b|pd-|cc by(-sa)? \d)', re.I)
BG = re.compile(r'bulgaria|bulgarian|българ|sofia|plovdiv|varna|burgas|ruse|stara zagora|pleven|софия|пловдив|варна|бургас', re.I)

def api(**p):
    p.update(format='json', formatversion=2)
    req = urllib.request.Request(API + '?' + urllib.parse.urlencode(p), headers=UA)
    for t in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:
            print('api', e); time.sleep(5 * (t + 1))
    return {}

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()

def strip(h):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', h or '')).strip()

def main():
    titles = set()
    for q in FILES_Q:
        res = api(action='query', list='search', srsearch=q + ' filetype:bitmap', srnamespace=6, srlimit=60)
        titles |= {x['title'] for x in res.get('query', {}).get('search', [])}
    cats = set()
    for q in CATS_Q:
        res = api(action='query', list='search', srsearch=q, srnamespace=14, srlimit=20)
        for x in res.get('query', {}).get('search', []):
            if BG.search(x['title']) and re.search(r'police|ambulanc|fire|emergenc|rescue|accident|полиц|линейк|пожар|спешн', x['title'], re.I):
                cats.add(x['title'])
    for c in sorted(cats):
        res = api(action='query', list='categorymembers', cmtitle=c, cmtype='file', cmlimit=200)
        titles |= {x['title'] for x in res.get('query', {}).get('categorymembers', [])}
    print('категории', len(cats), sorted(cats)); print('файлове', len(titles))
    os.makedirs(R, exist_ok=True)
    cand = {}
    tl = sorted(titles)
    for k in range(0, len(tl), 40):
        res = api(action='query', titles='|'.join(tl[k:k + 40]), prop='imageinfo|categories', cllimit='max',
                  iiprop='url|size|mime|extmetadata', iiurlwidth=480)
        for p in res.get('query', {}).get('pages', []):
            ii = (p.get('imageinfo') or [{}])[0]; md = ii.get('extmetadata') or {}
            lic = strip((md.get('LicenseShortName') or {}).get('value'))
            cs = ' '.join(c['title'] for c in p.get('categories', []))
            if ii.get('mime') != 'image/jpeg' or ii.get('width', 0) < 1000 or not OKLIC.search(lic) or not BG.search(p['title'] + ' ' + cs):
                continue
            cand['c%d' % p['pageid']] = {'t': p['title'], 'page': ii.get('descriptionurl'), 'url': ii.get('url'), 'thumb': ii.get('thumburl'),
                'a': strip((md.get('Artist') or {}).get('value'))[:80], 'l': lic, 'lu': strip((md.get('LicenseUrl') or {}).get('value')), 'cats': cs[:300]}
    print('подходящ лиценз и България:', len(cand))
    for cid, m in list(cand.items())[:250]:
        fn = os.path.join(R, cid + '.webp')
        if os.path.exists(fn): continue
        try:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(get(m['thumb'])))).convert('RGB')
            im.thumbnail((480, 480)); im.save(fn, 'WEBP', quality=70); time.sleep(0.2)
        except Exception as e:
            print('грешка', cid, e); cand.pop(cid)
    json.dump(cand, open(os.path.join(D, 'commons_cand.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)

if __name__ == '__main__':
    main()
