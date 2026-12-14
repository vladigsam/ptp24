#!/usr/bin/env python3
"""ПТП 24 – ориентировъчно време към мястото и часа на всяко ПТП от отворените данни на МВР (картата /karta).
Източник: Open-Meteo, Historical Forecast API (метеорологични модели с висока разделителна способност, архив от 2022 г.),
https://open-meteo.com – CC BY 4.0. Данните са по модел (клетка ~2–11 km), а не от станция на мястото – само ориентировъчно.

Записва novini/mvr/vreme-ГГГГ.json: {"d": {objectid: [t °C, валеж mm/ч, сняг cm/ч, код WMO, вятър km/h, пориви km/h, ден 1/0]}}.
Ред: първо последните 7 дни (най-новите първи), после постепенно назад. Таван: 416 места на пускане (VREME_BUDGET) и 9 999 на ден (VREME_DAY_CAP).
  python scripts/vreme.py            – едно допълване (по подразбиране до 416 места-дни)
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

def _get(params):
    url = API + '?' + urllib.parse.urlencode(params)
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', 'ignore')[:200]
            log('Open-Meteo', e.code, body)
            if e.code == 429: raise RuntimeError('лимит на Open-Meteo')     # дневен/часов лимит – спираме до следващото пускане
            time.sleep(5 * (k + 1))
        except Exception as e:
            log('Open-Meteo', k, e); time.sleep(5 * (k + 1))
    raise RuntimeError('Open-Meteo не отговаря')

def load(y):
    p = os.path.join(OUT, f'vreme-{y}.json')
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return {'src': 'Open-Meteo (модел, ориентировъчно)', 'd': {}}

def save(y, w):
    json.dump(w, open(os.path.join(OUT, f'vreme-{y}.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

DAY_CAP = int(os.environ.get('VREME_DAY_CAP') or 9999)     # безплатният лимит на Open-Meteo е 10 000 заявки (места) на ден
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
    budget = min(int(budget or os.environ.get('VREME_BUDGET') or 416), DAY_CAP - used)   # 24 пускания × 416 ≈ 9 999 на ден
    if budget <= 0:
        log('време: дневният лимит', DAY_CAP, 'е изчерпан – продължава утре'); return 0
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    wk = int((now - dt.timedelta(days=7) - EPOCH).total_seconds() // 60)
    tasks = {}            # (дата, lat_cell, lon_cell) → [(година, objectid, час)]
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
            key = (t.strftime('%Y-%m-%d'), round(r[2] / 1e5 / GRID), round(r[3] / 1e5 / GRID))
            tasks.setdefault(key, []).append((y, str(r[0]), t.hour, r[1]))
    if not tasks:
        log('време: всички ПТП вече са с данни'); return 0
    # приоритет: последните 7 дни (най-новите първи), после останалите – от най-новите към най-старите
    keys = sorted(tasks, key=lambda k: (max(x[3] for x in tasks[k]) < wk, k[0]), reverse=False)
    keys = sorted(keys, key=lambda k: k[0], reverse=True)
    keys = sorted(keys, key=lambda k: max(x[3] for x in tasks[k]) < wk)
    keys = keys[:budget]
    by_date = {}
    for k in keys: by_date.setdefault(k[0], []).append(k)
    done, sent = 0, 0
    try:
        for day, ks in by_date.items():
            for i in range(0, len(ks), PER_REQ):
                part = ks[i:i + PER_REQ]
                res = _get({'latitude': ','.join(f'{k[1] * GRID:.2f}' for k in part), 'longitude': ','.join(f'{k[2] * GRID:.2f}' for k in part),
                            'start_date': day, 'end_date': day, 'hourly': VARS, 'timezone': 'Europe/Sofia', 'wind_speed_unit': 'kmh'})
                sent += len(part)
                res = res if isinstance(res, list) else [res]
                for k, loc in zip(part, res):
                    h = loc.get('hourly') or {}
                    for y, oid, hr, _ in tasks[k]:
                        try:
                            v = [h['temperature_2m'][hr], h['precipitation'][hr], h['snowfall'][hr], h['weather_code'][hr],
                                 h['wind_speed_10m'][hr], h['wind_gusts_10m'][hr], h['is_day'][hr]]
                        except Exception:
                            continue
                        if v[0] is None: continue
                        W[y]['d'][oid] = [round(v[0], 1), round(v[1] or 0, 1), round(v[2] or 0, 1), int(v[3] or 0), round(v[4] or 0), round(v[5] or 0), int(v[6] or 0)]
                        done += 1
                time.sleep(1)
    finally:
        json.dump({'d': today, 'n': used + sent}, open(LIM, 'w', encoding='utf-8'))
        for y, w in W.items():
            w['src'] = 'Open-Meteo, Historical Forecast API (модел, ориентировъчно), CC BY 4.0'
            w['updated'] = dt.datetime.now(TZ).isoformat(timespec='minutes')
            save(y, w)
    left = sum(len(v) for k, v in tasks.items()) - done
    log('време: попълнени', done, 'ПТП (', len(keys), 'места-дни ), остават', left)
    return done

if __name__ == '__main__':
    update(sys.argv[1] if len(sys.argv) > 1 else None)
