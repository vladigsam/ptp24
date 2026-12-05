#!/usr/bin/env python3
"""ПТП 24 – данни за ПТП от отворените данни на МВР („Интерактивна карта на ПТП“, www.mvr.bg/map).
Слой GISMVR_RSP_RoadAccident/MapServer/0 – всяко регистрирано ПТП с координати, вид, загинали и ранени.
Записва компактни файлове novini/mvr/ГГГГ.json за картата /karta. Без външни библиотеки.
  python scripts/mvr.py          – допълване (последните MVR_DAYS дни, по подразбиране 14); при липсващи файлове – пълно сваляне
  python scripts/mvr.py --full   – пълно сваляне от 01.01.2024"""
import json, os, sys, time, urllib.request, urllib.parse, datetime as dt
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'novini', 'mvr')
URL = 'https://www.mvr.bg/map/rest/services/GISMVR_M_PUBLIC/GISMVR_RSP_RoadAccident/MapServer/0/query'
TZ = ZoneInfo('Europe/Sofia')
EPOCH = dt.datetime(2024, 1, 1)   # минутите се броят по местното (стенно) време
FIELDS = 'objectid,crashdate,latitude,longitude,crashtype,diedcount,injuredcount,participantcount,ptp_place,ptp_roadclass,ptp_placecharacteristics,region,municipality,location'
UA = {'User-Agent': 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)', 'Referer': 'https://www.mvr.bg/map/apps/dashboards/0b7065b1f1d34d7d8ad530c51434a9f0'}

# вид ПТП (кодовете на МВР) → категория на картата
CAT = {1357: 'p', 1362: 'p',                       # пешеходец; дете с кънки, ролер, шейна
       1358: 'v',                                  # велосипедист
       1367: 'c', 1368: 'c', 1369: 'c', 1379: 'c',  # сблъскване между МПС
       1370: 's', 1371: 's',                       # паркирано / спряно ППС
       1365: 'o', 1366: 'o', 1375: 'o', 1376: 'o', 1377: 'o', 1378: 'o', 5892: 'o', 5893: 'o',  # неподвижно препятствие
       1363: 'r', 1364: 'r',                       # преобръщане
       1373: 't',                                  # влак
       1359: 'a', 1360: 'a',                       # каруца, животно
       1361: 'x', 1372: 'x', 1374: 'x'}            # лице на пътя, падане на пътник, друг вид
TYPE = {1377: 'блъскане в билборд', 1365: 'блъскане в дърво', 1375: 'блъскане в крайпътно съоръжение', 1378: 'блъскане в подпорна колона',
        1376: 'блъскане в предпазна ограда', 5892: 'блъскане в препятствие на пътя', 5893: 'блъскане в скат', 1366: 'блъскане в стълб',
        1358: 'блъскане на велосипедист', 1362: 'блъскане на дете с кънки, ролер, шейна', 1360: 'блъскане на животно', 1359: 'блъскане на каруца',
        1361: 'блъскане на лице, работещо на пътя', 1370: 'блъскане на паркирано ППС', 1357: 'блъскане на пешеходец', 1373: 'блъскане на ППС и влак',
        1371: 'блъскане на спряно ППС', 1374: 'друг вид ПТП', 1372: 'падане на пътник', 1364: 'преобръщане извън платното',
        1363: 'преобръщане на платното', 1368: 'сблъскване между МПС отзад', 1379: 'сблъскване между МПС под ъгъл',
        1369: 'сблъскване между МПС странично', 1367: 'сблъскване между МПС челно'}
ROAD = {1121: 'автомагистрала', 5907: 'скоростен път', 1122: 'път I клас', 1123: 'път II клас', 1124: 'път III клас', 1125: 'общински път',
        1126: 'частен път', 1127: 'горски път', 1128: 'селскостопански път', 1129: 'извън пътната мрежа', 1130: 'етапна връзка'}
SPOT = {5303: 'автобусна лента', 5301: 'велосипедна алея', 5302: 'лента за принудително спиране', 5295: 'пешеходен прелез/надлез',
        5299: 'неочертана пешеходна пътека', 5300: 'очертана пешеходна пътека', 5294: 'спирка', 5298: 'стеснен участък',
        5297: 'участък в ремонт', 5296: 'училище/детско заведение'}

def log(*a): print(*a, file=sys.stderr, flush=True)

def get(params):
    q = urllib.parse.urlencode(dict(params, f='json'))
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL + '?' + q, headers=UA), timeout=90) as r:
                d = json.load(r)
            if 'error' in d: raise RuntimeError(d['error'])
            return d
        except Exception as e:
            log('МВР', k, e); time.sleep(5 * (k + 1))
    raise RuntimeError('МВР не отговаря')

def fetch(where):
    rows, last = [], 0
    while True:
        d = get({'where': f'({where}) AND objectid>{last}', 'outFields': FIELDS, 'returnGeometry': 'false',
                 'orderByFields': 'objectid', 'resultRecordCount': 2000})
        fs = [f['attributes'] for f in d.get('features', [])]
        rows += fs
        if len(fs) < 2000: break
        last = fs[-1]['objectid']
    return rows

def compact(a, strs):
    """[id, минути от 01.01.2024 (местно време), lat·1e5, lon·1e5, код вид, загинали, ранени, участници, извън н.м. 0/1, път, място, област, община, нас. място]"""
    t = dt.datetime.fromtimestamp((a.get('crashdate') or 0) / 1000, TZ)
    def s(x):
        x = (x or '').strip()
        if x not in strs: strs[x] = len(strs)
        return strs[x]
    la, lo = a.get('latitude') or 0, a.get('longitude') or 0
    return t.year, [a['objectid'], int((t.replace(tzinfo=None) - EPOCH).total_seconds() // 60), round(la * 1e5), round(lo * 1e5), a.get('crashtype') or 1374,
                    a.get('diedcount') or 0, a.get('injuredcount') or 0, a.get('participantcount') or 0, 1 if a.get('ptp_place') == 2 else 0,
                    a.get('ptp_roadclass') or 0, a.get('ptp_placecharacteristics') or 0, s(a.get('region')), s(a.get('municipality')), s(a.get('location'))]

def load(y):
    p = os.path.join(OUT, f'{y}.json')
    if not os.path.exists(p): return {}
    d = json.load(open(p, encoding='utf-8'))
    S = d['s']
    return {r[0]: [*r[:11], S[r[11]], S[r[12]], S[r[13]]] for r in d['r']}

def save(y, recs):
    strs, rows = {}, []
    for r in sorted(recs.values(), key=lambda r: r[1]):
        def s(x):
            if x not in strs: strs[x] = len(strs)
            return strs[x]
        rows.append([*r[:11], s(r[11]), s(r[12]), s(r[13])])
    os.makedirs(OUT, exist_ok=True)
    json.dump({'y': y, 's': list(strs), 'r': rows}, open(os.path.join(OUT, f'{y}.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

def update(full=False, days=None):
    now = dt.datetime.now(TZ)
    years = list(range(2024, now.year + 1))
    full = full or any(not os.path.exists(os.path.join(OUT, f'{y}.json')) for y in years)
    days = days or int(os.environ.get('MVR_DAYS') or 14)
    since = '2024-01-01' if full else (now - dt.timedelta(days=days)).strftime('%Y-%m-%d')
    raw = fetch(f"crashdate >= timestamp '{since} 00:00:00'")
    log('МВР записи', len(raw), 'от', since)
    by = {y: ({} if full else load(y)) for y in years}
    if not full:   # записите от периода се заменят изцяло (поправени или изтрити в МВР)
        cut = int((dt.datetime.strptime(since, '%Y-%m-%d') - EPOCH).total_seconds() // 60) + 1440   # цял ден запас (заявката е по UTC)
        for y in years: by[y] = {k: v for k, v in by[y].items() if v[1] < cut}
    for a in raw:
        y, r = compact(a, {})
        if y in by:
            r[11:14] = [(a.get('region') or '').strip(), (a.get('municipality') or '').strip(), (a.get('location') or '').strip()]
            by[y][r[0]] = r
    for y in years: save(y, by[y])
    meta = {'updated': now.isoformat(timespec='minutes'), 'years': years, 'n': {y: len(by[y]) for y in years},
            'type': TYPE, 'cat': CAT, 'road': ROAD, 'spot': SPOT,
            'source': 'МВР – Интерактивна карта на ПТП (отворени данни)', 'url': 'https://www.mvr.bg/map/apps/dashboards/0b7065b1f1d34d7d8ad530c51434a9f0'}
    json.dump(meta, open(os.path.join(OUT, 'meta.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    log('МВР по години', meta['n'])
    return meta['n']

if __name__ == '__main__':
    update(full='--full' in sys.argv)
