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

# ---------- източник: Портал за отворени данни (data.egov.bg) – набор на МВР „Актуални данни за ПТП в периода от 01.01.2024 до момента“ (CC0, обновява се през 1 час) ----------
EGOV_API = 'https://data.egov.bg/api/getResourceData'
EGOV_RES = '77ca1316-fbf8-4312-9fc6-e8b0d1a240ee'
EGOV_PAGE = 'https://data.egov.bg/data/view/4b948dd7-c9ef-4239-b2de-9b8e1c312467'
_ALIAS_T = {'преобръщане на мпс извън пътното платно': 1364, 'преобръщане на мпс на пътното платно': 1363,
            'блъскане на лице работещо на пътя': 1361, 'блъскане на дете с летни кънки, ролер, шейна': 1362}
_ROAD_T = {'автомагистрала': 1121, 'скоростен': 5907, 'първи клас': 1122, 'втори клас': 1123, 'трети клас': 1124, 'общински': 1125,
           'частен': 1126, 'горски': 1127, 'селскостопански': 1128, 'извън пътната мрежа': 1129, 'етапна връзка': 1130}
_SPOT_T = {'пешеходна пътека очертана': 5300, 'пешеходна пътека неочертана': 5299, 'стеснен участък': 5298, 'спирка': 5294,
           'автобусна лента': 5303, 'в ремонт': 5297, 'велосипедна алея': 5301, 'училище': 5296, 'принудително спиране': 5302, 'прелез': 5295}
_UNK = set()

def _code(txt, exact, part, default):
    t = ' '.join((txt or '').replace('null', '').lower().split())
    if not t: return default
    if t in exact: return exact[t]
    for k, v in part.items():
        if k in t: return v
    if t not in _UNK: _UNK.add(t); log('data.egov.bg: непозната стойност', repr(t))
    return default

def _egov_res():
    """Ресурсът в набора получава нов идентификатор при всяко обновяване – взема се текущият от страницата на набора."""
    import re
    try:
        with urllib.request.urlopen(urllib.request.Request(EGOV_PAGE, headers={'User-Agent': 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)'}), timeout=60) as r:
            m = re.search(r'resourceView/([0-9a-f-]{36})', r.read().decode('utf-8', 'replace'))
        if m: return m.group(1)
    except Exception as e:
        log('data.egov.bg: страницата на набора', e)
    return EGOV_RES

def fetch_egov():
    import gzip
    body = json.dumps({'resource_uri': _egov_res()}).encode()
    hd = {'Content-Type': 'application/json', 'Accept': 'application/json', 'Accept-Encoding': 'gzip',
          'User-Agent': 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)'}
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(EGOV_API, data=body, headers=hd), timeout=180) as r:
                raw = r.read()
                if r.headers.get('Content-Encoding') == 'gzip' or raw[:2] == b'\x1f\x8b': raw = gzip.decompress(raw)
            d = json.loads(raw)
            if not d.get('success'): raise RuntimeError(str(d)[:200])
            log('data.egov.bg: изтеглени', round(len(raw) / 1e6, 1), 'MB')
            return d['data']
        except Exception as e:
            log('data.egov.bg', k, e); time.sleep(20 * (k + 1))
    raise RuntimeError('data.egov.bg не отговаря')

def egov_records(old):
    """Записите от data.egov.bg във формата на compact(). Наборът няма objectid – номерът се взема от вече записаните точки
    (същата минута и координати, а при преместена точка – минута, загинали, ранени, област, община); новите точки получават нов номер."""
    data = fetch_egov()
    h = {k: i for i, k in enumerate(data[0])}
    TT = {v.lower(): k for k, v in TYPE.items()}; TT.update(_ALIAS_T)
    k1, k2, used = {}, {}, set()
    for r in old:
        k1.setdefault((r[1], r[2], r[3]), []).append(r[0])
        k2.setdefault((r[1], r[5], r[6], r[11], r[12]), []).append(r[0])
    nxt = max([10_000_000] + [r[0] for r in old]) + 1
    out, new = [], 0
    def take(lst):
        for x in lst or ():
            if x not in used: used.add(x); return x
    for row in data[1:]:
        g = lambda k: row[h[k]] if row[h[k]] not in (None, 'null') else ''
        t = dt.datetime.strptime(g('crashdatetime')[:16], '%Y-%m-%d %H:%M')
        m = int((t - EPOCH).total_seconds() // 60)
        la, lo = float(g('latitude') or 0), float(g('longitude') or 0)
        i = lambda k: int(float(g(k) or 0))
        reg, mun, loc = g('region').strip(), g('municipality').strip(), g('location').strip()
        oid = take(k1.get((m, round(la * 1e5), round(lo * 1e5)))) or take(k2.get((m, i('diedcount'), i('injuredcount'), reg, mun)))
        if not oid: oid, nxt, new = nxt, nxt + 1, new + 1
        out.append((t.year, [oid, m, round(la * 1e5), round(lo * 1e5), _code(g('crashtype'), TT, {}, 1374),
                             i('diedcount'), i('injuredcount'), i('participantcount'), 1 if 'извън' in g('ptp_place') else 0,
                             _code(g('ptp_roadclass'), {}, _ROAD_T, 0), _code(g('ptp_placecharacteristics'), {}, _SPOT_T, 0), reg, mun, loc]))
    log('data.egov.bg: записи', len(out), '· нови точки', new, '· отпаднали при източника', len(old) - len(used))
    return out

def compact(a, strs):
    """[id, минути от 01.01.2024 (местно време), lat·1e5, lon·1e5, код вид, загинали, ранени, участници, извън н.м. 0/1, път, място, област, община, нас. място(, 1 – приблизително място)]"""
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
    return {r[0]: [*r[:11], S[r[11]], S[r[12]], S[r[13]], *r[14:15]] for r in d['r']}

def save(y, recs):
    strs, rows = {}, []
    for r in sorted(recs.values(), key=lambda r: r[1]):
        def s(x):
            if x not in strs: strs[x] = len(strs)
            return strs[x]
        rows.append([*r[:11], s(r[11]), s(r[12]), s(r[13]), *r[14:15]])
    os.makedirs(OUT, exist_ok=True)
    json.dump({'y': y, 's': list(strs), 'r': rows}, open(os.path.join(OUT, f'{y}.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

# ---------- проверка на координатите: точка извън посочената от МВР област (в морето, в Турция, в друга област) ----------
GEO = None
def _geo():
    global GEO
    if GEO is None:
        o = json.load(open(os.path.join(ROOT, 'scripts', 'oblasti.json'), encoding='utf-8'))['o']
        GEO = {k: [(p, min(x for x, y in p[0]), max(x for x, y in p[0]), min(y for x, y in p[0]), max(y for x, y in p[0])) for p in v] for k, v in o.items()}
    return GEO

def _inside(x, y, polys):
    for p, x0, x1, y0, y1 in polys:
        if not (x0 <= x <= x1 and y0 <= y <= y1): continue
        ins = False
        for ring in p:
            j = len(ring) - 1
            for i in range(len(ring)):
                xi, yi = ring[i]; xj, yj = ring[j]
                if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi: ins = not ins
                j = i
        if ins: return True
    return False

def _km(x, y, polys):
    """разстояние (km) от точката до границата на областта"""
    best = 1e9
    for p, *_ in polys:
        for ring in p:
            for (ax, ay), (bx, by) in zip(ring, ring[1:]):
                ax, bx, px = ax * 81, bx * 81, x * 81; ay, by, py = ay * 111, by * 111, y * 111
                dx, dy = bx - ax, by - ay; L = dx * dx + dy * dy
                u = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
                best = min(best, ((ax + u * dx - px) ** 2 + (ay + u * dy - py) ** 2) ** .5)
    return best

TOL_KM = 3   # граничните участъци – допуск за опростените граници

def fix_coords(recs):
    """Точка с координати на повече от TOL_KM km извън посочената от МВР област се премества в центъра на общината
    (медианата на останалите ПТП в нея; ако няма – на областта) и се отбелязва с 1 (приблизително място)."""
    import statistics as st
    G = _geo(); bad, M, R = [], {}, {}
    for r in recs.values():
        if not (r[2] > 4_000_000 and r[3] > 2_100_000) or (len(r) > 14 and r[14]): continue
        polys = G.get(r[11])
        if not polys: continue
        x, y = r[3] / 1e5, r[2] / 1e5
        if _inside(x, y, polys) or _km(x, y, polys) <= TOL_KM:
            M.setdefault((r[11], r[12]), []).append((r[2], r[3])); R.setdefault(r[11], []).append((r[2], r[3]))
        else: bad.append(r)
    for r in bad:
        pts = M.get((r[11], r[12])) or R.get(r[11])
        if not pts: continue
        r[2], r[3] = round(st.median(a for a, b in pts)), round(st.median(b for a, b in pts))
        r[14:] = [1]
    return len(bad)

def update(full=False, days=None):
    """Основен източник – картата на mvr.bg (последните дни се заменят изцяло); резервен – наборът на МВР в data.egov.bg (целият период)."""
    now = dt.datetime.now(TZ)
    years = list(range(2024, now.year + 1))
    try:
        return _update_mvr(now, years, full, days)
    except Exception as e:
        log('МВР карта: mvr.bg не отговаря – резервен източник data.egov.bg:', e)
    return _update_egov(now, years)

def _save_all(now, years, by, source, url):
    for y in years: log('МВР', y, 'точки извън областта – преместени в центъра на общината:', fix_coords(by[y])); save(y, by[y])
    meta = {'updated': now.isoformat(timespec='minutes'), 'years': years, 'n': {y: len(by[y]) for y in years},
            'type': TYPE, 'cat': CAT, 'road': ROAD, 'spot': SPOT, 'source': source, 'url': url}
    json.dump(meta, open(os.path.join(OUT, 'meta.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    log('МВР по години', meta['n'], '·', source)
    return meta['n']

def _update_mvr(now, years, full, days):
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
    return _save_all(now, years, by, 'МВР – Интерактивна карта на ПТП (отворени данни)',
                     'https://www.mvr.bg/map/apps/dashboards/0b7065b1f1d34d7d8ad530c51434a9f0')

def _update_egov(now, years):
    old = [r for y in years for r in load(y).values()]
    recs = egov_records(old)             # целият набор от 01.01.2024 – записите се заменят изцяло (поправени или изтрити в МВР)
    by = {y: {} for y in years}
    for y, r in recs:
        if y in by: by[y][r[0]] = r
    if sum(len(v) for v in by.values()) < 0.9 * max(1, len(old)):
        raise RuntimeError(f'data.egov.bg върна твърде малко записи ({len(recs)} при {len(old)} досега) – данните не се презаписват')
    return _save_all(now, years, by, 'МВР – „Актуални данни за ПТП“, Портал за отворени данни (data.egov.bg), CC0', EGOV_PAGE)

if __name__ == '__main__':
    update(full='--full' in sys.argv)
