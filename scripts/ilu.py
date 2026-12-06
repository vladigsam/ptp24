"""ПТП 24 – илюстративни снимки (свободни, от Pexels) за новините.
Библиотеката е в img/ilu/: <id>.webp (1200 px), <id>-s.webp (480 px), <id>.jpg (1200x630 за Facebook) и manifest.json.
Изборът е по ключови думи от новината – без заявки към ИИ. Една и съща новина винаги получава същата снимка."""
import hashlib, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = os.path.join(ROOT, 'img', 'ilu', 'manifest.json')

# (категория, регулярен израз) – първото съвпадение печели
RULES = [
    ('peshehodec', r'пешеход|пешеходна|на тротоар|дете на път'),
    ('moto_velo', r'мотоциклет|\bмотор(?!н)|моторист|велосипед|тротинетк|колоездач|мотопед|\bATV\b|\bАТВ\b'),
    # само при употреба – не при „пробите за алкохол са отрицателни“
    ('alkohol_drogi', r'промил|пиян|(?<!не са )(?<!не е )употреб\w* (?:на )?алкохол|след употреба|под въздействие|положителн\w* (?:проба|тест|резултат)|отказал\w* (?:да даде )?проб|наркотични вещества|марихуан|кокаин|амфетамин|дрогира'),
    ('pojarna', r'\bпожар\b|самозапал|запали|изгоря|горящ|пламн'),
    ('kamion_avtobus', r'камион|\bтир\b|\bтоварен|\bтоварни|автобус|\bбус\b|цистерн|влекач|ремарке'),
    ('obst_snow', r'сняг|снеж|поледиц|заледен|лед на|зимни условия|снегорин'),
    ('obst_fog', r'мъгл'),
    ('obst_rain', r'дъжд|порой|наводн|мокра настилка|хлъзгав'),
    ('obst_works', r'ремонт|пътни работи|затворен|обход|дупк|ремонтен'),
    ('obst_jam', r'задръстван|колона от|тапа|натоварен трафик|интензивен трафик'),
    ('magistrala', r'магистрал|АМ „|АМ \"|„Тракия“|„Хемус“|„Струма“|„Марица“|„Люлин“|Тракия|Хемус'),
]
TYPE_CAT = {'Съдебна хроника': 'sad'}

def _load():
    try:
        return json.load(open(MAN, encoding='utf-8'))
    except Exception:
        return {}

M = _load()

def _h(s, k=0):
    return int(hashlib.sha1(((s or '') + str(k)).encode()).hexdigest()[:8], 16)

def _night(t):
    try:
        h = int((t or '')[:2]); return h >= 19 or h < 6
    except Exception:
        return False

def pools(item):
    """Списък с категории (по приоритет) за новината."""
    txt = ' '.join(str(item.get(k) or '') for k in ('title', 'summary', 'text', 'place'))
    if item.get('type') in TYPE_CAT:
        return [TYPE_CAT[item['type']]]
    for c, rx in RULES:
        if re.search(rx, txt, re.I):
            return [c]
    if item.get('type') in ('Анализ', 'Пътна обстановка'):
        return ['obshti', 'magistrala', 'policia']
    if _night(item.get('time')) or re.search(r'нощ|вечерта|тъмна част', txt, re.I):
        return ['ptp_nosht', 'ptp_nosht', 'policia', 'lineika']
    if int(item.get('injured') or 0) or int(item.get('killed') or 0):
        return ['ptp_den', 'ptp_den', 'lineika', 'policia']
    return ['ptp_den', 'ptp_den', 'policia']

def pick(item):
    """id на снимката за новината или None, ако библиотеката още я няма."""
    cats = (M or {}).get('cats') or {}
    key = item.get('id') or item.get('title') or ''
    pl = [c for c in pools(item) if cats.get(c)] or [c for c in ('ptp_den', 'policia') if cats.get(c)]
    if not pl:
        return None
    c = pl[_h(key, 1) % len(pl)]
    lst = cats[c]
    return lst[_h(key) % len(lst)]

def src(pid, small=False):
    return f'/img/ilu/{pid}{"-s" if small else ""}.webp'

def credit(pid):
    a = ((M or {}).get('meta') or {}).get(str(pid), {}).get('a')
    return f'Илюстративна снимка{": " + a if a else ""} / Pexels'
