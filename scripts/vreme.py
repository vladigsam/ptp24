#!/usr/bin/env python3
"""ПТП 24 – ориентировъчно време към мястото и часа на всяко ПТП от отворените данни на МВР (картата /karta).
Източник: Open-Meteo, Historical Forecast API (метеорологични модели с висока разделителна способност, архив от 2022 г.),
https://open-meteo.com – CC BY 4.0. Данните са по модел (клетка ~2–11 km), а не от станция на мястото – само ориентировъчно.

Записва novini/mvr/vreme-ГГГГ.json: {"d": {objectid: [t °C, валеж mm/ч, сняг cm/ч, код WMO, вятър km/h, пориви km/h, ден 1/0]}}.
Една заявка = едно място (клетка 0,1°) за 14 дни. Ред: най-новите първи, после назад. Таван: 2 500 на пускане, 10 000 на ден (лимитът на Open-Meteo).
  python scripts/vreme.py            – едно допълване (до 2 500 заявки)
  python scripts/vreme.py 2000       – по-голям таван (напр. еднократно)"""
import json, os, sys, time, urllib.request, urllib.parse, datetime as dt
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'novini', 'mvr')
TZ = ZoneInfo('Europe/Sofia')
EPOCH = dt.datetime(2024, 1, 1)
API = 'https://historical-forecast-api.open-meteo.com/v1/forecast'
VARS = 'temperature_2m,precipitation,snowfall,weather_code,wind_speed_10m,wind_gusts_10m,is_day'
GRID = 0.1            # клетка за обединяване на близките ПТП в един ден (≈ 10 km)
PER_REQ = 50          # места в една заявка
UA = {'User-Agent': 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)'}

def log(*a): print(*a, file=sys.stderr, flush=True)

MAX_SEC = int(os.environ.get('VREME_MAX_SEC') or 180)   # най-много толкова секунди на пускане – времето е второстепенно спрямо новините
END = [float('inf')]

def _get(params):
    url = API + '?' + urllib.parse.urlencode(params)
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', 'ignore')[:200]
            log('Open-Meteo', e.code, body)
            if e.code == 429: raise RuntimeError('лимит на Open-Meteo')     # дневен/часов лимит – спираме до следващото пускане
            time.sleep(5 * (k + 1))
        except Exception as e:
            log('Open-Meteo', k, e)
            if k or time.time() > END[0]: break               # втори неуспех – спираме; новините не бива да чакат времето
            time.sleep(3)
    raise RuntimeError('Open-Meteo не отговаря – продължава в следващото пускане')

def load(y):
    p = os.path.join(OUT, f'vreme-{y}.json')
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return {'src': 'Open-Meteo (модел, ориентировъчно)', 'd': {}}

def save(y, w):
    json.dump(w, open(os.path.join(OUT, f'vreme-{y}.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

DAY_CAP = int(os.environ.get('VREME_DAY_CAP') or 10000)    # безплатният лимит на Open-Meteo – 10 000 заявки на ден (5 000 на час, 600 в минута)
RESERVE = int(os.environ.get('VREME_RESERVE') or 1500)   # от дневния лимит – само за новите ПТП (напред)
RUN_CAP = int(os.environ.get('VREME_BUDGET') or 2500)       # на едно пускане (≈ 5 мин при 500 заявки в минута)
BLOCK = 14                                                    # дни в една заявка за място (до 2 седмици = 1 заявка по правилата на Open-Meteo)
LIM = os.path.join(OUT, 'vreme_limit.json')

def _used():
    today = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d')    # лимитът се нулира по UTC
    try:
        u = json.load(open(LIM, encoding='utf-8'))
        return today, (u['n'] if u.get('d') == today else 0)
    except Exception:
        return today, 0

def update(budget=None):
    today, used = _used()
    run = int(budget or RUN_CAP)
    budget = min(run, DAY_CAP - used)                       # новите ПТП (напред) – до целия дневен лимит
    back = max(0, min(run, DAY_CAP - RESERVE - used))       # попълването назад – без резерва за новите ПТП
    if budget <= 0:
        log('време: дневният лимит', DAY_CAP, 'е изчерпан – продължава след 02:00 ч.'); return 0
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    tasks = {}            # (блок от 14 дни, lat_cell, lon_cell) → [(година, objectid, 'ГГГГ-ММ-ДДTЧЧ:00')]
    W = {}
    for y in range(2024, now.year + 1):
        p = os.path.join(OUT, f'{y}.json')
        if not os.path.exists(p): continue
        d = json.load(open(p, encoding='utf-8')); W[y] = load(y)
        have = W[y]['d']
        for r in d['r']:
            if str(r[0]) in have or not (r[2] > 4_000_000 and r[3] > 2_100_000): continue
            t = EPOCH + dt.timedelta(minutes=r[1])
            if t > now - dt.timedelta(hours=1): continue            # времето за последния час още не е в архива
            key = (r[1] // 1440 // BLOCK, round(r[2] / 1e5 / GRID), round(r[3] / 1e5 / GRID))
            tasks.setdefault(key, []).append((y, str(r[0]), t.strftime('%Y-%m-%dT%H:00')))
    if not tasks:
        log('време: всички ПТП вече са с данни'); return 0
    nb = ((now - EPOCH).days - 3) // BLOCK                   # блоковете с ПТП от последните 3 дни – „напред“
    srt = sorted(tasks, key=lambda k: -k[0])                 # най-новите първи (последните дни – в първия блок)
    fwd = [k for k in srt if k[0] >= nb][:budget]
    keys = fwd + [k for k in srt if k[0] < nb][:max(0, min(back, budget - len(fwd)))]
    log('време: нови (напред)', len(fwd), '· назад', len(keys) - len(fwd), '· остатък за деня', DAY_CAP - used)
    if not keys:
        log('време: резервът за новите ПТП е запазен – попълването назад продължава след 02:00 ч.'); return 0
    END[0] = time.time() + MAX_SEC
    by_blk = {}
    for k in keys: by_blk.setdefault(k[0], []).append(k)
    done, sent = 0, 0
    try:
        for blk, ks in by_blk.items():
            s = EPOCH + dt.timedelta(days=blk * BLOCK)
            e = min(s + dt.timedelta(days=BLOCK - 1), now)
            for i in range(0, len(ks), PER_REQ):
                if time.time() > END[0]: raise RuntimeError(f'достигнати {MAX_SEC} сек. за това пускане – продължава в следващото')
                part = ks[i:i + PER_REQ]
                t0 = time.time()
                try:
                    res = _get({'latitude': ','.join(f'{k[1] * GRID:.2f}' for k in part), 'longitude': ','.join(f'{k[2] * GRID:.2f}' for k in part),
                                'start_date': s.strftime('%Y-%m-%d'), 'end_date': e.strftime('%Y-%m-%d'), 'hourly': VARS,
                                'timezone': 'Europe/Sofia', 'wind_speed_unit': 'kmh'})
                finally:
                    sent += len(part)
                res = res if isinstance(res, list) else [res]
                for k, loc in zip(part, res):
                    h = loc.get('hourly') or {}
                    ix = {tm: j for j, tm in enumerate(h.get('time') or [])}
                    for y, oid, tm in tasks[k]:
                        j = ix.get(tm)
                        if j is None: continue
                        try:
                            v = [h['temperature_2m'][j], h['precipitation'][j], h['snowfall'][j], h['weather_code'][j],
                                 h['wind_speed_10m'][j], h['wind_gusts_10m'][j], h['is_day'][j]]
                        except Exception:
                            continue
                        if v[0] is None: continue
                        W[y]['d'][oid] = [round(v[0], 1), round(v[1] or 0, 1), round(v[2] or 0, 1), int(v[3] or 0), round(v[4] or 0), round(v[5] or 0), int(v[6] or 0)]
                        done += 1
                time.sleep(max(0, 6 - (time.time() - t0)))   # ≤ 500 заявки (места) в минута
    except RuntimeError as ex:
        log('време:', ex)
        if 'лимит' in str(ex): sent = max(sent, DAY_CAP - used)   # Open-Meteo ни спря – чакаме новия ден
    finally:
        json.dump({'d': today, 'n': used + sent}, open(LIM, 'w', encoding='utf-8'))
        for y, w in W.items():
            w['src'] = 'Open-Meteo, Historical Forecast API (модел, ориентировъчно), CC BY 4.0'
            w['updated'] = dt.datetime.now(TZ).isoformat(timespec='minutes')
            save(y, w)
    left = sum(len(v) for v in tasks.values()) - done
    log('време: попълнени', done, 'ПТП (', sent, 'заявки; днес общо', used + sent, '), остават', left)
    return done

if __name__ == '__main__':
    update(sys.argv[1] if len(sys.argv) > 1 else None)
