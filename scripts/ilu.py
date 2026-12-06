"""ПТП 24 – илюстративни снимки (свободни, документални, от Pexels) за новините.
Библиотеката е в img/ilu/: <id>.webp (1200 px), <id>-s.webp (480 px), <id>.jpg (1200x630 за Facebook),
manifest.json (категории) и tags.txt (етикети – какво се вижда на всяка снимка).
Изборът: етикетите на новината (поле „ilu“ от Claude или по ключови думи) се съпоставят с етикетите на снимките;
една снимка не се повтаря в 30 поредни новини."""
import hashlib, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'img', 'ilu')

# речник на етикетите – подава се и на Claude (scripts/crawl.py)
TAGS = {
    'nosht': 'нощ, тъмна част на денонощието',
    'smachkan': 'смачкан или повреден автомобил',
    'preobarnat': 'преобърнат автомобил',
    'chelen': 'челен удар между превозни средства',
    'darvo_stalb': 'удар в дърво, стълб, мантинела, ограда',
    'kanavka': 'излизане от пътя, канавка, самокатастрофа',
    'spasyavane': 'пожарникари или спасители освобождават пострадал',
    'patna_pomosht': 'репатрак, пътна помощ',
    'pozhar': 'горящ автомобил, пожар',
    'policia': 'полиция, полицейска лента, проверка',
    'lineika': 'линейка, пострадали',
    'peshehodec': 'пешеходец, пешеходна пътека',
    'moto': 'мотоциклет',
    'velo': 'велосипед или тротинетка',
    'kamion': 'камион, ТИР, товарен автомобил',
    'avtobus': 'автобус',
    'magistrala': 'магистрала',
    'snyag': 'сняг, лед, поледица',
    'mygla': 'мъгла',
    'dazhd': 'дъжд, мокър път',
    'remont': 'ремонт на пътя, затворен път',
    'zadrastvane': 'задръстване, колона',
    'alkohol': 'алкохол, дрегер, пиян водач',
    'drogi': 'наркотици',
    'sad': 'съд, съдебна зала, дело',
    'prisada': 'присъда',
    'arest': 'арест, задържане, обвинение',
    'znaci': 'пътни знаци, светофар, скорост',
}

# етикети по ключови думи – за новините без поле „ilu“ (по-старите)
KW = [
    ('peshehodec', r'пешеход|пешеходна пътека'),
    ('moto', r'мотоциклет|\bмотор(?!н)|моторист|мотопед'),
    ('velo', r'велосипед|колоездач|тротинетк'),
    ('alkohol', r'промил|пиян|(?<!не са )(?<!не е )употреб\w* (?:на )?алкохол|положителн\w* (?:проба|тест)|отказал\w* (?:да даде )?проб'),
    ('drogi', r'наркотич|марихуан|кокаин|амфетамин|дрогира'),
    ('pozhar', r'\bпожар\b|самозапал|запали|изгоря|горящ|пламн'),
    ('preobarnat', r'преобърн|обърна по таван|по покрива'),
    ('chelen', r'челен|челно'),
    ('darvo_stalb', r'дърво|стълб|мантинел|ограда|трафопост|бетонн'),
    ('kanavka', r'канавк|извън пътя|напусна пътя|излезе от пътя|самокатастроф|дере\b|нива'),
    ('kamion', r'камион|\bтир\b|\bтоварен|\bтоварни|цистерн|влекач|ремарке'),
    ('avtobus', r'автобус|\bбус\b|маршрутк'),
    ('magistrala', r'магистрал|АМ „|„Тракия“|„Хемус“|„Струма“|„Марица“|„Люлин“'),
    ('snyag', r'сняг|снеж|поледиц|заледен|снегорин'),
    ('mygla', r'мъгл'),
    ('dazhd', r'дъжд|порой|мокра настилка|хлъзгав'),
    ('remont', r'ремонт|пътни работи|затвор\w+ (?:за движение|път)|обход'),
    ('zadrastvane', r'задръстван|колона от|тапа'),
    ('spasyavane', r'заклещ|изрязван|извадиха|освободиха'),
    ('arest', r'задържан|обвиняем|обвинение|арест|мярка'),
    ('prisada', r'присъд|осъден|затвор|условна'),
]

def _load(fn, default):
    try:
        return json.load(open(os.path.join(D, fn), encoding='utf-8'))
    except Exception:
        return default

M = _load('manifest.json', {})
T = {}                                          # {"<id>": ["tag", ...]} от tags.txt („<етикет>: <id> <id> …“)
try:
    for ln in open(os.path.join(D, 'tags.txt'), encoding='utf-8'):
        if ':' in ln and not ln.lstrip().startswith('#'):
            t, ids = ln.split(':', 1)
            for pid in ids.split():
                T.setdefault(pid, []).append(t.strip())
except Exception:
    pass
BASE = {'ptp_den': ['smachkan'], 'ptp_nosht': ['nosht', 'smachkan'], 'magistrala': ['magistrala'], 'peshehodec': ['peshehodec'],
        'moto_velo': ['moto'], 'kamion_avtobus': ['kamion'], 'policia': ['policia'], 'lineika': ['lineika'], 'pojarna': ['pozhar'],
        'sad': ['sad'], 'ptp_vid': ['smachkan'], 'obst_snow': ['snyag'], 'obst_fog': ['mygla'], 'obst_rain': ['dazhd'], 'obst_works': ['remont'],
        'obst_jam': ['zadrastvane'], 'alkohol_drogi': ['alkohol'], 'obshti': ['znaci']}

def photos():
    """{id: set(етикети)} – само снимките от манифеста (изтеглените)."""
    out = {}
    for c, ids in ((M or {}).get('cats') or {}).items():
        for pid in ids:
            out[pid] = set(T.get(pid) or BASE.get(c, []))
    return out

P = photos()

def _h(s, k=0):
    return int(hashlib.sha1(((s or '') + str(k)).encode()).hexdigest()[:8], 16)

def _night(t):
    try:
        h = int((t or '')[:2]); return h >= 19 or h < 6
    except Exception:
        return False

def want(item):
    """Етикетите на новината по важност: от Claude (поле „ilu“) или по ключови думи."""
    tags = [t for t in (item.get('ilu') or []) if t in TAGS]
    if not tags:
        txt = ' '.join(str(item.get(k) or '') for k in ('title', 'summary', 'text', 'place'))
        if item.get('type') == 'Съдебна хроника':
            tags = ['sad']
            for t in ('prisada', 'arest', 'alkohol'):
                if re.search(dict(KW)[t], txt, re.I): tags.insert(0, t)
        else:
            tags = [t for t, rx in KW if t not in ('arest', 'prisada') and re.search(rx, txt, re.I)]
            if item.get('type') in ('Анализ', 'Пътна обстановка') and not tags:
                tags = ['znaci', 'magistrala']
    if item.get('type') == 'ПТП':
        if _night(item.get('time')) and 'nosht' not in tags: tags.append('nosht')
        if int(item.get('killed') or 0) or int(item.get('injured') or 0): tags.append('lineika')
        tags.append('smachkan')
    return list(dict.fromkeys(tags))[:4]

STRONG = {'pozhar', 'pozharna', 'alkohol', 'drogi', 'preobarnat', 'peshehodec', 'moto', 'velo', 'kamion', 'avtobus',
          'snyag', 'mygla', 'sad', 'arest', 'prisada', 'spasyavane', 'darvo_stalb', 'kanavka', 'chelen'}

def pick(item, avoid=()):
    """id на най-подходящата снимка (или None, ако библиотеката още я няма)."""
    if not P:
        return None
    w = want(item)
    key = item.get('id') or item.get('title') or ''
    def score(pid):
        tg = P[pid]
        extra = tg - set(w)       # видимото на снимката, което го няма в новината – силните етикети тежат повече
        s = sum((5 - k) for k, t in enumerate(w) if t in tg) - 0.5 * len(extra) - 2 * len(extra & STRONG)
        return s + (1 if 'pozhar' in w and 'pozharna' in tg else 0)
    ids = sorted(P, key=lambda pid: (-score(pid), _h(key + pid)))
    best = score(ids[0])
    for pid in ids:               # най-доброто съвпадение, което не е ползвано наскоро (до 3 точки по-слабо)
        if score(pid) < best - 3:
            break
        if pid not in avoid:
            return pid
    return ids[0]

def assign(items, last=30):
    """Снимки за всички новини (от най-старата към най-новата), без повторение в последните `last`."""
    recent = []
    for i in sorted(items, key=lambda x: (x.get('added') or x['date'] + 'T' + (x.get('time') or '00:00'))):
        p = pick(i, set(recent))
        if p:
            i['img'] = p
            recent = (recent + [p])[-last:]

def src(pid, small=False):
    return f'/img/ilu/{pid}{"-s" if small else ""}.webp'

def credit(pid):
    return 'Илюстративна снимка / Pexels'
