"""ПТП 24 – наблюдение на промени, засягащи вещите лица (без Claude, без разход).
Работни дни вечер (GitHub Actions, .github/workflows/zakoni.yml):
  • strategy.bg – проекти за обществено обсъждане (Наредба № Н-1 за вещите лица, ЗСВ, НПК, ГПК);
  • parliament.bg – законопроекти в Комисията по правни въпроси с думи за вещи лица / експертизи (ако сайтът отговаря).
Намереното се праща в ptp24.eu/api/zakoni-in (токен на GitHub, OIDC). Там се помни какво вече е видяно
и само при ново идва писмо до redakcia@ptp24.eu – заглавие и линк. При първото пускане се запомня всичко без писмо."""
import html, json, os, re, sys, urllib.parse, urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (compatible; ptp24.eu legal watch; redakcia@ptp24.eu)'}   # само латиница в заглавките
SB = 'https://www.strategy.bg/bg/public-consultations'
Q_STRATEGY = ['вещите лица', 'вещи лица', 'Закона за съдебната власт', 'Наказателно-процесуалния кодекс',
              'Гражданския процесуален кодекс']
RX_TITLE = re.compile(r'вещ\w* лиц|експерт|Наредба № ?Н ?-? ?1 от 2023|съдебната власт|Наказателно-процесуалния|Гражданския процесуален', re.I)
PB = 'https://www.parliament.bg/api/v1'
RX_BILL = re.compile(r'вещ\w* лиц|експерти|експертиз|съдебната власт|Наказателно-процесуалния|Гражданския процесуален', re.I)

def get(url, timeout=40):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read().decode('utf-8', 'replace')

def strategy():
    out = {}
    for q in Q_STRATEGY:
        try:
            t = get(SB + '?name=' + urllib.parse.quote(q))
        except Exception as e:
            print('strategy.bg', q, e); continue
        for m in re.finditer(r'href="(?:https://www\.strategy\.bg)?/bg/public-consultations/(\d+)"[^>]*?title="([^"]+)"', t):
            cid, title = m.group(1), html.unescape(m.group(2)).strip()
            if RX_TITLE.search(title):
                out[cid] = {'k': 'strategy:' + cid, 's': 'strategy.bg – обществено обсъждане', 't': title, 'u': f'{SB}/{cid}'}
    print('strategy.bg:', len(out))
    return list(out.values())

def parliament():
    """Законопроекти, разпределени на Комисията по правни въпроси (най-сигурното място за ЗСВ, НПК, ГПК и вещите лица)."""
    out = []
    try:
        cl = json.loads(get(f'{PB}/coll-list/bg/2', 30))
        rows = cl if isinstance(cl, list) else next((v for v in cl.values() if isinstance(v, list)), [])
        com = next((r for r in rows if 'правни въпроси' in json.dumps(r, ensure_ascii=False)), None)
        cid = com and next((v for k, v in com.items() if k.lower().endswith('_id') and isinstance(v, int)), None)
        if not cid:
            print('parliament.bg: няма Комисия по правни въпроси'); return out
        bills = json.loads(get(f'{PB}/com-acts/bg/{cid}/1', 30))
        for b in (bills if isinstance(bills, list) else []):
            t = str(b.get('L_ActL_title') or '')
            if RX_BILL.search(t):
                out.append({'k': 'parliament:' + str(b.get('L_Act_id')), 's': 'Народно събрание – законопроект ' + str(b.get('L_Act_sign') or ''),
                            't': t + (f' (внесен {b.get("L_Act_date")})' if b.get('L_Act_date') else ''),
                            'u': f'https://www.parliament.bg/bg/bills/ID/{b.get("L_Act_id")}'})
    except Exception as e:
        print('parliament.bg', e)
    print('parliament.bg:', len(out))
    return out

def token():
    u, t = os.environ.get('ACTIONS_ID_TOKEN_REQUEST_URL'), os.environ.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN')
    r = urllib.request.urlopen(urllib.request.Request(u + '&audience=' + urllib.parse.quote('https://ptp24.eu/api/pat-in'),
                                                      headers={'authorization': 'Bearer ' + t}), timeout=20)
    return json.loads(r.read())['value']

def main():
    items = strategy() + parliament()
    if '--dry' in sys.argv:
        print(json.dumps(items, ensure_ascii=False, indent=1)); return
    if not items:
        print('нищо за изпращане'); return
    req = urllib.request.Request('https://ptp24.eu/api/zakoni-in', data=json.dumps({'items': items}).encode(),
                                 headers={'content-type': 'application/json', 'authorization': 'Bearer ' + token(), **UA})
    print(urllib.request.urlopen(req, timeout=30).read().decode())

if __name__ == '__main__':
    main()
