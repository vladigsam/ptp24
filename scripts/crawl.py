#!/usr/bin/env python3
"""ПТП 24 – ежечасно обхождане: ОДМВР (пътни съобщения) + новини и съдебни дела за ПТП.
Без външни библиотеки. Claude API се вика само когато има нови заглавия."""
import json, os, re, sys, html, hashlib, random, email.utils, urllib.request, urllib.error, urllib.parse, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEWS = os.path.join(ROOT, 'novini', 'news.json')
TZ = ZoneInfo('Europe/Sofia')
NOW = dt.datetime.now(TZ)
UA = {'User-Agent': 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)'}
MODEL = os.environ.get('PTP24_MODEL', 'claude-sonnet-5-5')
TOKEN = os.environ.get('ANTHROPIC_ACCESS_TOKEN', '')
MAX_ITEMS = 80

SLUGS = {'Благоевград':'blagoevgrad','Бургас':'burgas','Варна':'varna','Велико Търново':'veliko-tarnovo','Видин':'vidin','Враца':'vratza','Габрово':'gabrovo','Добрич':'dobrich','Кърджали':'kardjali','Кюстендил':'kustendil','Ловеч':'lovech','Монтана':'montana','Пазарджик':'pazardjik','Перник':'pernik','Плевен':'pleven','Пловдив':'plovdiv','Разград':'razgrad','Русе':'ruse','Силистра':'silistra','Сливен':'sliven','Смолян':'smolyan','София област':'sofia','Стара Загора':'stara-zagora','Търговище':'targovishte','Хасково':'haskovo','Шумен':'shumen','Ямбол':'yambol','София (столица)':'sdvr'}
REGIONS = list(SLUGS)
EXTRA = {'ГДПБЗН': 'gdpbzn', 'ГДНП': 'gdnp'}   # пожарна (техническа помощ при ПТП) и Национална полиция – същата система като ОДМВР
TYPES = {'ПТП', 'Съдебна хроника', 'Анализ'}
ICONS = {'car', 'truck', 'bus', 'pileup', 'gavel'}
MONTHS = {'Януари':1,'Февруари':2,'Март':3,'Април':4,'Май':5,'Юни':6,'Юли':7,'Август':8,'Септември':9,'Октомври':10,'Ноември':11,'Декември':12}
ROAD = re.compile(r'ПТП|катастроф|гонк|конфискац|автобус|тир|пътнотранспорт|пътна полиция|пострада|пешеход|водач|шофьор|мотоцикл|велосипед|блъсна|самокат|скорост|дрогиран|промил|дрифт|гуми|организация(та)? на движение|движението по|на пътя|път I|път II|магистрал|АМ „|пътни|пътен', re.I)
NOT_ROAD = re.compile(r'регистрац|регистрационн|самоличност', re.I)
QUERIES = ['катастрофа', 'ПТП загинал', 'блъсна пешеходец', 'тежка катастрофа магистрала',
           'присъда катастрофа шофьор', 'съд причинил смърт катастрофа', 'катастрофа обвинение шофьор',
           'пътен инцидент', 'загина на пътя', 'моторист катастрофа', 'верижна катастрофа', 'блъснат велосипедист',
           'кола се обърна', 'тир катастрофа', 'катастрофа ранени', 'катастрофа автобус', 'блъсна дете',
           'дрогиран шофьор катастрофа', 'пиян шофьор катастрофа', 'катастрофа влак кола',
           # дела за пътни нарушения без катастрофа и катастрофи в чужбина с българи
           'гонка шофьор съд', 'конфискация автомобил пиян шофьор', 'дрифт глоба съд',
           'българи катастрофа чужбина', 'загинали българи катастрофа', 'български шофьор катастрофа Германия OR Италия OR Гърция OR Турция OR Румъния',
           # сайтове, които не допускат автоматичен достъп – новините им идват чрез Google News
           *[f'(катастрофа OR ПТП OR блъсна OR загина) site:{d}' for d in ('blitz.bg', 'btvnovinite.bg', 'marica.bg', 'trud.bg', 'novinite.bg', 'plevenzapleven.bg', 'bta.bg', 'bntnews.bg', 'trafficnews.bg')],
           '(вещо лице OR автоексперт OR "пътна безопасност") site:bntnews.bg',
           # съдебна хроника за ПТП от bTV и БНТ
           *[f'(съд OR присъда OR обвинение OR "вещо лице" OR експертиза OR прокуратура) (катастрофа OR ПТП OR блъснал) site:{d}' for d in ('btvnovinite.bg', 'bntnews.bg')]]
CRASH = re.compile(r'ПТП|катастроф|гонк|конфискац|пиян водач|пиян шофьор|дрогиран|пътнотранспортн|пострада|блъсна|блъснат|загина|ранен|сблъс|удари|обърна|излезе от пътя|пешеход|велосипедист|мотоциклетист|самокат', re.I)
MAX_GOOGLE, MAX_OD, PER_OD = 40, 150, 8
# редове от бюлетините с обобщение за денонощието (брой ПТП, тежки, леки, ранени) – записват се за статистиката по области
STAT_RE = re.compile(r'(?=.*(пътнотранспортн|ПТП|катастроф))(?=.*(\d|един|една|две|два|три|четири|пет|шест|седем|осем|девет|десет))(?=.*(тежк|леки|лек[ио] |регистриран|посетени|ранен|загинал|материални щети|денонощ))', re.I)
DNEVNO = {}
# еднократно пре-четене на бюлетините за няколко дни назад (OD_DAYS>1, пуска се ръчно от GitHub Actions)
OD_DAYS = max(1, int(os.environ.get('OD_DAYS') or 1))
# Бърза проверка само на ОДМВР (на всеки 15 мин. през деня): часовото пълно обхождане е в :23 (Cloudflare ptp24-cron).
ONLY_OD = os.environ.get('ONLY_OD') == '1' or (os.environ.get('ONLY_OD') != '0' and not (20 <= dt.datetime.now(ZoneInfo('Europe/Sofia')).minute < 36))
# Само АПИ: пуска се веднага от api-pat.yml при ново ПТП в данните на АПИ (rezhim=api) – без ОДМВР и без медии.
ONLY_API = os.environ.get('ONLY_API') == '1'
if ONLY_API: ONLY_OD = True
VREME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'novini', 'odmvr_vreme.json')
FIRST = {}   # кога за пръв път виждаме всяко съобщение на ОДМВР / прокуратурата
RESCAN = OD_DAYS > 1
OD_BUDGET = float(os.environ.get('OD_BUDGET') or 4.0)   # таван в $ за едно пускане при пре-четене
if RESCAN: MAX_OD, PER_OD = 1500, 12 * OD_DAYS
SPENT = [0.0]

def cost(us):
    """Цена на една заявка в $ – Claude Sonnet 5.5 (за 1 млн. токена): вход 2, изход 10, кеш 5 мин 2.50, кеш 1 ч 4, четене от кеш 0.10; търсене 0.01."""
    us = us or {}
    w = us.get('cache_creation_input_tokens') or 0
    w1 = (us.get('cache_creation') or {}).get('ephemeral_1h_input_tokens') or 0
    return ((us.get('input_tokens') or 0) * 2 + (w - w1) * 2.5 + w1 * 4 + (us.get('cache_read_input_tokens') or 0) * 0.1
            + (us.get('output_tokens') or 0) * 10) / 1e6 + 0.01 * ((us.get('server_tool_use') or {}).get('web_search_requests') or 0)

# ---------- щадящ режим към mvr.bg: всяка ОДМВР – по графика на нейния бюлетин (виж _gap), до 8 на пускане ----------
import threading, time, atexit
MVR_STAMP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'novini', 'mvr_last.json')
MVR_GAP = int(os.environ.get('MVR_GAP_MIN') or 58)        # минути между две проверки на една и съща ОДМВР (и на картата)
try: _ST = json.load(open(MVR_STAMP, encoding='utf-8'))
except Exception: _ST = {}
if not isinstance(_ST.get('reg'), dict): _ST = {'reg': {}, 'karta': _ST.get('t', '')}
def _due(iso):
    try: return (NOW - dt.datetime.fromisoformat(iso)).total_seconds() >= MVR_GAP * 60
    except Exception: return True
_UNITS = REGIONS + list(EXTRA)
_CAP = int(os.environ.get('MVR_CAP') or 8)                # до 8 ОДМВР на пускане
# График по обичайния час на бюлетина на всяка ОДМВР (медиана на първото виждане от novini/odmvr_vreme.json, последните 30):
#   от 30 мин преди до 2 ч след обичайния час – на всеки 30 мин; иначе 07:00–20:00 – на 3 ч; нощем – на 6 ч.
def _usual():
    try: v = json.load(open(VREME, encoding='utf-8'))
    except Exception: v = {}
    by = {}
    for x in sorted((x for x in v.values() if isinstance(x, dict) and x.get('b') == 1 and x.get('t')), key=lambda x: x['t']):
        by.setdefault(x.get('r'), []).append(int(x['t'][11:13]) * 60 + int(x['t'][14:16]))
    out = {}
    for r, a in by.items():
        a = sorted(a[-30:]); out[r] = a[len(a) // 2]
    return out
USUAL = _usual()
def _gap(u):
    m = NOW.hour * 60 + NOW.minute
    c = USUAL.get(u, 600)                                  # без данни – 10:00
    if c - 30 <= m <= c + 120: return 25, 0              # около обичайния час – първи по ред
    return (180, 1) if 7 * 60 <= m < 20 * 60 else (360, 1)
def _late(u):
    g, pr = _gap(u)
    try: age = (NOW - dt.datetime.fromisoformat(_ST['reg'].get(u, ''))).total_seconds() / 60
    except Exception: age = 1e9
    return age >= g, pr, -age
SEL = [u for u in sorted(_UNITS, key=lambda u: _late(u)[1:]) if _late(u)[0]][:_CAP]
# еднократно ръчно пре-четене на избрани ОДМВР (od_units при ръчно пускане) – една по една, с пауза между тях
OD_UNITS = [u.strip() for u in (os.environ.get('OD_UNITS') or '').split(',') if u.strip() in _UNITS]
OD_UNIT_PAUSE = float(os.environ.get('OD_UNIT_PAUSE') or 30)
if OD_UNITS: SEL = OD_UNITS
if ONLY_API: SEL = []
KARTA_DUE = _due(_ST.get('karta', ''))
MVR_OK = bool(SEL)
MVR_USED, KARTA_DONE = [False], [False]
_MVR_LOCK, _MVR_T = threading.Lock(), [0.0]
MVR_PAUSE = float(os.environ.get('MVR_PAUSE') or 10)    # секунди между две заявки към mvr.bg
MVR_BUDGET = float(os.environ.get('MVR_BUDGET') or 600)  # най-много 10 мин заявки към mvr.bg в едно пускане (таван на времето)
_MVR_T0 = [0.0]

@atexit.register
def _mvr_stamp():                                         # записва кога е проверена всяка ОДМВР (и картата)
    if not (MVR_USED[0] or KARTA_DONE[0]): return
    now = NOW.isoformat(timespec='seconds')
    if MVR_USED[0]: _ST['reg'].update({u: now for u in SEL})
    if KARTA_DONE[0]: _ST['karta'] = now
    json.dump(_ST, open(MVR_STAMP, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def get(url, timeout=25):
    if 'mvr.bg' in url:
        with _MVR_LOCK:                                   # една по една, с пауза
            if not _MVR_T0[0]: _MVR_T0[0] = time.time()
            if time.time() - _MVR_T0[0] > MVR_BUDGET: raise RuntimeError('mvr.bg – изчерпан таван на времето за това пускане')
            w = MVR_PAUSE - (time.time() - _MVR_T[0])
            if w > 0: time.sleep(w)
            _MVR_T[0] = time.time(); MVR_USED[0] = True
    if 'bta.bg' in url:                                   # БТА – само лентата „Официални съобщения“, 1 заявка на час (08:00–20:00 ч.)
        if url != BTA_OF: raise RuntimeError('bta.bg – статиите не се отварят (само лентата „Официални съобщения“)')
        if not BTA_OK or BTA_USED[0]: raise RuntimeError('bta.bg – само 1 заявка на час (08:00–20:00 ч.)')
        BTA_USED[0] = True
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')

def log(*a): print(*a, file=sys.stderr, flush=True)

# ---------- ОДМВР ----------
A_RE = re.compile(r'<a[^>]+href="([^"]*?/(?:%D0%BD%D0%BE%D0%B2%D0%B8%D0%BD%D0%B8|новини)/(\d+))"[^>]*>(.*?)</a>', re.S | re.I)
DATE_RE = re.compile(r'(\d{1,2}) (' + '|'.join(MONTHS) + r') (20\d\d)')

SEC_RE = re.compile(r'href="([^"]*?/(?:%D0%BF%D1%80%D0%B5%D1%81%D1%86%D0%B5%D0%BD%D1%82%D1%8A%D1%80|пресцентър)/(?:%D0%BD%D0%BE%D0%B2%D0%B8%D0%BD%D0%B8|новини|%D0%B8%D0%BD%D1%84%D0%BE%D1%80%D0%BC%D0%B0%D1%86%D0%B8%D0%BE%D0%BD%D0%B5%D0%BD-%D0%B1%D1%8E%D0%BB%D0%B5%D1%82%D0%B8%D0%BD|информационен-бюлетин))"', re.I)
ITEM_RE = re.compile(r'<a[^>]+href="([^"]*?/(?:%D0%BD%D0%BE%D0%B2%D0%B8%D0%BD%D0%B8|новини|%D0%B8%D0%BD%D1%84%D0%BE%D1%80%D0%BC%D0%B0%D1%86%D0%B8%D0%BE%D0%BD%D0%B5%D0%BD-%D0%B1%D1%8E%D0%BB%D0%B5%D1%82%D0%B8%D0%BD|информационен-бюлетин)/(\d+))"[^>]*>(.*?)</a>', re.S | re.I)
HOMES = {}

def near_date(page, m):
    after = DATE_RE.search(page[m.end(): m.end() + 600])
    seg = page[max(0, m.start() - 600): m.start()]
    before = list(DATE_RE.finditer(seg))
    db = before[-1] if before else None
    da = (len(seg) - db.end()) if db else 10**6
    dafter = after.start() if after else 10**6
    d = db if da <= dafter else after
    return f'{d.group(3)}-{MONTHS[d.group(2)]:02d}-{int(d.group(1)):02d}' if d else ''

def odmvr():
    out = {}
    for reg, slug in SLUGS.items():
        if reg not in SEL: continue                   # тази ОДМВР е проверена през последния час
        rec = {'site': f'https://www.mvr.bg/{slug}'}
        try:
            page = get(rec['site'])
            HOMES[reg] = page
            best = None
            for m in A_RE.finditer(page):
                title = html.unescape(re.sub(r'<[^>]+>', '', m.group(3))).strip()
                title = re.sub(r'\s+', ' ', title)
                if len(title) < 20 or not ROAD.search(title) or NOT_ROAD.search(title):
                    continue
                after = DATE_RE.search(page[m.end(): m.end() + 600])
                seg = page[max(0, m.start() - 600): m.start()]
                before = list(DATE_RE.finditer(seg))
                db = before[-1] if before else None
                da = (len(seg) - db.end()) if db else 10**6   # разстояние до датата преди връзката
                dafter = after.start() if after else 10**6
                d = db if da <= dafter else after
                date = f'{d.group(3)}-{MONTHS[d.group(2)]:02d}-{int(d.group(1)):02d}' if d else ''
                url = urllib.parse.urljoin('https://www.mvr.bg/', m.group(1))
                if not best or date > best['date']:
                    best = {'date': date, 'title': title[:160], 'url': url}
            if best:
                rec['last'] = best
        except Exception as e:
            log('ОДМВР', reg, e)
            rec['_err'] = True
        out[reg] = rec
    return out

# ---------- Съобщения и бюлетини на всички 28 ОДМВР ----------
def body_paras(page):
    m = re.search(r'class="page-content"[^>]*>(.*?)(?:class="share-widget|</main>)', page, re.S)
    part = m.group(1) if m else page
    part = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', part, flags=re.S)
    part = re.sub(r'<br\s*/?>|</(?:p|div|li|h\d|tr)>', '\n', part, flags=re.I)
    paras = [re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', p))).strip() for p in part.split('\n')]
    return [p for p in paras if p and not p.startswith('<')]

def od_region(reg, seen):
    home = HOMES.get(reg) or ''
    secs = []
    for h in SEC_RE.findall(home):
        u = urllib.parse.urljoin('https://www.mvr.bg/', h)
        if u not in secs: secs.append(u)
    days = {(NOW - dt.timedelta(days=k)).strftime('%Y-%m-%d') for k in range(OD_DAYS + 1)}
    links = []
    for su in secs[:3]:
        try:
            lp = get(su)
        except Exception as e:
            log('ОДМВР списък', reg, e); continue
        for m in ITEM_RE.finditer(lp):
            u = urllib.parse.urljoin('https://www.mvr.bg/', m.group(1))
            if near_date(lp, m) not in days or u in [x[0] for x in links]:
                continue
            t = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', m.group(3)))).strip()
            bul = 'бюлетин' in urllib.parse.unquote(m.group(1)).lower()
            FIRST.setdefault(u, {'t': NOW.isoformat(timespec='minutes'), 'r': reg, 'b': int(bul), 'n': t[:120]})
            if u in seen and not RESCAN:
                continue
            if bul or (ROAD.search(t) and not NOT_ROAD.search(t)):
                links.append((u, t, bul))
    out, done = [], []
    for u, t, bul in links[:10 + 3 * OD_DAYS]:
        try:
            paras = body_paras(get(u))
        except Exception as e:
            log('ОДМВР статия', reg, e); continue
        done.append(u)
        if bul:     # от бюлетина – само абзаците за ПТП
            stat = [p for p in paras if len(p) <= 260 and STAT_RE.search(p)]
            if stat and reg in SLUGS: DNEVNO.setdefault(reg, []).extend(x for x in stat if x not in DNEVNO.get(reg, []))
            ptp = [p for p in paras if len(p) > 60 and CRASH.search(p)]
            for k, p in enumerate(ptp[:12]):
                out.append({'title': p[:900], 'source': (f'ОДМВР – {reg}' if reg in SLUGS else reg) + ' (бюлетин)', 'url': u, 'od': True})
        else:
            txt = ' '.join(paras)[:1200]
            if CRASH.search(t + ' ' + txt):
                out.append({'title': t + ' – ' + txt, 'source': f'ОДМВР – {reg}' if reg in SLUGS else reg, 'url': u, 'od': True})
    return out, done

def od_candidates(seen):
    res, done = [], []
    regs = [r for r in REGIONS + list(EXTRA) if r in SEL]
    if OD_UNITS:                          # ръчно пре-четене – една ОДМВР след друга, с пауза между тях
        for k, r in enumerate(regs):
            if k: time.sleep(OD_UNIT_PAUSE)
            o, d = od_region(r, seen); log('пре-четене', r, len(o)); res += o[:PER_OD]; done += d
        return res[:MAX_OD], done
    with ThreadPoolExecutor(6) as ex:
        for o, d in ex.map(lambda r: od_region(r, seen), regs):
            res += o[:PER_OD]; done += d     # всяка област получава равен шанс (без азбучен таван)
    return res[:MAX_OD], done

# ---------- Прокуратура на Република България (prb.bg) – съобщения за ПТП ----------
PRB = 'https://prb.bg/bg/news/aktualno'
PRB_RX = re.compile(r'ПТП|пътнотранспорт|катастроф|самокатастроф|водач|шофьор|пешеход|велосипедист|мотоциклетист|промил|алкохол\w* при управление|без свидетелство за управление|блъсна|прегази|загина|автомагистрал', re.I)

def prb_candidates(seen):
    out, done = [], []
    for page in (PRB, PRB + '?p=2'):
        try:
            lp = get(page)
        except Exception as e:
            log('прокуратура списък', e); continue
        for m in re.finditer(r'href="(/bg/news/aktualno/(\d+)-[^"]+)"[^>]*>(.*?)</a>', lp, re.S):
            u = urllib.parse.urljoin('https://prb.bg/', html.unescape(m.group(1)))
            t = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', m.group(3)))).strip()
            if len(t) < 20 or u in done:
                continue
            FIRST.setdefault(u, {'t': NOW.isoformat(timespec='minutes'), 'r': 'Прокуратура', 'b': 0, 'n': t[:120]})
            if u in seen or not PRB_RX.search(t):
                continue
            try:
                body = ' '.join(body_paras(get(u)))[:1500]
            except Exception as e:
                log('прокуратура статия', e); continue
            done.append(u)
            if PRB_RX.search(t + ' ' + body):
                out.append({'title': t + ' – ' + body, 'source': 'Прокуратура на Република България', 'url': u, 'od': True})
            if len(out) >= 8: break
    return out, done

# ---------- БТА „Официални съобщения“ – съдилища, АПИ, ЦСМП, пожарна, общини (пълен текст в RSS) ----------
BTA_OF = 'https://www.bta.bg/bg/news/bulgaria/oficial-messages/rss'
# БТА ограничава честите заявки: най-много една заявка на час – само при пълното пускане в :23, от 08:00 до 20:00 ч.
_LT = dt.datetime.now(ZoneInfo('Europe/Sofia'))
BTA_OK = 20 <= _LT.minute < 30 and 8 <= _LT.hour < 20
BTA_USED = [False]
SKIP_OF = re.compile(r'^\s*(Прокуратура|ОДМВР|СДВР|МВР\b)', re.I)    # тях вече ги взимаме от prb.bg и mvr.bg

def rss_items(url):
    root = ET.fromstring(get(url))
    for it in root.iter('item'):
        t = re.sub(r'\s+', ' ', html.unescape(it.findtext('title') or '')).strip()
        d = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', it.findtext('description') or ''))).strip()
        yield t, d, (it.findtext('link') or '').strip(), it.findtext('pubDate') or ''

def fresh(pub, hours=30):
    try: return (NOW - email.utils.parsedate_to_datetime(pub)).total_seconds() < hours * 3600
    except Exception: return True

def bta_official(seen):
    out, done = [], []
    try: lst = list(rss_items(BTA_OF))
    except Exception as e:
        log('БТА официални', e); return out, done
    for t, d, u, pub in lst:
        if not u or u in seen or not fresh(pub) or SKIP_OF.search(t): continue
        FIRST.setdefault(u, {'t': NOW.isoformat(timespec='minutes'), 'r': 'БТА офиц.', 'b': 0, 'n': t[:120]})
        if not (PRB_RX.search(t + ' ' + d[:1500]) and CRASH.search(t + ' ' + d[:1500])): continue
        done.append(u)
        out.append({'title': t + ' – ' + d[:1500], 'source': 'БТА – ' + (t.split(':')[0].strip()[:50] if ':' in t[:60] else 'официално съобщение'), 'url': u, 'od': True})
        if len(out) >= 10: break
    return out, done

# ---------- АПИ „Сега на пътя“ – ново ПТП веднага (данните се събират на 15 мин в ptp24.eu/api/pat) ----------
API_PAT = 'https://ptp24.eu/api/pat'
API_SRC = 'АПИ – Сега на пътя'
API_URL = 'https://traffic.api.bg/#'           # + id на събитието (уникален адрес на източника)
API_MAX_H = 6                                   # само събития, започнали през последните 6 часа

def _sof(iso):
    try: return dt.datetime.fromisoformat(str(iso).replace('Z', '+00:00')).astimezone(TZ).strftime('%d.%m.%Y %H:%M')
    except Exception: return ''

def _mid(geo):
    """Представителна точка на участъка по АПИ: точката на ПТП, а без нея – средата на първата линия."""
    try:
        if geo.get('p'): return geo['p']
        l = geo['l'][0]; return l[len(l) // 2]
    except Exception: return None

def api_twin(geo, start, items):
    """Същото ПТП, въведено от АПИ повторно с нов номер: до 1 km и до 6 ч. от вече публикувана новина по АПИ."""
    m = _mid(geo)
    if not m or not start: return None
    for i in items:
        q = _mid(i.get('geo') or {})
        if not q or not i.get('time'): continue
        try: t = dt.datetime.strptime(i['date'] + ' ' + i['time'][:5], '%Y-%m-%d %H:%M').replace(tzinfo=TZ)
        except Exception: continue
        km = (((m[0] - q[0]) * 111.2) ** 2 + ((m[1] - q[1]) * 81.5) ** 2) ** 0.5   # 81,5 km за 1° дължина при ширина 43°
        if km <= 1 and abs((start - t).total_seconds()) <= 6 * 3600: return i['id']
    return None

def api_candidates(seen, items=()):
    """Нови ПТП от данните на АПИ – като официално съобщение (без web_search). Ключ в „seen“: api:<id>."""
    out, done = [], []
    try:
        raw = urllib.request.urlopen(urllib.request.Request(API_PAT + '?r=' + str(int(NOW.timestamp())), headers=UA), timeout=25).read()
        if raw[:2] == b'\x1f\x8b':
            import gzip; raw = gzip.decompress(raw)
        f = json.loads(raw.decode('utf-8')).get('f') or []
    except Exception as e:
        log('АПИ ПТП', e); return out, done
    lim = (NOW - dt.timedelta(hours=API_MAX_H)).astimezone(dt.timezone.utc).isoformat()[:16]
    for e in f:
        if e.get('k') != 'ptp' or not e.get('i'): continue
        key = 'api:' + str(e['i'])
        if key in seen or str(e.get('a') or e.get('u') or '')[:16] < lim: continue
        done.append(key)
        b = str(e.get('b') or '')
        do = _sof(b) if b and b < '9000' else 'до отстраняване'
        pt = ''   # координатите не влизат в текста – те са за картата на участъка (geo)
        txt = (f'ПТП по данни на АПИ (системата „Сега на пътя“): път {e.get("r") or "–"}; ОПУ {e.get("o") or "–"} (областта); '
               f'начало {_sof(e.get("a")) or "–"} ч.; край {do}. {e.get("x") or e.get("c") or ""}{pt}')
        geo = {}
        try:
            ls = [l for l in (e.get('l') or []) if isinstance(l, list) and len(l) > 1][:4]
            geo['l'] = [[[round(float(q[0]), 5), round(float(q[1]), 5)] for q in l[::max(1, len(l) // 60)] + [l[-1]]] for l in ls]
            if e.get('p'): geo['p'] = [round(float(e['p'][0][0]), 5), round(float(e['p'][0][1]), 5)]
        except Exception: geo = {}
        try: st = dt.datetime.fromisoformat(str(e.get('a')).replace('Z', '+00:00'))
        except Exception: st = None
        tw = api_twin(geo, st, items)
        if tw: log('АПИ – същото ПТП с нов номер, пропуснато', e['i'], '=', tw); continue
        out.append({'title': txt[:1500], 'source': API_SRC, 'url': API_URL + str(e['i']), 'od': True, 'api': True, 'geo': geo if (geo.get('l') or geo.get('p')) else None})
        if len(out) >= 5: break
    return out, done

# ---------- RSS на медиите (по-бързо от Google News) ----------
MEDIA_RSS = ['https://plevenzapleven.bg/feed/', 'https://nova.bg/rss/latest', 'https://www.dnes.bg/rss.php?today', 'https://dnes.dir.bg/feeds/rss',
             'https://www.24chasa.bg/rss', 'https://www.dariknews.bg/rss.php', 'https://www.actualno.com/rss',
             'https://www.plovdiv24.bg/rss.php', 'https://www.burgas24.bg/rss.php', 'https://www.varna24.bg/rss.php', 'https://www.ruse24.bg/rss.php']
# сайтове без работещ RSS – заглавията се взимат направо от началната страница
MEDIA_HTML = ['https://trafficnews.bg/', 'https://trafficnews.bg/trafik/', 'https://trafficnews.bg/krimi/', 'https://novini.bg/', 'https://www.flagman.bg/', 'https://www.moreto.net/', 'https://www.bgonair.bg/', 'https://bntnews.bg/',
              'https://www.monitor.bg/', 'https://www.standartnews.com/',
              # регионални
              'https://www.podtepeto.com/', 'https://www.novinata.bg/', 'https://www.burgasnews.com/', 'https://www.haskovo.net/',
              'https://www.yambolnews.net/', 'https://www.sliven.net/', 'https://www.struma.com/', 'https://www.gabrovonews.bg/', 'https://www.24rodopi.com/', 'https://www.moreto.net/',
              # от списъка на редакцията
              'https://glasnews.bg/', 'https://bulnews.bg/', 'https://www.dunavmost.com/', 'https://www.bgnes.bg/', 'https://news.bg/',
              'https://telegraph.bg/', 'https://pik.bg/', 'https://www.shum.bg/', 'https://borbabg.com/', 'https://iskra.bg/',
              'https://www.focus-news.net/', 'https://www.euronewsbulgaria.com/', 'https://kazanlak.com/',
              'https://dobrichonline.com/', 'https://kvorum.bg/',
              # Плевен и Русе
              'https://www.zapleven.com/', 'https://www.nabludatel.bg/', 'https://www.tvn.bg/', 'https://www.rusemedia.com/']
MEDIA_HTML = list(dict.fromkeys(MEDIA_HTML))
# при бързата проверка (на 15 мин) от медиите се взимат само тежките ПТП – там е важно да сме първи
BIG = re.compile(r'загина|загинал|почина|жертв|смъртт?|тежк\w* (?:катастроф|ПТП)|верижн|дете|деца|автобус|в критично състояние|опасност за живота', re.I)
MAX_MEDIA = 30
MAX_CANDS = 20

def html_items(url):
    """Заглавия от началната страница: връзки към същия сайт с текст за ПТП (без дата – само нови спрямо видяното)."""
    page, host = get(url), urllib.parse.urlparse(url).netloc.replace('www.', '')
    out, seen = [], set()
    for m in re.finditer(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        u = urllib.parse.urljoin(url, html.unescape(m.group(1)))
        t = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', m.group(2)))).strip()
        if len(t) < 30 or host not in urllib.parse.urlparse(u).netloc or u in seen: continue
        seen.add(u); out.append((t, '', u, ''))
    return out

def media_candidates(known_titles, taken):
    out = []
    def one(url):
        try:
            if url in MEDIA_HTML: return url, html_items(url)
            return url, list(rss_items(url))
        except Exception as e: return url, e
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, MEDIA_RSS + MEDIA_HTML))
    stat = {}
    for url, lst in res:
        host = urllib.parse.urlparse(url).netloc.replace('www.', '')
        if isinstance(lst, Exception): stat[host] = 'грешка: ' + str(lst)[:40]; continue
        n = 0
        for t, d, u, pub in lst:
            key = norm(t)
            if not t or not fresh(pub, 12) or key in known_titles or key in SEEN or key in taken: continue
            if not (CRASH.search(t) and ROAD.search(t + ' ' + d[:400])) or NOT_ROAD.search(t): continue
            taken.add(key); n += 1
            out.append({'title': t + (' – ' + d[:500] if d else ''), 'source': host, 'published': pub, 'key': key})
        stat[host] = n
    log('медии RSS', stat)
    return out[:MAX_MEDIA]

# ---------- месечен разход (приблизително) и таван за допълнителните източници ----------
RAZHOD = os.path.join(ROOT, 'novini', 'razhod.json')
LIMIT = float(os.environ.get('PTP24_LIMIT') or 100)    # $ на месец; над него – само ОДМВР, прокуратура и Google News

def month_spent():
    try: return float(json.load(open(RAZHOD, encoding='utf-8')).get(NOW.strftime('%Y-%m'), 0))
    except Exception: return 0.0

def save_spent():
    if SPENT[0] <= 0: return
    try: r = json.load(open(RAZHOD, encoding='utf-8'))
    except Exception: r = {}
    m = NOW.strftime('%Y-%m'); r[m] = round(float(r.get(m, 0)) + SPENT[0], 3)
    json.dump({k: r[k] for k in sorted(r)[-13:]}, open(RAZHOD, 'w', encoding='utf-8'), indent=0)

# ---------- същото събитие от няколко медии – отсява се локално, преди Claude (основният разход) ----------
STOPW = set("""катастрофа катастрофи катастрофата пътнотранспортно произшествие произшествието водач водачът водачка шофьор шофьорът
автомобил автомобила колата кола леки пострада пострадал пострадала пострадаха ранен ранена ранени загина загинал загинала тежка тежко
пътя след край между пред около заради които която който това този тази днес вчера снощи сутринта рано късно часа година годишен
годишна годишно жена момче момиче деца човек хора беше бяха няма само още много може също така вече била били сблъсък удар удари
блъсна блъснат блъсната камион мотоциклет мотор велосипед линейка полиция полицията спешна помощ болница болницата инцидент инцидента""".split())

CAPSTOP = {'птп', 'одмвр', 'мвр', 'сдвр', 'пътна', 'полиц', 'спешн', 'бърза', 'общин', 'облас', 'район', 'окръж', 'прокур', 'съдът', 'булев', 'улица',
           'автом', 'главе', 'катас', 'водач', 'лекия', 'тежка', 'загин', 'пешех', 'мотоц', 'велос', 'камио', 'линей', 'днеск', 'вчера', 'неделя', 'понед',
           'вторн', 'сряда', 'околов', 'бул', 'кв', 'ул', 'четвъ', 'петък', 'събот', 'декем', 'ноемв', 'януар', 'тракия', 'хемус', 'струма', 'марица'}

def stems(text):
    """Отличителни белези на съобщението: имена (селища, улици, марки) и числа (възраст, промили) – без първата дума на изречението."""
    out = set()
    for sent in re.split(r'(?<=[.!?|])\s+|\s[–-]\s', text or ''):
        ws = re.findall(r'[A-Za-zА-Яа-я0-9][\w,]*', sent)
        for w in ws[1:]:
            if w[0].isupper() and len(w) >= 4 and w.lower()[:5] not in CAPSTOP and w.lower()[:6] not in CAPSTOP:
                out.add(w.lower()[:6])
            elif re.fullmatch(r'\d+,\d+|\d{2,3}', w):
                out.add(w)
    return out

BIGC = {'софия', 'пловди', 'варна', 'бургас', 'русе', 'стара', 'загора', 'плевен', 'сливен', 'добрич', 'шумен', 'перник', 'хасков', 'ямбол', 'пазард',
        'благое', 'велико', 'търнов', 'габров', 'врачан', 'враца', 'кърджа', 'кюстен', 'монтан', 'ловеч', 'силист', 'търгов', 'разгра', 'смолян', 'видин', 'столич'}

def same_event(a, b):
    """Две съобщения – вероятно за едно и също ПТП: поне 2 общи белега (имена/числа) и поне половината от по-краткия набор."""
    if not a or not b: return False
    com = a & b
    names = {w for w in com if not w[0].isdigit() and w not in BIGC}   # общо име извън областните градове (там ПТП-тата са много)
    return len(com) >= 2 and len(com) >= 0.5 * min(len(a), len(b)) and (names or any(',' in w for w in com))

DEVEL = re.compile(r'обвиня|присъд|съд[ъа]?т?\b|прокур|почина|издъхна|изписа|арест|задържа', re.I)   # развитие по вече публикувано ПТП – не се маха

def recent_done(items, days=3):
    d0 = (NOW - dt.timedelta(days=days)).strftime('%Y-%m-%d'); out = list(items)
    for m in {d0[:7], NOW.strftime('%Y-%m')}:
        try: out += [x for x in json.load(open(os.path.join(ARCH_DIR, m + '.json'), encoding='utf-8')) if x['date'] >= d0]
        except Exception: pass
    return out

def prefilter(cands, done):
    """Маха кандидатите за вече публикувани събития и слива повтарящите се помежду си (едно извикване вместо няколко)."""
    pubs = [stems(i['title'] + ' ' + i.get('summary', '') + ' ' + i.get('place', '')) for i in done if not i.get('af')]
    afs = [(i['id'], stems(i['title'] + ' ' + i.get('summary', '') + ' ' + i.get('place', ''))) for i in done if i.get('af')]   # публикувани само по АПИ – не се махат, а допълват
    keep, groups, dropped = [], [], 0
    for c in cands:
        st = stems(c['title'][:400])
        if not DEVEL.search(c['title'][:200]) and any(same_event(st, p) for p in pubs):
            dropped += 1; continue
        for aid, ap in afs:
            if same_event(st, ap): c['title'] += f' | вероятно същото като [само АПИ id={aid}]'; break
        for g in groups:
            if same_event(st, g[0]):
                g[1]['title'] += f' | същото и в {c["source"]}'; dropped += 1; break
        else:
            groups.append((st, c)); keep.append(c)
    log('предварителен филтър: махнати', dropped, 'остават', len(keep))
    return keep

def save_vreme():
    """Кога за пръв път се вижда всяко съобщение (за да настроим честотата на проверките)."""
    try: old = json.load(open(VREME, encoding='utf-8'))
    except Exception: old = {}
    n = 0
    for u, v in FIRST.items():
        if u not in old: old[u] = v; n += 1
    if n:
        lim = (NOW - dt.timedelta(days=30)).isoformat()
        old = {u: v for u, v in old.items() if v.get('t', '') >= lim[:16]}
        json.dump(old, open(VREME, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    return n

# ---------- Кандидати от Google News RSS ----------
def candidates(known_titles, known_urls):
    seen, out = set(), []
    for q in QUERIES:
        url = 'https://news.google.com/rss/search?' + urllib.parse.urlencode({'q': q + ' when:1d', 'hl': 'bg', 'gl': 'BG', 'ceid': 'BG:bg'})
        try:
            root = ET.fromstring(get(url))
        except Exception as e:
            log('RSS', q, e); continue
        for it in root.iter('item'):
            t = (it.findtext('title') or '').strip()
            src = (it.findtext('source') or '').strip()
            if src and t.endswith(' - ' + src):
                t = t[: -len(src) - 3]
            key = norm(t)
            if not t or key in seen or key in known_titles or key in SEEN:
                continue
            seen.add(key)
            out.append({'title': t, 'source': src, 'published': it.findtext('pubDate') or ''})
    return out[:MAX_GOOGLE]

SEEN = set()

def norm(s):
    return re.sub(r'[^0-9a-zа-я]+', '', s.lower())[:80]

# ---------- Claude ----------
SYSTEM = """Ти си редактор на ПТП 24 – български новинарски сайт за пътнотранспортни произшествия и съдебни дела за ПТП, с бележка от автоексперт.
Получаваш списък със заглавия от последните часове. Задачата:
1. Избери само: (а) събития в България, които са ПТП (катастрофа, блъснат пешеходец/велосипедист, верижна катастрофа и т.н.) – като „ПТП“; (б) като „Съдебна хроника“: развитие по съдебно/досъдебно производство за вече настъпило ПТП (мярка за неотклонение, обвинение, присъда, обжалване, споразумение, протест пред съд или прокуратура) – дори да се споменават загиналите и пострадалите при ПТП, това не е ново ПТП; и съдебни и административни дела в България за тежки пътни нарушения и без ПТП – гонки, дрифт, управление след алкохол или наркотици, без книжка, конфискация на МПС, отменени глоби и наказания; (в) ПТП в чужбина, в които има загинали или пострадали български граждани, или участва български автобус или ППС с българска регистрация – с region „Чужбина“ и place „<населено място/път>, <държава>“. Пропусни всичко друго (криминални новини без пътна тема, политика, ПТП в чужбина без българи, реклами, общи кампании). При (в) не пиши „expert“.
2. Пропусни събитията от списъка „вече публикувани“. Обедини заглавия за едно и също събитие. Изключение – „[само АПИ id=…]“: в списъка „вече публикувани“ така са отбелязани новини, публикувани от ПТП 24 само по данни на АПИ. Ако сред новите заглавия или официалните съобщения има същото събитие (същият път/място и ден), НЕ го пропускай: напиши нова пълна новина по новите източници и добави поле "upd":"<id>". Тогава и „summary“, и „text“ започват с „Както ПТП 24 първи съобщи по данни на АПИ, …“ (едно изречение с данните от АПИ – път, участък, обход), а следват фактите от медиите, ОДМВР и др. по правилата по т. 4.
2а. СЪОБЩЕНИЯ С ИЗТОЧНИК „АПИ – Сега на пътя“: данни на Агенция „Пътна инфраструктура“ за ПТП, отразено в системата им. Пиши веднага кратка новина само по дадените данни – 1–2 абзаца, без разширяване и без web_search; type „ПТП“; killed и injured – 0, освен ако са посочени; "expert" – ""; region – областта по ОПУ; place – пътят и участъкът (напр. „път II-55, проход на Републиката“); time – началният час; в текста посочи „по данни на Агенция „Пътна инфраструктура“ (АПИ)“ и обхода/ограничението, ако е даден; източник {"name":"АПИ – Сега на пътя","url":<дадения URL>}.
3. За всяко избрано събитие провери с web_search и вземи фактите от поне един надежден източник. Ако не можеш да потвърдиш – пропусни го. Изключение: съобщенията в раздела „Официални съобщения“ (ОДМВР, ГДПБЗН, ГДНП, Прокуратура на Република България, съдилища, АПИ, ЦСМП и др. – и когато са публикувани чрез БТА) са официални – за тях НЕ търси с web_search; пиши само по дадения им текст и като източник посочи {"name":<източника, както е даден в квадратните скоби>,"url":<дадения URL>}. Областта (region) определи по мястото в текста. Ако в списъка със заглавия има и медия за същото събитие, добави и нея като източник.
4. Пиши на български, със свои думи (никога не копирай изречения от източника, най-много 8 поредни думи), неутрално, без сензация. Новината е собствен репортаж на ПТП 24: в „text“ не пиши „според <медия>“, „както съобщи <сайт>“, „по информация на <медия>“ – медиите са само в „sources“. Официалните данни посочвай с институцията: „по данни на ОДМВР – <област>“, „от полицията съобщиха“, „от прокуратурата уточниха“. Където е уместно (най-много веднъж в текста), посочи, че фактите са проверени: „при направена справка ПТП 24 установи, че…“, „след проверка на ПТП 24…“, „по проверени от ПТП 24 данни…“ – само за факти, потвърдени от източниците. Не пиши, че ПТП 24 е разговаряло с хора или институции, и не пиши „наш източник“, „наши информатори“, „очевидци разказаха пред ПТП 24“.
   „text“ е пълният преразказ – 2000–3000 знака, 4–6 абзаца, разделени с празен ред (\\n\\n). Обработи всичко, което източниците (вкл. от web_search) съдържат за събитието, без пълнеж и без повторения: (1) кога и къде – дата, час, път/улица, км, населено място, посока; (2) участниците – вид и марка на ППС, посока на движение, лента; (3) механизмът, доколкото е известен – маневра, мястото и частите на ППС, в които е настъпил ударът, крайните положения; (4) пътната обстановка – настилка и състоянието ѝ, видимост, светлата/тъмната част на денонощието, метеорологични условия, ако са известни; (5) последствията – загинали, пострадали, травми по данни на медиците, болница, затворено движение и обходен маршрут; (6) действията на институциите – проби за алкохол и наркотици и резултатите им, задържане, досъдебно производство, мярка, обвинение, етап на делото. Ако фактите са малко, текстът е по-къс – не ги допълвай.
   При тежко ПТП – със загинал, с 3 или повече пострадали, с 3 или повече ППС, с автобус или камион и пострадали, или със затворена автомагистрала/първокласен път – „text“ е разширен: 3500–5000 знака, 6–9 абзаца. Потърси с web_search (в рамките на общо 3 търсения) публикации за събитието и подреди фактите така: хронология (сигнал, пристигане на екипите); всеки участник поотделно (вид и марка на ППС, посока, лента, пътници); механизмът по фази – преди удара, ударът, след удара (крайни положения); пътната обстановка; спасителните действия (заклещени, разрязване, хеликоптер); травмите по данни на медиците и болниците; затварянето на движението и обходните маршрути; действията на полицията, прокуратурата и съда; сходни ПТП на същия участък, ако източниците ги споменават. Пак само факти от източниците – без пълнеж.
   СТИЛ – като раздел „Обстоятелства“ в автотехническа експертиза (не като новинарска статия): безлично или в трето лице, минало свършено време за установените събития („е настъпило“, „е управлявал“, „е реализирал удар“, „се е установил“, „е пострадал“); едно изречение – една мисъл; без емоции и без разговорни изрази. Подредба на абзаците: (1) „Произшествието е настъпило на <дата>, около <час> ч., на <път/улица, км>, в <място>, обл. <област>.“ + условията (светлата/тъмната част на денонощието, настилка и състоянието ѝ, видимост), ако са известни; (2) участниците: „Водачът – <възраст>-годишен мъж, е управлявал лек автомобил (л.а.) „<марка модел>“ по <улица/път> в посока от <…> към <…>.“; (3) механизмът: „При <маневра> е настъпил удар между предната част на л.а. „…“ и лявата странична част на л.а. „…“.“; (4) след удара: „След удара л.а. „…“ се е преобърнал и се е установил <къде>.“; (5) последствията: „В резултат на произшествието водачът на л.а. „…“ е пострадал и е транспортиран в <болница>.“; (6) действията на органите: „Водачите са изпробвани с техническо средство за употреба на алкохол – пробите са отрицателни. Образувано е досъдебно производство.“ НЕ пиши какво липсва или не е известно (без „В наличните данни не се съдържа информация…“, „няма сведения за…“, „не е посочено…“, „предстои да бъде изяснено“) – пиши само наличните факти и не гадай.
   Термини: ПТП / произшествие, лек автомобил (л.а.), товарен автомобил, ППС, водач, пътник, пешеходец, велосипедист, платното за движение, пътна лента, лента за насрещно движение, място на удара, крайно положение, пострадали лица, органите на МВР / служители на МВР, медицински екип. НЕ пиши: „към момента“, „по първоначални данни“, „на място пристига/пристигат“, „екип на полицията“, „инцидент“, „катастрофа/катастрофира“, „кола“, „шофьор“, „хора“, „блъсна“, „заби се“, „все още се изясняват“, „не е ясно“, „пътен инцидент“, „превозни средства“ (пиши „ППС“), сегашно историческо време („преобръща се“, „пристига“).
   „summary“ е кратко резюме от 2–3 изречения за списъка с новини и Facebook. Не посочвай имена на пострадали и загинали; на обвиняеми/осъдени – само инициали, ако са в източника. Не правиш правни изводи за вина. Не измисляй числа, места и часове – ако липсват, не ги пиши.
   „scene“ е списък с признаци на събитието за подбора на илюстративна снимка – само тези, които са верни за новината, от: rollover (преобръщане), offroad (напускане на пътя), pole_tree (удар в стълб/дърво/мантинела), crash_front, crash_rear, crash_side, rescue (заклещен, разрязване), fire, tow, pedestrian, crossing (на пешеходна пътека), bicycle, moto, scooter (тротинетка), truck, bus, alcohol, drugs, court, arrest, snow, fog, rain, works, jam, tyre (дупка, гума), speed, camera, night, highway, city.
4а. НОВИНА ОТ ЕКСПЕРТ. Когато новината е изказване, интервю или позиция на назован по име експерт (вещо лице, автоексперт, преподавател), първо провери с web_search неговото образование и ценз: висше образование и специалност (инж., магистър), научна степен и звание, преподавателска дейност, дали е вписан в списъка на вещите лица за автотехническа експертиза към съответния окръжен съд, публикации. Тогава „text“ започва с абзац, който го представя: „<звание, степен, име> е <длъжност/месторабота>. Притежава <образование>. <Вписан е в списъка на вещите лица за автотехническа експертиза към … / Участва като вещо лице по делото по назначение на …>.“ – само с проверени факти. Ако за някой от тези въпроси няма публично достъпни данни, в същия абзац постави въпроса публично и неутрално, без намеци: „ПТП 24 не откри публично достъпни данни за <образованието / квалификацията / вписването в списъка на вещите лица за автотехническа експертиза> на <име>.“ Следват тезите на експерта – всяка ясно посочена, преразказана с наши думи, по реда, в който са изложени; не намесвай други участници (страни, роднини, критици), ако не участват в самото интервю или изказване. Правилото по т. 4 за подредбата „Произшествието е настъпило…“ в този случай не се прилага.
5. „expert“ се пише САМО при новина за ПТП (при съдебна хроника – никога): със загинал; с тежко или средно тежко пострадал (по данните в новината – напр. фрактури, опасност за живота, настанен в болница в тежко или средно тежко състояние); или с 3 и повече пострадали (при всички останали – "") и САМО когато може да се каже нещо технически смислено по конкретното събитие – има описан механизъм, маневра, скорост, видимост, пешеходец, пътни условия или техническо състояние, а изясняването му предстои или е спорно. Остави „expert“ празен ("") при: споразумение с прокуратурата, окончателна присъда или решение, потвърдена/отменена присъда без спор по механизма, мярка за неотклонение, обвинение или задържане без данни за механизма, регресни и граждански искове за пари, новини с твърде малко факти, статистика без конкретно ПТП. Когато в ПТП участва пешеходец, велосипедист, мотоциклетист, водач на тротинетка или друг пострадал участник, бележката включва и необходимостта да се установи начинът му на движение – посока, темп/скорост, траектория и положение спрямо платното за движение и ППС в момента преди удара. Когато се пише, „expert“ е едно изречение по модела за вида ПТП (т. 10 от стила – започва със „Следва да се определи:“ или „Технически обосновано е да се определи:“) плюс изречението за съдебен лекар при пострадали; при „Анализ“ и „Пътна обстановка“ – техническото обяснение на описаното в новината (т. 9 от стила). Винаги логически вярно (т. 8) и свързано с конкретно обстоятелство от новината – по правилата в „СТИЛ ЗА БЕЛЕЖКАТА НА ЕКСПЕРТА“ по-долу. При ПТП със загинали, при ПТП, в които се споменава експертиза или вещо лице, и при всяко ПТП на АМ „Тракия“ – и трето изречение по т. 6 (независимост от натиск и интереси) или по т. 6б (ценз и обоснованост) – редувай ги; за автомагистралите – и т. 6а.
Отговори САМО с JSON масив (може и празен []), всеки елемент:
{"date":"YYYY-MM-DD","time":"HH:MM","region":<една от областите>,"place":"<място>","type":"ПТП"|"Съдебна хроника"|"Анализ","icon":"car"|"truck"|"bus"|"pileup"|"gavel","killed":<int>,"injured":<int>,"title":"<заглавие до 110 знака>","summary":"<2–3 изречения>","text":"<пълен преразказ 2000–3000 знака, при тежко ПТП 3500–5000, абзаци с \\n\\n>","scene":["<признаци>"],"expert":"<1–2 изречения>","case":"<само за съдебна хроника: етап, напр. Присъда на първа инстанция; Мярка за неотклонение – потвърдена от Апелативния съд>","sources":[{"name":"<медия>","url":"<пълен URL на статията>"}]}
Области: """ + ', '.join(REGIONS) + ', Чужбина. За ПТП в столицата използвай „София (столица)“; за ПТП извън България – „Чужбина“. icon: gavel за съдебна хроника; truck при тежкотоварен; bus при автобус; pileup при 3+ МПС; иначе car.'

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stil
import ilu
EXPERT_STYLE = stil.EXPERT_STYLE   # изразите са от експертизите на вещото лице – виж scripts/stil.py

# Токенът за Claude от GitHub OIDC изтича след ~10 минути – при по-дълго пускане (напр. пре-четене на ОДМВР) се опреснява.
_FED = {'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'federation_rule_id': 'fdrl_016dHVaQETbHVJthQMn1fNGQ',
        'organization_id': '1fc195fa-ac80-45fe-878e-5087fe6bd9fd', 'service_account_id': 'svac_018pYumiu1vkbE3UZyhDTdsn',
        'workspace_id': 'wrkspc_014ibSsUeb41JdwJ1raCpnfN'}
_TOK_T = [time.time()]
def refresh_token(force=False):
    global TOKEN
    if not TOKEN or (not force and time.time() - _TOK_T[0] < 420): return
    u, t = os.environ.get('ACTIONS_ID_TOKEN_REQUEST_URL'), os.environ.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN')
    if not u or not t: return
    try:
        r = urllib.request.Request(u + '&audience=' + urllib.parse.quote('https://api.anthropic.com'), headers={'Authorization': 'Bearer ' + t})
        jwt = json.load(urllib.request.urlopen(r, timeout=30))['value']
        r = urllib.request.Request('https://api.anthropic.com/v1/oauth/token', data=json.dumps(dict(_FED, assertion=jwt)).encode(),
                                   headers={'content-type': 'application/json'})
        TOKEN = json.load(urllib.request.urlopen(r, timeout=60))['access_token']
        _TOK_T[0] = time.time(); log('токенът за Claude е опреснен')
    except Exception as e:
        log('опресняване на токена', e)

def ask_text(system, user, max_tokens):
    """Обикновено извикване на Claude без инструменти (за преработка на бележките)."""
    refresh_token()
    body = {'model': MODEL, 'max_tokens': max_tokens, 'system': system, 'messages': [{'role': 'user', 'content': user}]}
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
        headers={'authorization': f'Bearer {TOKEN}', 'anthropic-version': os.environ.get('ANTHROPIC_VERSION', '2023-06-01'),
                 'content-type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.load(r)
    us = res.get('usage') or {}
    SPENT[0] += cost(us)
    return ''.join(b.get('text', '') for b in res.get('content', []) if b.get('type') == 'text')

def ensure_style(lst):
    """Всяка нова бележка се проверява; отклоненията се преработват, после – поправка на думите; ако пак не е в стила – бележката отпада."""
    bad = [i for i in lst if stil.needs_fix(i)]
    for k in range(0, len(bad), 20):
        try:
            new = stil.rewrite(bad[k:k + 20], ask_text) if TOKEN else {}
        except Exception as e:
            log('стил', e); new = {}
        for i in bad[k:k + 20]:
            t = new.get(i['id']) or stil.fallback(i)
            i['expert'] = '' if stil.problems(t) else t
    if bad: log('стил: преработени бележки', len(bad))

def call_claude(cands, published):
    refresh_token()
    body = {
        'model': MODEL, 'max_tokens': 24000,
        'system': [{'type': 'text', 'text': SYSTEM + '\n\n' + EXPERT_STYLE, 'cache_control': {'type': 'ephemeral', 'ttl': '1h'}}],   # кеш за 1 час (проверките са на 15 мин; всяко ползване го подновява)
        'tools': [{'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 3}],
        'messages': [{'role': 'user', 'content':
            f'Днес е {NOW:%Y-%m-%d %H:%M} (София).\n\nНови заглавия:\n' +
            '\n'.join(f'- {c["title"]} ({c["source"]}, {c["published"]})' for c in cands if not c.get('od')) +
            '\n\nОфициални съобщения (ОДМВР, пожарна, прокуратура, съдилища, АПИ и др.):\n' +
            '\n'.join(f'- [{c["source"]}] {c["title"]} URL: {c["url"]}' for c in cands if c.get('od')) +
            '\n\nВече публикувани (не ги повтаряй):\n' + '\n'.join(f'- {t}' for t in published[:40]) +
            '\n\nБележката на експерта (ако се пише) започва със „Следва да се определи:“ или „Технически обосновано е да се определи:“ (не „Експертизата следва да…“) и следва модела за вида ПТП по т. 10 от стила; при съдебна хроника – без бележка.'}]}
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
        headers={'authorization': f'Bearer {TOKEN}', 'anthropic-version': os.environ.get('ANTHROPIC_VERSION', '2023-06-01'),
                 'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        log('Claude HTTP', e.code, e.read().decode('utf-8', 'replace')[:1500])
        raise
    text = ''.join(b.get('text', '') for b in res.get('content', []) if b.get('type') == 'text')
    m = re.search(r'\[.*\]', text, re.S)
    log('usage', res.get('usage'))
    us = res.get('usage') or {}
    SPENT[0] += cost(us)
    return json.loads(m.group(0)) if m else []

ENRICH_N = int(os.environ.get('ENRICH_N') or 0)   # 0 = старите новини не се допълват (по желание на редакцията)
_ENRICH_OLD = 4   # колко публикувани новини без пълен текст се допълват при едно пускане

SV = 2                                       # версия на стила на преразказа; по-стари текстове се преработват
BAD = re.compile(r'към момента|по първоначални данни|на място (?:пристига|пристигат|са изпратени|е изпратен)|екип(?:и|ът)? на полицията|инцидент|катастроф|\bкол(?:а|ата|и|ите)\b|шофьор|\bхора(?:та)?\b|блъсна|заби|все още се изясняват|не е ясно|превозни средства|преобръща се|установява се|пристига', re.I)
TEXT_STYLE = ('Ти си редактор на ПТП 24. Преработваш текстове за ПТП в стила на раздел „Обстоятелства“ от автотехническа експертиза. '
              'Не добавяй и не махай факти, числа, места и часове – само езика и подредбата. Правила:\n')

def restyle(items, n=8):
    """Текстовете с разговорни изрази или по-стара версия на стила – преработват се в стила на експертизите (без търсене, евтино)."""
    a = SYSTEM.index('   СТИЛ –'); b = SYSTEM.index('   „summary“')
    rules = SYSTEM[a:b]
    now = NOW.isoformat(timespec='seconds')[:13]
    todo = [i for i in items if (i.get('added') or '')[:13] == now and i.get('text') and not i.get('sx') and (i.get('sv') != SV or BAD.search(i['text'] + ' ' + i.get('summary', '')))][:n]
    for k in range(0, len(todo), 4):
        part = todo[k:k + 4]
        user = json.dumps({i['id']: {'summary': i['summary'], 'text': i['text']} for i in part}, ensure_ascii=False)
        try:
            out = ask_text(TEXT_STYLE + rules + '\nОтговори САМО с JSON обект {"<id>":{"summary":"...","text":"..."}} – абзаците в „text“ разделени с празен ред.', user, 9000)
            m = re.search(r'\{.*\}', out or '', re.S)
            got = json.loads(m.group(0)) if m else {}
        except Exception as e:
            log('стил на текста', e); continue
        for i in part:
            g = got.get(i['id']) or {}
            t = re.sub(r'\n{3,}', '\n\n', str(g.get('text') or '')).strip()
            if len(t) > 200:
                i['text'] = t[:9000]
                if g.get('summary'): i['summary'] = str(g['summary']).strip()
                i['sv'] = SV
            i['sx'] = 1                        # само един опит за преработка – без повторен разход
    log('стил на текста: преработени', len(todo))

NO_EXPERT = re.compile(r'споразумени|(?<!не е )(?<!не са )окончателн|влязл\w* в сила|регресен иск|обезщетени|мярк\w* за неотклонение|оставен\w* в ареста|постоянен арест', re.I)

OVR = os.path.join(ROOT, 'novini', 'ovr.json')

def apply_ovr(items):
    """Ръчни поправки от редакцията (novini/ovr.json: {"<id>": {"expert": "...", ...}}) – прилагат се при всеки обход."""
    try:
        o = json.load(open(OVR, encoding='utf-8'))
    except Exception:
        return 0
    n = 0
    for i in items:
        for k, v in (o.get(i.get('id')) or {}).items():
            if i.get(k) != v:
                i[k] = v; n += 1
    if n: log('ръчни поправки', n)
    return n

EXP_FROM = '2026-12-13T14:30'   # по решение на редакцията (13.12.2026): старите бележки са премахнати, новите – само за 10 %

def keep_expert(i):
    """Бележка на експерта: без съдебна хроника; само за новини след EXP_FROM и само за 1 от 10 (по id – равномерно)."""
    return (i.get('type') != 'Съдебна хроника' and str(i.get('added') or '') >= EXP_FROM
            and int(hashlib.md5(str(i.get('id')).encode()).hexdigest(), 16) % 10 == 0)

def ovr_expert_ids():
    """Новини с ръчно зададена от редакцията бележка (novini/ovr.json, поле „expert“) – тя винаги остава."""
    try: o = json.load(open(OVR, encoding='utf-8'))
    except Exception: return set()
    return {k for k, v in o.items() if isinstance(v, dict) and (v.get('expert') or '').strip()}

def prune_expert(items):
    n = 0; man = ovr_expert_ids()
    for i in items:
        if i.get('expert') and i.get('id') not in man and not keep_expert(i):
            i['expert'] = ''; n += 1
    if n: log('бележки на експерта: премахнати', n)
    return n

def drop_expert(items):
    """Бележка на експерта няма смисъл при приключени дела (споразумение, окончателна присъда) и процесуални новини – премахва се."""
    n = 0
    for i in items:
        if i.get('expert') and i.get('type') == 'Съдебна хроника' and NO_EXPERT.search(' '.join(str(i.get(k) or '') for k in ('case', 'title', 'summary'))):
            i['expert'] = ''; n += 1
    if n: log('бележки на експерта: премахнати при приключени/процесуални дела', n)

def enrich(items):
    """Пълен преразказ (и признаци за снимката) за публикувани новини, които имат само резюме – по ENRICH_N на пускане."""
    refresh_token()
    lim = (NOW - dt.timedelta(days=10)).strftime('%Y-%m-%d')
    todo = [i for i in sorted(items, key=lambda i: (i['date'], i.get('time', '')), reverse=True)
            if 'text' not in i and i['date'] >= lim and i.get('type') in ('ПТП', 'Съдебна хроника', 'Анализ')][:ENRICH_N]
    if not todo:
        return
    a = SYSTEM.index('4. Пиши на български'); b = SYSTEM.index('5. „expert“')
    sysm = ('Ти си редактор на ПТП 24. Получаваш публикувани новини (заглавие, резюме, източници). За всяка прочети източниците '
            'с web_search (и други публикации за същото събитие) и напиши пълния преразказ по правилата:\n' + SYSTEM[a:b] +
            '\nНе променяй фактите от резюмето, освен ако източникът ги уточнява. Ако не намериш повече факти – върни празен „text“.\n'
            'Отговори САМО с JSON обект {"<id>":{"text":"...","scene":["..."]}, ...}.')
    user = '\n\n'.join(f'id: {i["id"]}\nДата: {i["date"]} {i.get("time", "")}, {i.get("place", "")}, {i["region"]}\nЗаглавие: {i["title"]}\n'
                        f'Резюме: {i["summary"]}\nИзточници: ' + ', '.join(x['url'] for x in i.get('sources', [])) for i in todo)
    body = {'model': MODEL, 'max_tokens': 16000, 'system': sysm,
            'tools': [{'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 6}],
            'messages': [{'role': 'user', 'content': user}]}
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
        headers={'authorization': f'Bearer {TOKEN}', 'anthropic-version': os.environ.get('ANTHROPIC_VERSION', '2023-06-01'),
                 'content-type': 'application/json'})
    with urllib.request.urlopen(req, timeout=600) as r:
        res = json.load(r)
    us = res.get('usage') or {}
    SPENT[0] += cost(us)
    text = ''.join(x.get('text', '') for x in res.get('content', []) if x.get('type') == 'text')
    m = re.search(r'\{.*\}', text, re.S)
    got = json.loads(m.group(0)) if m else {}
    n = 0
    for i in todo:
        g = got.get(i['id']) or {}
        t = re.sub(r'\n{3,}', '\n\n', str(g.get('text') or '').replace('\r', '')).strip()
        if len(t) > len(i['summary']) + 200:
            i['text'] = t[:9000]; i['sv'] = SV; n += 1
        sc = [x for x in (g.get('scene') or []) if isinstance(x, str) and re.fullmatch(r'[a-z_]{2,15}', x)]
        if sc: i['scene'] = sc[:12]
        if not i.get('text'): i['text'] = ''      # не се опитва пак
    log('допълнени текстове', n, 'от', len(todo))

# Новина за съд/мярка/обвинение по вече настъпило ПТП – „Съдебна хроника“, не ново ПТП (не се брои в статистиката)
SUD_RX = re.compile(r'\bсъд(?:ът|а|ия|ии|илища)?\b|апелатив|прокурат|мярк\w* за неотклонение|обвин(?:ен|ена|ени|яем|ение)|присъд|осъд|оправда|подсъдим|споразумени|протест пред', re.I)
SUBITIE_RX = re.compile(r'(?:е|са) (?:загинал|пострадал|ранен|блъснат|прегазен)|(?:се е |е |са се )(?:ударил|блъснал|преобърнал|сблъскал|самокатастрофирал)|катастрофир|настъпи\w* (?:ПТП|удар)|\bблъсна\b|\bудари\b|\bпреобърна\b|загина\b', re.I)

def etap(t):
    if re.search(r'мярк|арест|под стража', t, re.I): return 'Мярка за неотклонение'
    if re.search(r'присъд|осъд|оправда', t, re.I): return 'Присъда'
    if re.search(r'споразумени', t, re.I): return 'Споразумение'
    if re.search(r'обвин', t, re.I): return 'Обвинение'
    if re.search(r'протест', t, re.I): return 'Протест'
    return 'Съдебно производство'

def sudebna(o):
    """ПТП → „Съдебна хроника“, ако заглавието е за съдебното производство, а не за самото произшествие."""
    if o.get('type') == 'ПТП' and o.get('region') != 'Чужбина' and SUD_RX.search(o.get('title') or '') \
            and not SUBITIE_RX.search(o.get('title') or ''):
        o['type'] = 'Съдебна хроника'; o['icon'] = 'gavel'; o['expert'] = ''
        if not o.get('case'): o['case'] = etap(o['title'])
        o['scene'] = list(dict.fromkeys((o.get('scene') or []) + ['court']))[:12]
    return o

def clean(it):
    try:
        if it.get('region') not in REGIONS + ['Чужбина'] or it.get('type') not in TYPES:
            return None
        if not re.fullmatch(r'20\d\d-\d\d-\d\d', it.get('date', '')):
            return None
        srcs = [s for s in it.get('sources', []) if re.match(r'https?://', s.get('url', '')) and s.get('name')]
        if not srcs or not it.get('title') or not it.get('summary'):
            return None
        o = {k: it.get(k, '') for k in ('date', 'time', 'region', 'place', 'type', 'title', 'summary', 'expert', 'case')}
        o['time'] = o['time'] if re.fullmatch(r'\d\d:\d\d', o['time'] or '') else ''
        o['icon'] = it.get('icon') if it.get('icon') in ICONS else ('gavel' if o['type'] == 'Съдебна хроника' else 'car')
        o['killed'] = max(0, int(it.get('killed') or 0)); o['injured'] = max(0, int(it.get('injured') or 0))
        o['sources'] = [{'name': s['name'][:60], 'url': s['url']} for s in srcs[:3]]
        o['title'] = o['title'][:140]
        u0 = o['sources'][0]['url']
        o['id'] = o['date'] + '-' + hashlib.sha1((u0 + (o['title'] if 'mvr.bg' in u0 else '')).encode()).hexdigest()[:8]
        if not o['case']: o.pop('case')
        sc = [x for x in (it.get('scene') or []) if isinstance(x, str) and re.fullmatch(r'[a-z_]{2,15}', x)]
        if sc: o['scene'] = sc[:12]
        t = re.sub(r'\n{3,}', '\n\n', str(it.get('text') or '').replace('\r', '')).strip()
        if len(t) > len(o['summary']) + 200:
            o['text'] = t[:9000]; o['sv'] = SV
        return sudebna(o)
    except Exception:
        return None



# ---------- „Експертът обяснява“ отговаря на част от въпросите в коментарите ----------
ANS = os.path.join(ROOT, 'novini', 'otgovori.json')
EXP_SYS = '''Ти си автоексперт (вещо лице по автотехника) в сайта ПТП 24. Получаваш нови коментари на читатели под новини за ПТП.
Избери САМО коментари, които съдържат ясен, логичен технически въпрос (скорост, спирачен път, видимост, опасна зона, механизъм на удара, техническо състояние, как се изследва нещо при експертиза) или въпрос за обективността и независимостта на експертизите – на него отговаряй по т. 6 от стила, без да коментираш конкретни хора и дела.
Пропусни: мнения, емоции, обиди, политически и правни въпроси (вина, наказание, присъда, обезщетение, застраховка), медицински въпроси и въпроси за конкретни хора.
Отговорът: 1–3 изречения на български, учтиво и неутрално, общо техническо обяснение какво и как се изследва. Не правиш изводи за вина, не даваш правни съвети, не твърдиш факти, които ги няма в новината, не гадаеш числа за конкретния случай. Ако без данни от делото не може да се каже – кажи го и обясни какво би изследвала експертизата. Спазвай стила по-долу.
Отговори САМО с JSON масив (може и празен []): [{"c":"<id на коментара>","t":"<отговор>"}], най-много 3 елемента.'''

def expert_replies(data, items):
    refresh_token()
    seen = set(data.get('kom_seen', []))
    recent = [i for i in items if i['date'] >= (NOW - dt.timedelta(days=4)).strftime('%Y-%m-%d')][:40]
    new = []
    for i in recent:
        try:
            lst = json.loads(get('https://ptp24.eu/api/komentari?id=' + urllib.parse.quote(i['id']), timeout=15))
        except Exception as e:
            log('коментари', i['id'], e); continue
        for c in lst:
            if c.get('i') and c['i'] not in seen and not c.get('x') and '?' in c.get('t', ''):
                new.append((i, c))
            seen.add(c.get('i'))
    data['kom_seen'] = list(seen)[-3000:]
    if not new:
        return 0
    random.shuffle(new)
    new = new[:12]
    body = {'model': MODEL, 'max_tokens': 1500, 'system': EXP_SYS + '\n\n' + EXPERT_STYLE, 'messages': [{'role': 'user', 'content':
        '\n\n'.join(f'Новина: {i["title"]}\n{i["summary"]}\nКоментар [{c["i"]}] от {c["n"]}: {c["t"][:800]}' for i, c in new)}]}
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
        headers={'authorization': f'Bearer {TOKEN}', 'anthropic-version': os.environ.get('ANTHROPIC_VERSION', '2023-06-01'),
                 'content-type': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.load(r)
    us = res.get('usage') or {}
    SPENT[0] += cost(us)
    text = ''.join(b.get('text', '') for b in res.get('content', []) if b.get('type') == 'text')
    m = re.search(r'\[.*\]', text, re.S)
    out = json.loads(m.group(0)) if m else []
    byc = {c['i']: i['id'] for i, c in new}
    ans = json.load(open(ANS, encoding='utf-8')) if os.path.exists(ANS) else {}
    n = 0
    for a in out[:3]:
        cid, t = str(a.get('c', '')), str(a.get('t', '')).strip()
        if stil.problems(t): t = stil.fix_words(t)
        if cid in byc and 10 < len(t) < 700 and not stil.problems(t) and random.random() < 0.7:   # произволно – не на всеки
            ans.setdefault(byc[cid], []).append({'c': cid, 't': t, 'd': NOW.isoformat(timespec='seconds')})
            n += 1
    keep = {i['id'] for i in items}
    ans = {k: v for k, v in ans.items() if k in keep}
    json.dump(ans, open(ANS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    log('експерт отговори', n, 'от', len(new))
    return n

# ---------- Статистика 2026 от началото на годината (ежедневната справка на МВР) ----------
YTD_PROMPT = ("Намери в интернет най-новата ежедневна справка на МВР (България) за пътнотранспортните произшествия "
    "и данните ОТ НАЧАЛОТО НА ГОДИНАТА: брой тежки ПТП, загинали, ранени, и ако е посочено – загиналите за същия период на миналата година. "
    "Използвай само числа, изрично посочени в справката на МВР или в медия, която я цитира (БТА, БНТ, БНР, Mediapool и др.). Не изчислявай и не предполагай. "
    "Отговори САМО с JSON обект: {\"to_date\":\"YYYY-MM-DD\" (последният ден, който включват данните),"
    "\"crashes\":<int>,\"killed\":<int>,\"injured\":<int>,\"killed_prev\":<int или null>,"
    "\"source_name\":\"<медия или МВР>\",\"source_url\":\"<пълен URL>\"}")

def ytd(prev):
    """Веднъж на ден питаме Claude (с търсене) за данните на МВР от началото на годината."""
    refresh_token()
    today = NOW.strftime('%Y-%m-%d')
    if prev and prev.get('checked', '')[:10] == today:
        return prev
    body = {'model': MODEL, 'max_tokens': 1200,
            'tools': [{'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 3}],
            'messages': [{'role': 'user', 'content': f'Днес е {NOW:%Y-%m-%d} (София). ' + YTD_PROMPT}]}
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
        headers={'authorization': f'Bearer {TOKEN}', 'anthropic-version': os.environ.get('ANTHROPIC_VERSION', '2023-06-01'),
                 'content-type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.load(r)
    us = res.get('usage') or {}
    SPENT[0] += cost(us)
    text = ''.join(b.get('text', '') for b in res.get('content', []) if b.get('type') == 'text')
    m = re.search(r'\{.*\}', text, re.S)
    if not m:
        raise ValueError('няма JSON')
    d = json.loads(m.group(0))
    to = str(d.get('to_date', ''))
    c, k, i = int(d['crashes']), int(d['killed']), int(d['injured'])
    url = str(d.get('source_url', ''))
    if not re.fullmatch(r'20\d\d-\d\d-\d\d', to) or to[:4] != today[:4] or not re.match(r'https?://', url):
        raise ValueError(f'невалидни данни {d}')
    if not (0 < k < 2000 and 0 < c < 20000 and 0 < i < 30000 and k < c):
        raise ValueError(f'неправдоподобни числа {d}')
    if prev and prev.get('year') == to[:4] and (to < prev['to_date'] or k < prev['killed'] or c < prev['crashes']):
        raise ValueError(f'по-стари данни от наличните {d}')
    kp = d.get('killed_prev')
    return {'year': to[:4], 'to_date': to, 'crashes': c, 'killed': k, 'injured': i,
            'killed_prev': int(kp) if isinstance(kp, (int, float)) and kp > 0 else None,
            'source': {'name': str(d.get('source_name') or 'МВР')[:60], 'url': url},
            'checked': NOW.isoformat(timespec='seconds')}

# ---------- Статични файлове за роботите (RSS, sitemap, предварително изобразена емисия) ----------
def esc(x): return html.escape(str(x or ''), quote=True)

def rfc822(i):
    try:
        t = dt.datetime.strptime(i['date'] + ' ' + (i.get('time') or '12:00'), '%Y-%m-%d %H:%M').replace(tzinfo=TZ)
    except Exception:
        t = NOW
    return t.strftime('%a, %d %b %Y %H:%M:%S %z')

def statics(items):
    rss = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>',
           '<title>ПТП 24 – катастрофи и пътни новини</title><link>https://ptp24.eu/</link>',
           '<description>ПТП, катастрофи и съдебна хроника от цяла България, следени денонощно и проверени.</description><language>bg</language>',
           f'<lastBuildDate>{NOW.strftime("%a, %d %b %Y %H:%M:%S %z")}</lastBuildDate>']
    for i in items[:40]:
        rss.append(f'<item><title>{esc(i["title"])}</title><link>https://ptp24.eu/n/{esc(i["id"])}</link>'
                   f'<guid isPermaLink="false">{esc(i["id"])}</guid><pubDate>{rfc822(i)}</pubDate>'
                   f'<category>{esc(i["type"])}</category><category>{esc(i["region"])}</category>'
                   f'<description>{esc(i["summary"])}</description></item>')
    rss.append('</channel></rss>')
    open(os.path.join(ROOT, 'rss.xml'), 'w', encoding='utf-8').write('\n'.join(rss))
    ip = os.path.join(ROOT, 'index.html')
    page = open(ip, encoding='utf-8').read()
    cards = '\n'.join(
        f'<article class="card" id="{esc(i["id"])}"><div class="kick"><span class="tag">{esc(i["type"])}</span>'
        f'<span>{esc(i["region"])} · {esc(i["date"])} {esc(i.get("time",""))}</span></div>'
        f'<h3><a href="/n/{esc(i["id"])}">{esc(i["title"])}</a></h3><p>{esc(i["summary"])}</p></article>' for i in items[:30])
    page2 = re.sub(r'<!--SEO-->.*?<!--/SEO-->', lambda m: '<!--SEO-->\n' + cards + '\n<!--/SEO-->', page, flags=re.S)
    if page2 != page:
        open(ip, 'w', encoding='utf-8').write(page2)

# ---------- Архив: всички новини по месеци (за търсене и избор по дата) ----------
ARCH_DIR = os.path.join(ROOT, 'novini', 'arhiv')

DROP = {'2026-12-15-a4998748', '2026-12-15-be162fd2',   # автоматични новини за доклада и становището по законопроекта – остават в таблицата „Етапи“
        '2026-12-01-7d9f4962',   # повторение на 2026-12-01-ac80517e (автобусът в Розино)
        '2026-12-02-ad06d3e6'}   # повторение на 2026-12-02-a2e28720 (ВСС, АМ „Тракия“) – остава тази, която е във Facebook

BIG_TOWNS = {norm(r.split(' ')[0]) for r in SLUGS} | {'софия', 'пловдив', 'варна', 'бургас', 'русе', 'стоб', 'автомагистрала'}
def town(place):
    """Селото/малкият град от мястото („с. Розино, община Карлово“ → „розино“); за областните градове – цялото място (там в един ден има много ПТП)."""
    p = re.sub(r'^\s*(?:с\.|село|гр\.|град|кв\.)\s*', '', place or '', flags=re.I)
    t = norm(re.split(r'[,(–-]', p)[0])
    small = t and t not in BIG_TOWNS and not re.match(r'(?:ам|път|автомагистрал|магистрал|бул|ул|пътя|главен|околовръст)', t)
    return t if small else '#' + norm(place)[:30]   # повторение на 2026-12-01-ac80517e (автобусът в Розино)

def archive(items):
    os.makedirs(ARCH_DIR, exist_ok=True)
    by = {}
    for i in items:
        if re.fullmatch(r'20\d\d-\d\d-\d\d', i.get('date', '')):
            by.setdefault(i['date'][:7], []).append(i)
    for m, lst in by.items():
        p = os.path.join(ARCH_DIR, m + '.json')
        old = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else []
        d = {x['id']: x for x in old if x['id'] not in DROP}
        for x in lst:
            y = dict(x); y.pop('top', None)
            d[x['id']] = y
        out = sorted(d.values(), key=lambda i: (i['date'], i.get('time', '')), reverse=True)
        json.dump(out, open(p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    for f in os.listdir(ARCH_DIR):          # бележките на експерта по старите месеци – по keep_expert
        if not re.fullmatch(r'20\d\d-\d\d\.json', f): continue
        p = os.path.join(ARCH_DIR, f); lst = json.load(open(p, encoding='utf-8'))
        if prune_expert(lst):
            json.dump(lst, open(p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    months = sorted((f[:-5] for f in os.listdir(ARCH_DIR) if re.fullmatch(r'20\d\d-\d\d\.json', f)), reverse=True)
    json.dump({'months': months}, open(os.path.join(ARCH_DIR, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False)

# ---------- Чернови за коментари (админ панела → „Чернови“; публикуват се само след одобрение) ----------
CH_SYS = """Подготвяш чернови за кратки коментари под новини за пътнотранспортни произшествия в сайта ПТП 24.
Черновите се преглеждат от редакцията и от служител, който ги публикува със своето име само ако е съгласен с тях.
За всяка новина напиши 2 различни чернови на български език:
– разговорни и кратки: 1–2 изречения, до 200 знака; естествен тон, както пише обикновен човек, без канцеларски изрази;
– различни по съдържание: напр. съчувствие или облекчение, практичен съвет за безопасност, въпрос към читателите (очевидци, опасен участък);
– без измислени лични преживявания (без „минавах“, „видях“, „познавам“) и без факти, които ги няма в новината;
– без изводи за вина, без обвинения към участници, без имена, без подигравки, без емоджи и хаштагове;
– при загинали – само кратко и уважително (напр. съболезнования, призив за внимание), без въпроси за подробности;
– при съдебни дела – без мнение за вината и присъдата;
– НИКОГА не повтаряй коментар: всяка чернова е с различно начало и различни думи от всички останали в отговора; не използвай шаблонни изрази („Добре че“, „Пазете се“, „Карайте внимателно“) – формулирай всяка според конкретната новина (място, вид произшествие, време);
– повторени или сходни чернови се отхвърлят автоматично.
Отговори САМО с JSON масив: [{"id":"<id на новината>","d":["<чернова 1>","<чернова 2>"]}]."""

EM_SYS = """Подбираш материали за рубриката „Експертите в медиите“ на сайта ПТП 24 (пътни произшествия и съдебна практика).
От дадените новини избери САМО тези, в които конкретен, назован по име автоексперт или вещо лице по автотехническа експертиза изказва собствена позиция, дава интервю, обяснение или коментар по технически въпрос (механизъм на ПТП, скорост, видимост, следи, техническо състояние, експертиза) или за работата и независимостта на вещите лица.
НЕ избирай адвокати, прокурори, съдии, полицаи, политици, страни по делото и други, които не са автоексперти или вещи лица по автотехническа експертиза.
НЕ избирай новини, в които експертът само е споменат (напр. назначено вещо лице, експертиза без изказване на автора ѝ), нито анонимни „експерти“.
За всяка избрана новина върни:
– "ime": име и научно звание/титла, както са в новината (напр. „проф. Иван Иванов“);
– "kach": качеството му с 2–10 думи – задължително съдържа „автоексперт“ или „вещо лице“, а ако е известно – и образованието и ценза (напр. „инж., автоексперт, вещо лице“, „проф. в ТУ – София, вещо лице по АТЕ“);
– "rez": 2–3 изречения на български, до 450 знака, с наши думи – САМО позицията и доводите на експерта по новината; неутрално, без оценка, без нови факти, без дословни цитати, без изводи за вина.
Отговори САМО с JSON масив: [{"id":"<id>","ime":"...","kach":"...","rez":"..."}] или [] ако няма подходящи."""
EM_RX = re.compile(r'вещо лице|вещото лице|вещи лица|вещите лица|автоексперт|автотехническ|пътен експерт|експерт|проф\.|доц\.|адвокат|юрист|интервю', re.I)

AVTO = re.compile(r'вещо лице|вещото лице|автоексперт|автотехническ|авто-експерт', re.I)
NE_AVTO = re.compile(r'адвокат|защитник|прокурор|съдия|полицай|политик|депутат', re.I)

def em_familia(ime):
    """Фамилията на експерта (последната дума от името, без титли) – за откриване на повторения."""
    w = re.findall(r'[А-Яа-яA-Za-z-]+', ime or '')
    return w[-1].lower() if w else ''

def em_zaeti():
    """(фамилия, дата) на картите, които вече са на сайта или чакат одобрение – за да не се предлага същият експерт отново."""
    out = []
    try:
        for x in json.loads(get('https://ptp24.eu/api/em')) or []:
            out.append((em_familia(x.get('ime')), str(x.get('dt') or '')[:10]))
    except Exception as e:
        log('експерти: /api/em', e)
    try:
        for x in (json.load(open('/tmp/ptp24_chernovi.json', encoding='utf-8')).get('em') or []):
            out.append((em_familia(x.get('ime')), str(x.get('dt') or '')[:10]))
    except Exception:
        pass
    return out

def em_povtorenie(ime, d, zaeti, dni=2):
    """True, ако за същия експерт вече има карта в рамките на ±dni дни."""
    f = em_familia(ime)
    if not f: return False
    try: d0 = dt.date.fromisoformat(d[:10])
    except Exception: return False
    for f2, d2 in zaeti:
        if f2 != f: continue
        try:
            if abs((dt.date.fromisoformat(d2) - d0).days) <= dni: return True
        except Exception:
            continue
    return False

def eksperti_media(items):
    """Предложения за „Експертите в медиите“ – отиват в админ панела за одобрение (заедно с черновите)."""
    cut = (NOW - dt.timedelta(days=7)).strftime('%Y-%m-%d')
    rec = [i for i in items if not i.get('em') and (i.get('date') or '') >= cut]
    cand = [i for i in rec if EM_RX.search(' '.join(str(i.get(k) or '') for k in ('title', 'summary', 'text')))][:10]
    for i in rec:
        if i not in cand: i['em'] = 1
    if not cand: return 0
    txt = ask_text(EM_SYS, '\n\n'.join(f'[{i["id"]}] {i["date"]} · {i["type"]}\n{i["title"]}\n{(i.get("text") or i.get("summary") or "")[:3000]}' for i in cand), 3000)
    m = re.search(r'\[.*\]', txt, re.S)
    out = json.loads(m.group(0)) if m else []
    by = {i['id']: i for i in cand}
    res = []
    zaeti = None
    for o in out:
        i = by.get(str(o.get('id', '')))
        ime, kach, rez = (str(o.get(k) or '').strip() for k in ('ime', 'kach', 'rez'))
        if i and ime and 40 <= len(rez) <= 700 and AVTO.search(kach) and not NE_AVTO.search(kach):
            if zaeti is None: zaeti = em_zaeti()
            if em_povtorenie(ime, i['date'], zaeti):
                log('експерти: пропуснат – вече има карта за', ime, i['date']); continue
            zaeti.append((em_familia(ime), i['date']))
            res.append({'id': i['id'], 'title': i['title'][:200], 'ime': ime[:120], 'kach': kach[:160], 'rez': rez,
                        'dt': i['date'], 'src': [s for s in (i.get('sources') or []) if isinstance(s, dict) and s.get('url')][:4]})
    for i in cand: i['em'] = 1
    if res:
        f = '/tmp/ptp24_chernovi.json'
        try: d = json.load(open(f, encoding='utf-8'))
        except Exception: d = {'items': []}
        d['em'] = (d.get('em') or []) + res
        json.dump(d, open(f, 'w', encoding='utf-8'), ensure_ascii=False)
    log('експертите в медиите', len(res))
    return len(res)

EM2_SYS = """Подбираш материали за рубриката „Експертите в медиите“ на сайта ПТП 24.
Получаваш заглавия от български медии от последните дни. Избери САМО статии или интервюта, в които конкретен, назован по име автоексперт или вещо лице по автотехническа експертиза изказва собствена позиция или дава техническо разяснение (механизъм на ПТП, скорост, видимост, следи, техническо състояние на ППС, експертизи, работата и независимостта на вещите лица) в България.
НЕ избирай адвокати, прокурори, съдии, полицаи, политици, страни по делата и други, които не са автоексперти или вещи лица по автотехническа експертиза.
Пропусни: реклами, продажби на автомобили, политика, чужбина, анонимни „експерти“, новини, в които експертът само е споменат.
За всеки избран материал отвори статията с web_search, провери кой е експертът и какво казва, и вземи точния адрес на статията и датата, на която медията я е публикувала. Ако не можеш да го потвърдиш, ако датата на публикуване не може да се установи или е по-стара от 3 дни преди днешната – пропусни го (Google Новини понякога подава стари статии като нови). Най-много 3 материала.
Върни за всеки:
– "ime": име и звание/титла (напр. „доц. Иван Иванов“);
– "kach": качеството му с 2–10 думи – задължително съдържа „автоексперт“ или „вещо лице“, а ако е известно – и образованието и ценза (напр. „инж., автоексперт, вещо лице“, „проф. в ТУ – София, вещо лице по АТЕ“);
– "zag": кратко заглавие с наши думи, до 90 знака;
– "rez": 2–3 изречения на български, до 450 знака, с наши думи – само позицията и доводите на експерта; неутрално, без оценка, без дословни цитати;
– "medija": името на медията; "url": точният адрес на статията; "date": датата на публикуване (YYYY-MM-DD).
Отговори САМО с JSON масив или [] ако няма подходящи."""
EM2_Q = ['(вещо лице OR автоексперт OR "пътна безопасност" OR катастрофа) site:bntnews.bg', 'автоексперт', '"вещо лице" интервю', '"автотехническа експертиза"', '"пътен експерт"', '"пътна безопасност" експерт', 'експерт катастрофи интервю']
EM2_STATE = os.path.join(ROOT, 'novini', 'em_state.json')

def eksperti_search():
    """Веднъж дневно: статии и интервюта на експерти в българските медии (Google Новини + проверка с web_search)."""
    refresh_token()
    try: st = json.load(open(EM2_STATE, encoding='utf-8'))
    except Exception: st = {}
    today = NOW.strftime('%Y-%m-%d')
    if st.get('last') == today or NOW.hour < 7: return 0
    seen = set(st.get('seen') or [])
    out, keys = [], set()
    for q in EM2_Q:
        url = 'https://news.google.com/rss/search?' + urllib.parse.urlencode({'q': q + ' when:3d', 'hl': 'bg', 'gl': 'BG', 'ceid': 'BG:bg'})
        try: root = ET.fromstring(get(url))
        except Exception as e:
            log('експерти RSS', q, e); continue
        for it in root.iter('item'):
            t = (it.findtext('title') or '').strip(); src = (it.findtext('source') or '').strip()
            if src and t.endswith(' - ' + src): t = t[: -len(src) - 3]
            k = norm(t)
            if not t or k in keys or k in seen: continue
            keys.add(k); out.append(f'- {t} ({src}, {it.findtext("pubDate") or ""})')
    st['last'] = today
    res = []
    zaeti = None
    if out:
        body = {'model': MODEL, 'max_tokens': 4000, 'system': EM2_SYS,
                'tools': [{'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 4}],
                'messages': [{'role': 'user', 'content': f'Днес е {today}.\n\nЗаглавия:\n' + '\n'.join(out[:40])}]}
        req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
            headers={'authorization': f'Bearer {TOKEN}', 'anthropic-version': os.environ.get('ANTHROPIC_VERSION', '2023-06-01'), 'content-type': 'application/json'})
        with urllib.request.urlopen(req, timeout=600) as r:
            rr = json.load(r)
        us = rr.get('usage') or {}
        SPENT[0] += cost(us)
        txt = ''.join(b.get('text', '') for b in rr.get('content', []) if b.get('type') == 'text')
        m = re.search(r'\[.*\]', txt, re.S)
        for o in (json.loads(m.group(0)) if m else [])[:3]:
            u = str(o.get('url') or '').strip(); ime = str(o.get('ime') or '').strip(); rez = str(o.get('rez') or '').strip()
            d = str(o.get('date') or today)[:10]
            if not re.match(r'^20\d\d-\d\d-\d\d$', d) or d > today or d < (NOW - dt.timedelta(days=3)).strftime('%Y-%m-%d'):
                log('експерти: пропуснат – дата в медията', d, u); continue
            if not (u.startswith('http') and ime and 40 <= len(rez) <= 700): continue
            if not AVTO.search(str(o.get('kach') or '')) or NE_AVTO.search(str(o.get('kach') or '')):
                log('експерти: пропуснат – не е автоексперт/вещо лице', ime, o.get('kach')); continue
            if zaeti is None: zaeti = em_zaeti()
            if em_povtorenie(ime, d, zaeti):
                log('експерти: пропуснат – вече има карта за', ime, d); continue
            zaeti.append((em_familia(ime), d))
            res.append({'id': f'{d}-em-{hashlib.sha1(u.encode()).hexdigest()[:8]}', 'title': str(o.get('zag') or '')[:200], 'ime': ime[:120],
                        'kach': str(o.get('kach') or '')[:160], 'rez': rez, 'dt': d, 'ext': 1,
                        'src': [{'name': str(o.get('medija') or '')[:60] or 'медия', 'url': u}]})
    st['seen'] = (list(keys) + [x for x in (st.get('seen') or []) if x not in keys])[:600]
    json.dump(st, open(EM2_STATE, 'w', encoding='utf-8'), ensure_ascii=False)
    if res:
        f = '/tmp/ptp24_chernovi.json'
        try: d = json.load(open(f, encoding='utf-8'))
        except Exception: d = {'items': []}
        d['em'] = (d.get('em') or []) + res
        json.dump(d, open(f, 'w', encoding='utf-8'), ensure_ascii=False)
    log('експертите в медиите – търсене', len(out), '→', len(res))
    return len(res)

def chernovi(items):
    try: ids = json.load(open('/tmp/ptp24_new.json', encoding='utf-8'))
    except Exception: return 0
    by = {i['id']: i for i in items}
    # по желание на редакцията – чернови само за половината новини (по id, за да е равномерно)
    new = [by[x] for x in ids if x in by and int(hashlib.md5(x.encode()).hexdigest(), 16) % 2 == 0][:6]
    if not new: return 0
    txt = ask_text(CH_SYS, '\n\n'.join(f'[{i["id"]}] {i["type"]} · {i["region"]} · загинали: {i.get("killed") or 0}, ранени: {i.get("injured") or 0}\n{i["title"]}\n{i["summary"]}' for i in new), 3000)
    m = re.search(r'\[.*\]', txt, re.S)
    out = json.loads(m.group(0)) if m else []
    res = []
    for o in out:
        iid = str(o.get('id', ''))
        d = [str(x).strip() for x in (o.get('d') or []) if 5 < len(str(x).strip()) <= 300][:2]
        if iid in by and d: res.append({'id': iid, 'title': by[iid]['title'][:160], 'd': d})
    if res:
        json.dump({'items': res}, open('/tmp/ptp24_chernovi.json', 'w', encoding='utf-8'), ensure_ascii=False)
    log('чернови', len(res))
    return len(res)

def main():
    # 00:00–06:59 българско време – без обхождане (решение 15.12.2026): почти нищо ново, а указанията се плащат наново. Ръчните пускания (full/od/пре-четене) работят.
    if not os.environ.get('ONLY_OD') and not RESCAN and not (os.environ.get('OD_UNITS') or '').strip() and dt.datetime.now(ZoneInfo('Europe/Sofia')).hour < 7:
        log('нощ – без обхождане до 7 ч.'); return
    data = json.load(open(NEWS, encoding='utf-8'))
    items = [i for i in data.get('items', []) if i['id'] not in DROP]
    log('режим', 'само ОДМВР (бърза проверка)' if ONLY_OD else 'пълно обхождане', '· ОДМВР в това пускане:', ', '.join(SEL) or 'няма (всички са проверени през последния час)')
    # без ОДМВР за проверка в това пускане – пак се гледа АПИ (резерва, ако веднагашното пускане не е тръгнало)
    api_only = ONLY_API or (ONLY_OD and not SEL)
    if ONLY_OD:
        for reg, slug in SLUGS.items():   # началните страници на областите – нужни за od_region
            if reg not in SEL: continue
            try: HOMES[reg] = get(f'https://www.mvr.bg/{slug}')
            except Exception as e: log('ОДМВР', reg, e)
    for reg, slug in ((k, v) for k, v in EXTRA.items() if k in SEL):       # пожарна и Национална полиция
        try: HOMES[reg] = get(f'https://www.mvr.bg/{slug}')
        except Exception as e: log('МВР', reg, e)
    spent = month_spent(); extra_ok = spent < LIMIT
    log('разход за месеца ≈$', round(spent, 2), 'допълнителни източници', 'да' if extra_ok else 'НЕ (таван ' + str(LIMIT) + ')')
    od = data.get('odmvr', {}) if ONLY_OD else odmvr()
    old = data.get('odmvr', {})
    for k, v in od.items():          # при грешка пазим старите данни
        if v.pop('_err', False) and k in old:
            od[k] = old[k]
    for k in old: od.setdefault(k, old[k])   # непроверените в това пускане ОДМВР – последните данни
    data['odmvr'] = od
    if not ONLY_OD and SEL: data['odmvr_checked'] = NOW.isoformat(timespec='seconds')

    if TOKEN and not ONLY_OD:
        prev = data.get('ytd')
        try:
            data['ytd'] = ytd(prev)
        except Exception as e:
            log('ytd', e)
            if prev: prev['checked'] = NOW.isoformat(timespec='seconds')

    known_urls = {s['url'] for i in items for s in i.get('sources', [])}
    known_titles = {norm(i['title']) for i in items}
    SEEN.update(data.get('seen', []))
    cands = [] if ONLY_OD else candidates(known_titles, known_urls)
    if extra_ok and not api_only:
        try:
            mc = media_candidates(known_titles, {norm(c['title']) for c in cands})
            if ONLY_OD: mc = [c for c in mc if BIG.search(c['title'])]   # бърза проверка – само тежките
            cands += mc
        except Exception as e:
            log('медии RSS', e)
    if cands:
        try: cands = prefilter(cands, recent_done(items))
        except Exception as e: log('предварителен филтър', e)
        if len(cands) > MAX_CANDS:   # най-много един пакет на пускане; тежките – първи, останалите остават за следващото пускане
            cands = sorted(cands, key=lambda c: not BIG.search(c['title'][:300]))[:MAX_CANDS]
    try:
        odc, od_done = od_candidates(SEEN | known_urls)
    except Exception as e:
        log('ОДМВР кандидати', e); odc, od_done = [], []
    if not ONLY_OD:
        try:
            pc, pd = prb_candidates(SEEN | known_urls)
            odc += pc; od_done += pd; log('прокуратура', len(pc))
        except Exception as e:
            log('прокуратура', e)
    try:
        ac, ad = api_candidates(SEEN | known_urls, items)
        for _ in range(4 if ONLY_API else 0):   # пуснато заради ново ПТП – ако данните още не са се опреснили, изчаква до 4 мин
            if ac or ad: break
            time.sleep(60); ac, ad = api_candidates(SEEN | known_urls, items)
        odc += ac; od_done += ad; log('АПИ ПТП', len(ac))
    except Exception as e:
        log('АПИ ПТП', e)
    if extra_ok and BTA_OK:
        bo, bd = bta_official(SEEN | known_urls)
        odc += bo; od_done += bd; log('БТА официални', len(bo))
    log('нови първи виждания', save_vreme())
    if ONLY_OD and not odc and not cands:
        old = {i['id']: (i.get('img'), i.get('expert')) for i in items}
        try: ilu.assign(items)            # сменени правила или библиотека със снимки – обновява и без нови новини
        except Exception as e: log('снимки', e)
        apply_ovr(items); prune_expert(items)
        if any(old.get(i['id']) != (i.get('img'), i.get('expert')) for i in items):
            data['items'] = items
            try: archive(items)
            except Exception as e: log('архив', e)
            json.dump(data, open(NEWS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            try: sys.dont_write_bytecode = True; import pages; log('снимки обновени, страници', len(pages.build()))
            except Exception as e: log('страници', e)
        log('бърза проверка на ОДМВР – няма нови съобщения'); return
    log('кандидати', len(cands), 'ОДМВР', len(odc), 'дни', OD_DAYS)
    cands += odc
    added = 0
    ok = not cands
    if cands and TOKEN:
        try:
            srt = sorted(items, key=lambda x: x['date'], reverse=True)
            pub = [f"[само АПИ id={i['id']}] {i['title']}" for i in srt if i.get('af')] + [i['title'] for i in srt if not i.get('af')]   # новините само по АПИ – първи, за да се допълнят
            keyset = {(i['date'], i['region'], norm(i.get('place', ''))[:14]) for i in items if i.get('place')}
            towns = {(i['date'], i['region'], town(i.get('place', ''))) for i in items if i.get('place')}
            d7 = (NOW - dt.timedelta(days=7)).strftime('%Y-%m-%d')
            for m in {d7[:7], NOW.strftime('%Y-%m')}:   # и новините от архива за последните 7 дни (вече паднали от началната страница)
                try: arch7 = [x for x in json.load(open(os.path.join(ARCH_DIR, m + '.json'), encoding='utf-8')) if x['date'] >= d7]
                except Exception: arch7 = []
                keyset |= {(x['date'], x['region'], norm(x.get('place', ''))[:14]) for x in arch7 if x.get('place')}
                towns |= {(x['date'], x['region'], town(x.get('place', ''))) for x in arch7 if x.get('place')}
                known_titles |= {norm(x['title']) for x in arch7}
            if RESCAN:   # при пре-четене – и новините от архива за периода, за да няма повторения
                d0 = (NOW - dt.timedelta(days=OD_DAYS + 1)).strftime('%Y-%m-%d')
                for m in {d0[:7], NOW.strftime('%Y-%m')}:
                    try: arch = [x for x in json.load(open(os.path.join(ARCH_DIR, m + '.json'), encoding='utf-8')) if x['date'] >= d0]
                    except Exception: arch = []
                    pub += [x['title'] + ' (' + x['region'] + ', ' + x['date'] + ')' for x in arch]
                    keyset |= {(x['date'], x['region'], norm(x.get('place', ''))[:14]) for x in arch if x.get('place')}
                pub = list(dict.fromkeys(pub))
            raws, okn = [], 0
            for k in range(0, len(cands), 20):
                if RESCAN and SPENT[0] >= OD_BUDGET:
                    log('таван на разхода', round(SPENT[0], 2)); break
                try:
                    raws += call_claude(cands[k:k + 20], pub[:300 if RESCAN else 40]); okn += 1
                except Exception as e:
                    log('Claude пакет', k, e)
            if not okn: raise RuntimeError('няма успешен отговор от Claude')
            AF = {i['id']: i for i in items if i.get('af')}
            GEO = {c['url']: c['geo'] for c in cands if c.get('geo')}   # участъкът по АПИ – мини карта в новината
            for raw in raws:
                o = clean(raw)
                up = AF.get(str((raw or {}).get('upd') or ''))
                if o and up and not o['sources'][0]['url'].startswith(API_URL) and o['id'] not in {i['id'] for i in items}:   # нова новина „Както ПТП 24 първи съобщи по данни на АПИ…“ + новите данни
                    o['sources'] = (o['sources'] + [s for s in up.get('sources', []) if s['url'].startswith(API_URL)])[:4]
                    o['added'] = NOW.isoformat(timespec='seconds'); o['po_api'] = up['id']
                    if up.get('geo'): o['geo'] = up['geo']
                    up.pop('af', None); AF.pop(up['id'], None)            # по-нататък – като обикновена публикувана новина
                    keyset.add((o['date'], o['region'], norm(o.get('place', ''))[:14])); towns.add((o['date'], o['region'], town(o.get('place', ''))))
                    items.append(o); added += 1; log('нова новина след АПИ', up['id'], o['title'][:60]); continue
                if not o or o['id'] in {i['id'] for i in items} or (o['sources'][0]['url'] in known_urls and 'mvr.bg' not in o['sources'][0]['url']) or norm(o['title']) in known_titles:
                    continue
                if not RESCAN and o['date'] < (NOW - dt.timedelta(days=2)).strftime('%Y-%m-%d'):
                    log('старо събитие – пропуснато', o['date'], o['title'][:60]); continue
                kk = (o['date'], o['region'], norm(o.get('place', ''))[:14])
                twin = o.get('place') and (o['date'], o['region'], town(o['place'])) in towns
                if o.get('place') and (kk in keyset or twin):   # същото място, област и ден – вероятно същото ПТП
                    log('повторение – пропуснато', o['title'][:60]); continue
                keyset.add(kk); towns.add((o['date'], o['region'], town(o.get('place', ''))))
                o['added'] = NOW.isoformat(timespec='seconds')   # кога е публикувано в сайта
                if o['sources'][0]['url'].startswith(API_URL):
                    o['af'] = 1
                    if GEO.get(o['sources'][0]['url']): o['geo'] = GEO[o['sources'][0]['url']]
                items.append(o); added += 1
            ensure_style(items[len(items) - added:])
            try:                          # новите id – за публикуването във Facebook (scripts/facebook.py)
                json.dump([i['id'] for i in items[len(items) - added:]], open('/tmp/ptp24_new.json', 'w', encoding='utf-8'))
            except Exception as e:
                log('facebook ids', e)
            ok = True
        except Exception as e:
            log('Claude', e)
    elif cands:
        log('няма ANTHROPIC_ACCESS_TOKEN – пропускам преразказа')
    if TOKEN and ok:   # запомняме обработеното, за да не се праща отново към Claude
        new = [c.get('key') or norm(c['title']) for c in cands if not c.get('od')] + od_done
        data['seen'] = (data.get('seen', []) + [x for x in new if x not in SEEN])[-2000:]

    if not ONLY_OD:                       # законопроекти в Народното събрание (scripts/zakonoproekti.py) – ново развитие → новина
        try:
            import zakonoproekti; nz = zakonoproekti.check(items, NOW); added += nz
            if nz:                        # новините за законопроекти – и във Facebook (scripts/facebook.py)
                try: fbids = json.load(open('/tmp/ptp24_new.json', encoding='utf-8'))
                except Exception: fbids = []
                fbids += [i['id'] for i in items[-nz:] if i.get('zak') and i['id'] not in fbids]
                json.dump(fbids, open('/tmp/ptp24_new.json', 'w', encoding='utf-8'))
        except Exception as e:
            log('законопроекти', e)
    if TOKEN and ENRICH_N and not api_only:
        try:
            enrich(items)
        except Exception as e:
            log('допълване', e)
    if TOKEN:
        try:
            restyle(items)
        except Exception as e:
            log('стил на текста', e)
    drop_expert(items)
    try:                                  # илюстративна снимка (scripts/ilu.py) – за сайта и Facebook
        ilu.assign(items)             # по признаците на новината (img/ilu/tags.json); съседните не повтарят снимка
    except Exception as e:
        log('снимки', e)
    apply_ovr(items)
    prune_expert(items)
    items.sort(key=lambda i: (i['date'], i.get('time', '')), reverse=True)
    try:                                  # в архива влизат всички новини, преди да се орежат за началната страница
        archive(items)
    except Exception as e:
        log('архив', e)
    items = items[:MAX_ITEMS]
    for i in items: i.pop('top', None)
    tk = lambda i: (i['date'], (i.get('added') or '')[:16])   # първо по дата на събитието
    lead = next((i for i in sorted(items, key=tk, reverse=True) if i['type'] == 'ПТП'), items[0] if items else None)
    if lead: lead['top'] = True
    data['items'] = items
    if TOKEN and not ONLY_OD:
        try:
            expert_replies(data, items)
        except Exception as e:
            log('експерт', e)
    if TOKEN and added:
        try:
            chernovi(items)
        except Exception as e:
            log('чернови', e)
    if TOKEN and not ONLY_OD:
        try:
            eksperti_media(items)
        except Exception as e:
            log('експертите в медиите', e)
        try:
            eksperti_search()
        except Exception as e:
            log('експертите в медиите – търсене', e)
    data['updated'] = NOW.isoformat(timespec='seconds')
    if DNEVNO:   # обобщения от бюлетините на ОДМВР по области и дни (без Claude API)
        dp = os.path.join(ROOT, 'novini', 'odmvr_dnevno.json')
        try: dn = json.load(open(dp, encoding='utf-8'))
        except Exception: dn = {}
        day = dn.setdefault(NOW.strftime('%Y-%m-%d'), {})
        for reg, lines in DNEVNO.items():
            day[reg] = list(dict.fromkeys(day.get(reg, []) + lines))[:12]
        keep = sorted(dn)[-60:]
        json.dump({k: dn[k] for k in keep}, open(dp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(data, open(NEWS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    try:
        statics(items)
    except Exception as e:
        log('statics', e)
    try:                                  # отворените данни на МВР за всички ПТП – за картата /karta
        if not ONLY_OD and KARTA_DUE: import mvr; KARTA_DONE[0] = True; mvr.update()   # картата – веднъж на час
    except Exception as e:
        log('МВР карта', e)
    try:                                  # ориентировъчно време към мястото и часа на ПТП (Open-Meteo) – постепенно, с таван на пускане
        if not ONLY_OD: import vreme; vreme.update()
    except Exception as e:
        log('време', e)
    try:                                  # отделни страници за новините, областите, месеците, картата и sitemap.xml
        sys.dont_write_bytecode = True; import pages; log('страници', len(pages.build()))
    except Exception as e:
        log('страници', e)
    save_spent()
    log('добавени', added, 'разход ≈$', round(SPENT[0], 3))

if __name__ == '__main__':
    main()
