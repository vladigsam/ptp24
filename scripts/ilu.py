"""ПТП 24 – илюстративни снимки (свободни, от Pexels) за новините.
Библиотеката е в img/ilu/: <id>.webp (1200 px), <id>-s.webp (480 px), <id>.jpg (1200x630 за Facebook), <id>-g.jpg (1200x675, 16:9 за Google) и manifest.json.
img/ilu/tags.json описва какво показва всяка снимка (преобърнат автомобил, пешеходна пътека, нощ, сняг, съд и т.н.).
Изборът: от новината се извличат признаци (полето „scene“ от преразказа + ключови думи в текста) и се взема снимката
с най-много съвпадения; снимки с признак, който го няма в новината (напр. сняг, нощ, пешеходец), се избягват.
Новина, която вече има снимка, я запазва; новата снимка не повтаря съседните и последно публикуваните.
Снимка с линейка – само при пострадали."""
import hashlib, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'img', 'ilu')

def _load(fn):
    try:
        return json.load(open(os.path.join(D, fn), encoding='utf-8'))
    except Exception:
        return {}

M = _load('manifest.json')
TAGS = (_load('tags.json') or {}).get('tags') or {}
PIN = _load('pin.json') or {}          # ръчно избрана снимка за конкретна новина: {"<id на новината>": "<id на снимката>"}

# признаци в новината: (признак, регулярен израз)
NEWS_RX = [
    ('rollover', r'преобърн|обърна се|по таван|на покрива|на една страна|прекатури'),
    ('offroad', r'излез\w* от пътя|напусна\w*(?: е)? (?:пътното )?платното|отклони\w*(?: се)? (?:вдясно|вляво|надясно|наляво)|изхвърч|канавк|дере\b|в нива|крайпътн|банкет|пропаст|скат|в реката'),
    ('pole_tree', r'пожарен кран|хидрант|трафопост|пътн\w* знак|колче|стълб|дърво|дървета|мантинел|ограда|бордюр|парапет|светофар|знак\b|спирка'),
    ('crash_front', r'челн|насрещн|фронтал'),
    ('crash_rear', r'отзад|застигна|верижн|удари в задната|задницата'),
    ('crash_side', r'странич|отне предимство|не пропусна|пресичане на|при завиване|кръстовищ'),
    ('rescue', r'заклещ|разрязв|извадиха|извадени|спасител|хидравличн'),
    ('fire', r'\bпожар(?:ът|а)?\b|самозапал|изгоря|горящ|пламна|в пламъци|обхванат\w* от пламъци|запали се'),
    ('tow', r'пътна помощ|репатрира|репатрак|паяк'),
    ('pedestrian', r'пешеход|пресичал|пресичащ|на тротоар|блъсна (?:жена|мъж|дете|момче|момиче|възрастн)|прегази|удар(?:ена|ен)? (?:от|с) (?:кола|автомобил)|блъснат\w*(?: на| от)'),
    ('crossing', r'пешеходна пътека|на пътеката|зебра'),
    ('bicycle', r'велосипед|колоездач|колело'),
    ('moto', r'мотоциклет|\bмотор(?:а|ът|и|ите)?\b|моторист|мотопед|скутер|\bATV\b|\bАТВ\b'),
    ('scooter', r'тротинетк'),
    ('truck', r'камион|\bтир\b|\bтир-|товарен автомобил|товарни|цистерн|влекач|ремарке|самосвал'),
    ('bus', r'автобус|тролейбус|трамвай|маршрутк|\bбус\b'),
    ('alcohol', r'промил|пиян|(?<!не са )(?<!не е )употреб\w* (?:на )?алкохол|след употреба на алкохол|отказал\w* (?:да даде )?проб'),
    ('drugs', r'наркотич|марихуан|кокаин|амфетамин|метамфетамин|дрогира|под въздействие на'),
    ('court', r'\bсъд\b|съдът|съда|присъд|прокурат|обвин|подсъдим|дело|мярка за неотклонение|оставен в ареста|постоянен арест|вещо лице|експертиз'),
    ('arrest', r'задържан|арестуван|белезниц|в ареста|мярка за неотклонение'),
    ('snow', r'сняг|снеж|поледиц|заледен|лед на|зимни условия|снегорин|виелиц'),
    ('fog', r'мъгл'),
    ('rain', r'дъжд|порой|мокра настилка|мокър път|хлъзгав|аквапланинг'),
    ('works', r'ремонт|пътни работи|ремонтни дейности|стеснение'),
    ('jam', r'задръстван|колона от|тапа|натоварен трафик|интензивен трафик|блокиран'),
    ('tyre', r'дупк|спукана гума|гума|джант'),
    ('skid', r'спирачн\w* (?:път|следи|следа)|следи от спиране|следи от гуми|аварийно спиране|рязко спиране|задейства\w* спирачк|занесе|занасяне'),
    ('speed', r'превишена скорост|висока скорост|несъобразена скорост|гонк|дрифт|км/ч'),
    ('camera', r'камер|видеозапис|радар'),
    ('highway', r'магистрал|АМ „|АМ "|„Тракия“|„Хемус“|„Струма“|„Марица“|„Люлин“|околовръст|път I-|първокласен'),
    ('city', r'\bул\.|улица|бул\.|булевард|в града|в центъра|квартал|кв\.'),
    ('ambulance', r'линейк|спешна помощ|болниц|УМБАЛ|пострада|ранен|травми'),
    ('police', r'полиц|ОДМВР|МВР|пътна полиция|катаджи'),
]
# влак / железопътен прелез – търси се само в заглавието, резюмето и мястото
TRAIN_RX = r'\bвлак(?:а|ът|ове|овете)?\b|локомотив|железопътен прелез|железопътния прелез|\bж\.?\s?п\.? прелез|\bдрезин|\bмотриса'
# признаци, които една снимка не бива да носи, ако ги няма в новината
STRICT = {'pedestrian', 'crossing', 'bicycle', 'crashbike', 'moto', 'scooter', 'truck', 'bus', 'snow', 'fog', 'rain',
          'fire', 'alcohol', 'drugs', 'court', 'arrest', 'rollover', 'night', 'tyre', 'works', 'jam', 'tow', 'highway', 'train'}
# тежест на съвпадението: събитието тежи повече от обстановката
W = {'rollover': 7, 'offroad': 5, 'pole_tree': 5, 'fire': 6, 'pedestrian': 9, 'crossing': 4, 'bicycle': 9, 'crashbike': 3,
     'train': 20, 'moto': 9, 'scooter': 9, 'truck': 5, 'bus': 5, 'alcohol': 6, 'drugs': 6, 'court': 7, 'arrest': 3, 'rescue': 4,
     'crash_front': 4, 'crash_rear': 3, 'crash_side': 3, 'tyre': 6, 'snow': 4, 'fog': 4, 'rain': 3, 'works': 4, 'jam': 4,
     'tow': 3, 'night': 2, 'highway': 2, 'city': 1, 'ambulance': 3, 'police': 2, 'skid': 5, 'tape': 1, 'damage': 1, 'speed': 2,
     'camera': 2, 'check': 1}
ACCIDENT = {'rollover', 'offroad', 'pole_tree', 'crash_front', 'crash_rear', 'crash_side', 'rescue', 'damage', 'tape'}

def _h(s, k=0):
    return int(hashlib.sha1(((s or '') + str(k)).encode()).hexdigest()[:8], 16)

def _night(t):
    try:
        h = int((t or '')[:2]); return h >= 19 or h < 6
    except Exception:
        return False

def features(item):
    """Признаците на новината: от полето „scene“ (ако го има) и от думите в заглавието и текста."""
    txt = ' '.join(str(item.get(k) or '') for k in ('title', 'summary', 'text', 'place'))
    f = set(x for x in (item.get('scene') or []) if isinstance(x, str))
    for t, rx in NEWS_RX:
        if re.search(rx, txt, re.I):
            f.add(t)
    head = ' '.join(str(item.get(k) or '') for k in ('title', 'summary', 'place'))
    if re.search(TRAIN_RX, head, re.I) and not re.search(r'трамва', head, re.I):
        f.add('train')                 # „моторен влекач“, „превоз с автобуси“ в новина за влак не са повод за снимка на мотоциклет, камион или автобус
        for t in ('moto', 'truck', 'bus', 'bicycle', 'highway'):
            if t in f and not re.search(dict(NEWS_RX)[t], item.get('title') or '', re.I):
                f.discard(t)
    if item.get('type') == 'Съдебна хроника':
        f.add('court')
    elif item.get('type') == 'ПТП':
        f -= {'court', 'arrest'}       # „досъдебно производство“, „прокуратура“ в новина за ПТП не са повод за снимка от съд
    if _night(item.get('time')) or re.search(r'през нощта|нощем|в тъмната част|вечерта|след полунощ|призори', txt, re.I):
        f.add('night')
    if re.search(r'(?:като|в качеството на) свидетел', txt, re.I) and not re.search(r'задържан\w* (?:за|като|по обвинение)|обвинен\w* в', txt, re.I):
        f.discard('arrest')            # свидетел – без снимка с белезници
    if 'crashbike' not in f and 'bicycle' in f:
        f.add('crashbike')
    # пробите за алкохол/наркотици, които са отрицателни, не са повод за снимка с алкохол
    if re.search(r'проб\w* (?:за алкохол|за наркотици)[^.]{0,40}отрицател|отрицател\w* (?:проб|тест)', txt, re.I) \
            and not re.search(r'промил|положител', txt, re.I):
        f -= {'alcohol', 'drugs'}
    return f

def no_injured(item):
    """ПТП без загинали и ранени (само материални щети) – без снимка на линейка."""
    if item.get('type') not in (None, 'ПТП'):
        return False
    try:
        if int(item.get('killed') or 0) or int(item.get('injured') or 0):
            return False
    except Exception:
        return False
    txt = ' '.join(str(item.get(k) or '') for k in ('title', 'summary', 'text'))
    txt = re.sub(r'(?:няма|без|не са|не е|нито|данни за|наличие\w* на)\s+(?:\w+\s+){0,3}?(?:пострада\w*|ранен\w*|загинал\w*)', ' ', txt, flags=re.I)
    return not re.search(r'болниц|хоспитализ|УМБАЛ|спешн\w* (?:помощ|център|отделение)|линейк|пострада|ранен|травм|загина|почина', txt, re.I)

def score(pid, f, item):
    t = set(TAGS.get(str(pid), []))
    if not t or 'misc' in t:
        return -99
    if 'ambulance' in t and no_injured(item):
        return -60                                     # линейка само при пострадали; при щети – път, полиция, пожарна
    if (t & {'train', 'parliament'}) - f:              # 'parliament' – само с ръчно закачане (pin.json)
        return -50                                     # снимка с влак/прелез – само за новина с влак
    s = sum(W.get(x, 1) for x in t & f)
    s -= sum(3 for x in (t & STRICT) - f)             # снимка с признак, който новината няма
    if 'firetruck' in t and not f & {'fire', 'rescue'}:
        s -= 3
    if 'signs' in t and 'signs' not in f:
        s -= 1
    if item.get('type') == 'ПТП':
        if t & ACCIDENT:
            s += 2 + (1 if f & ACCIDENT else 0)        # катастрофа – предимство за снимки на катастрофа
        if t <= {'signs', 'speed', 'camera'} and not f & {'speed', 'camera'}:
            s -= 3
    if item.get('type') == 'Съдебна хроника' and 'court' not in t:
        return -50                                     # съдебна хроника – само снимка от съд (зала, чук, Темида, белезници)
    if t & {'brand', 'whole'}:
        return -40                                     # цял/разпознаваем автомобил или видима марка – забранено (решение на редакцията)
    if item.get('type') == 'ПТП':
        if 'detail' in t:
            s += 3                                     # предимство: детайли, отломки, загадъчни кадри
        if 'emergency' in t:
            s += 3 + (1 if {'ambulance', 'police'} <= t else 0)   # европейски линейки, полиция, пожарни – често, най-добре заедно
            if 'bg' in t: s += 1                       # български линейки/полиция/пожарни (Wikimedia Commons) – с предимство
        if 'whole' in t:
            s -= 4                                     # цял конкретен автомобил – само ако няма по-подходящо
    return s

def _all_ids():
    cats = (M or {}).get('cats') or {}
    return list(dict.fromkeys(i for v in cats.values() for i in v))

def pick(item, used=None):
    """id на снимката за новината или None, ако библиотеката още я няма. used – вече дадени на съседни новини."""
    ids = _all_ids()
    if not ids:
        return None
    pin = PIN.get(item.get('id') or '')
    if pin and pin in ids:
        return pin
    f = features(item)
    key = item.get('id') or item.get('title') or ''
    sc = {p: score(p, f, item) for p in ids}
    free = [p for p in ids if p not in (used or ())] or ids
    best = max(sc[p] for p in free)
    top = sorted(p for p in free if sc[p] == best)     # най-добрите, които не са дадени на съседните новини
    return top[_h(key) % len(top)]

def live(pid):
    if str(pid or '').startswith('m'):                 # снимка-карта на участъка (scripts/apimap.py)
        return os.path.exists(os.path.join(D, str(pid) + '.webp'))
    return bool(pid) and any(pid in v for v in ((M or {}).get('cats') or {}).values())

def src(pid, small=False):
    return f'/img/ilu/{pid}{"-s" if small else ""}.webp'

def credit(pid):
    if str(pid).startswith('m'):
        try:
            import apimap
            if apimap.source(pid) == 'mapbox':
                return 'Сателитно изображение: © Mapbox © OpenStreetMap · участък по данни на АПИ'
        except Exception:
            pass
        return 'Карта: © OpenStreetMap contributors · участък по данни на АПИ'
    m = ((M or {}).get('meta') or {}).get(str(pid), {})
    a = m.get('a')
    if str(pid).startswith('c'):                       # Wikimedia Commons – авторството е задължително по лиценза
        return f'Снимка: {a or "неизвестен автор"} / Wikimedia Commons, {m.get("l", "")}'.strip(', ')
    src = 'Unsplash' if str(pid).startswith('u') else 'Pexels'
    return f'Илюстративна снимка{": " + a if a else ""} / {src}'

def credit_html(pid):
    import html
    m = ((M or {}).get('meta') or {}).get(str(pid), {})
    t = html.escape(credit(pid))
    if str(pid).startswith('c') and m.get('u'):
        lic = html.escape(m.get('l') or '')
        t = t.replace('Wikimedia Commons', f'<a href="{html.escape(m["u"])}" rel="nofollow noopener" target="_blank">Wikimedia Commons</a>')
        if m.get('lu') and lic: t = t.replace(lic, f'<a href="{html.escape(m["lu"])}" rel="nofollow noopener" target="_blank">{lic}</a>') + ', изрязана'
    return t

def assign(items, last=8, posted=12):
    """Снимка за новините, които още нямат. Новина, която вече има снимка, я запазва (същата е и във Facebook) –
    нова снимка се дава само ако старата е махната от библиотеката или е закачена ръчно (pin.json).
    Новата снимка не повтаря снимките на съседните `last` новини (по дата) и на последните `posted` публикувани (по време на добавяне)."""
    def _cr(i, p):
        if str(p).startswith(('c', 'm')): i['cr'] = credit(p)
        else: i.pop('cr', None)
    by_added = sorted(items, key=lambda i: (i.get('added') or '', i.get('date', ''), i.get('time', '')), reverse=True)
    pub = [i['img'] for i in by_added if live(i.get('img'))][:posted]
    recent = []
    for i in sorted(items, key=lambda i: (i.get('date', ''), i.get('time', '')), reverse=True):
        if i.get('type') == 'ПТП' and 'train' in features(i): i['icon'] = 'train'
        pin = PIN.get(i.get('id') or '')
        if i.get('geo') and not pin:                     # новина по АПИ – снимка-карта на участъка вместо илюстрация
            try:
                import apimap
                mp = apimap.map_id(i)
                if live(mp) or apimap.render(i['geo'], mp):
                    i['img'] = mp; _cr(i, mp); continue
            except Exception as e:
                print('карта на участъка', i.get('id'), e)
        cur = pin if pin and live(pin) else i.get('img')
        if live(cur):
            i['img'] = cur; recent.append(cur); _cr(i, cur)
            continue
        p = pick(i, used=set(recent[-last:]) | set(pub))
        if p:
            i['img'] = p; recent.append(p); pub.insert(0, p); _cr(i, p)