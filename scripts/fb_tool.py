#!/usr/bin/env python3
"""ПТП 24 – ръчни действия във Facebook страницата (пуска се от fb-tool.yml):
  about  – публикува поста „За нас“ (scripts/fb_about.txt) със заглавната картинка og.png;
  videos – планира трите видеа от /video/ – по едно на 3 дни в 19:00 (Europe/Sofia);
  plan   – само показва кои публикации на новини ще се пуснат отново (без промени);
  fix    – изтрива публикациите на новини и ги пуска отново с текущата (прегледана) снимка."""
import glob, json, os, re, sys, time, urllib.request, urllib.parse, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import facebook as fb

ROOT = fb.ROOT
VIDEOS = [  # дата (UTC 17:00 = 19:00 в София), файл, заглавие, текст
    ('2026-12-09T17:00:00Z', 'ogled-na-ptp', 'Оглед на пътнотранспортно местопроизшествие',
     'Как се прави оглед на ПТП – основни понятия, следи, ориентир и мерна линия, измерване и описване в протокола за оглед. Видеото е част от поредицата „Експертите разясняват“ на ПТП 24.\n\n👉 https://ptp24.eu/#eksperti\n\n#ПТП24 #ОгледНаПТП #Катастрофи'),
    ('2026-12-12T17:00:00Z', 'opasna-zona', 'Опасна зона за спиране',
     'Какво е опасна зона за спиране и кога водачът е имал техническа възможност да предотврати ПТП – пълен спирачен път и варианти по предварителното движение.\n\n👉 https://ptp24.eu/#eksperti\n\n#ПТП24 #ОпаснаЗона #Катастрофи'),
    ('2026-12-15T17:00:00Z', 'ogled-na-gumi', 'Оглед на гуми',
     'Какво казва гумата: маркировка, размер, индекс на товароносимост и скорост, DOT, дълбочина на протектора, зимни гуми.\n\n👉 https://ptp24.eu/#eksperti\n\n#ПТП24 #Гуми #Безопасност'),
]

REELS = [  # кратки вертикални откъси (Reels) – ден след всяко видео, 19:00 в София
    ('2026-12-10T17:00:00Z', 'reel_ptp', 'Следите от гуми разказват какво се е случило. Как се прави оглед на ПТП – откъс от поредицата „Експертите разясняват“.\n\n👉 Цялото видео – на страницата и на https://ptp24.eu/#eksperti\n\n#ПТП24 #ОгледНаПТП #Катастрофи'),
    ('2026-12-13T17:00:00Z', 'reel_opasna', 'Кога водачът е могъл да спре и кога ПТП е било неизбежно? Опасна зона за спиране – откъс от „Експертите разясняват“.\n\n👉 Цялото видео – на страницата и на https://ptp24.eu/#eksperti\n\n#ПТП24 #ОпаснаЗона #Катастрофи'),
    ('2026-12-16T17:00:00Z', 'reel_gumi', 'DOT, износване, дълбочина на протектора и зимна маркировка – какво казва гумата. Откъс от „Експертите разясняват“.\n\n👉 Цялото видео – на страницата и на https://ptp24.eu/#eksperti\n\n#ПТП24 #Гуми #ЗимниГуми'),
]

VIDEO1 = {  # видео с директно качване на файла (без file_url – Cloudflare спира ботовете на Meta)
    'vidimost-prez-noshta': ('Видимост през нощта',
        'Видимост през нощта – какво вижда водачът при къси и дълги светлини, как облеклото и положението на пешеходеца '
        'променят разстоянието за разпознаване, светлоотразители, контраст, заслепяване и вид на фаровете. '
        'Видеото е част от поредицата „Експертите разясняват“ на ПТП 24.\n\n'
        'Едно правилно решение спасява живот. Пътят не прощава грешки. Карайте внимателно!\n\n'
        '👉 https://ptp24.eu/#video\n\n#ПТП24 #ВидимостПрезНощта #Пешеходци #Безопасност'),
}


def upload_video(f, when):
    """video1:<файл>@<UTC ISO време или now>"""
    title, desc = VIDEO1[f]
    fields = {'title': title, 'description': desc, 'access_token': fb.TOKEN}
    if when != 'now':
        ts = int(time.mktime(time.strptime(when, '%Y-%m-%dT%H:%M:%SZ')) - time.timezone)
        if ts < time.time() + 900: sys.exit('времето е минало или е след по-малко от 15 мин.')
        fields.update(published='false', scheduled_publish_time=str(ts))
    raw = open(os.path.join(ROOT, 'video', f + '.mp4'), 'rb').read()
    bd = '----ptp24' + str(int(time.time()))
    body = b''
    for k, v in fields.items():
        body += f'--{bd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += f'--{bd}\r\nContent-Disposition: form-data; name="source"; filename="{f}.mp4"\r\nContent-Type: video/mp4\r\n\r\n'.encode() + raw + f'\r\n--{bd}--\r\n'.encode()
    req = urllib.request.Request(f'https://graph-video.facebook.com/{fb.VER}/{fb.PAGE}/videos', data=body, method='POST',
                                 headers={'Content-Type': f'multipart/form-data; boundary={bd}'})
    try:
        with urllib.request.urlopen(req, timeout=900) as r: print('видео:', f, when, json.load(r))
    except urllib.error.HTTPError as e:
        print('Facebook грешка:', e.code, e.read().decode('utf-8', 'ignore')[:500]); raise


def g(path, **q):
    q['access_token'] = fb.TOKEN
    with urllib.request.urlopen(f'https://graph.facebook.com/{fb.VER}/{path}?' + urllib.parse.urlencode(q), timeout=60) as r:
        return json.load(r)

def call(url, fields, method='POST'):
    data = urllib.parse.urlencode(dict(fields, access_token=fb.TOKEN)).encode()
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        print('Facebook грешка:', e.code, e.read().decode('utf-8', 'ignore')[:500]); raise

def items_all():
    d = {}
    for f in sorted(glob.glob(os.path.join(ROOT, 'novini', 'arhiv', '20*.json'))):
        for i in json.load(open(f, encoding='utf-8')): d[i['id']] = i
    for i in json.load(open(os.path.join(ROOT, 'novini', 'news.json'), encoding='utf-8'))['items']: d[i['id']] = i
    return d

def posts():
    out, res = [], g(f'{fb.PAGE}/posts', fields='id,message,created_time', limit=100)
    while True:
        out += res.get('data', [])
        nxt = res.get('paging', {}).get('next')
        if not nxt: break
        with urllib.request.urlopen(nxt, timeout=60) as r: res = json.load(r)
    return out

def news_posts():
    its = items_all(); todo = []
    for p in posts():
        m = re.search(r'ptp24\.eu/n/([\w-]+)', p.get('message') or '')
        if m and m[1] in its: todo.append((p, its[m[1]]))
    return sorted(todo, key=lambda x: x[0]['created_time'])

def main():
    mode = (sys.argv[1] if len(sys.argv) > 1 else '').strip()
    if not (fb.PAGE and fb.TOKEN): sys.exit('няма FB_PAGE_ID / FB_PAGE_TOKEN')
    if mode == 'about':
        msg = open(os.path.join(ROOT, 'scripts', 'fb_about.txt'), encoding='utf-8').read().strip()
        print('За нас:', fb._api('photos', {'url': f'{fb.SITE}/og.png', 'caption': msg}))
    elif mode == 'videos':
        for when, f, title, desc in VIDEOS:
            ts = int(time.mktime(time.strptime(when, '%Y-%m-%dT%H:%M:%SZ')) - time.timezone)
            if ts < time.time() + 900: print('пропуснато (минало време):', f); continue
            r = call(f'https://graph-video.facebook.com/{fb.VER}/{fb.PAGE}/videos',
                     {'file_url': f'{fb.SITE}/video/{f}.mp4', 'title': title, 'description': desc,
                      'published': 'false', 'scheduled_publish_time': ts})
            print('планирано видео:', f, when, r)
    elif mode.startswith('video1:'):
        f, when = mode.split(':', 1)[1].split('@')
        upload_video(f, when)
    elif mode.startswith('reels'):
        only = set(mode.split(':', 1)[1].split(',')) if ':' in mode else None   # напр. reels:reel_opasna,reel_gumi
        for when, f, desc in REELS:
            if only and f not in only: continue
            ts = int(time.mktime(time.strptime(when, '%Y-%m-%dT%H:%M:%SZ')) - time.timezone)
            if ts < time.time() + 900: print('пропуснат (минало време):', f); continue
            st = call(f'https://graph.facebook.com/{fb.VER}/{fb.PAGE}/video_reels', {'upload_phase': 'start'})
            vid = st['video_id']
            raw = open(os.path.join(ROOT, 'video', 'reels', f + '.mp4'), 'rb').read()   # качване на самия файл (Cloudflare не пуска ботовете на Meta)
            req = urllib.request.Request(f'https://rupload.facebook.com/video-upload/{fb.VER}/{vid}', data=raw, method='POST',
                headers={'Authorization': f'OAuth {fb.TOKEN}', 'offset': '0', 'file_size': str(len(raw)), 'Content-Type': 'application/octet-stream'})
            try:
                with urllib.request.urlopen(req, timeout=300) as r: print('качен', f, json.load(r))
            except urllib.error.HTTPError as e:
                print('rupload грешка:', e.code, e.read().decode('utf-8', 'ignore')[:500]); raise
            time.sleep(20)
            for opit in range(4):              # Facebook понякога връща временна грешка 500 – нов опит
                try:
                    fin = call(f'https://graph.facebook.com/{fb.VER}/{fb.PAGE}/video_reels',
                        {'upload_phase': 'finish', 'video_id': vid, 'video_state': 'SCHEDULED', 'scheduled_publish_time': ts, 'description': desc})
                    break
                except urllib.error.HTTPError as e:
                    if e.code < 500 or opit == 3: raise
                    time.sleep(30)
            print('планиран Reel:', f, when, fin)
    elif mode.startswith('post1:'):
        # еднократна публикация на една новина (с ръчните поправки от novini/ovr.json)
        iid = mode.split(':', 1)[1].strip()
        i = items_all()[iid]
        try: i.update(json.load(open(os.path.join(ROOT, 'novini', 'ovr.json'), encoding='utf-8')).get(iid) or {})
        except Exception as e: print('ovr', e)
        if str(i.get('img') or '').startswith('c'):
            import ilu; i['cr'] = ilu.credit(i['img'])
        print('публикувано:', iid, fb.post(i))
    elif mode.startswith('repost:'):
        # една новина с грешна снимка: старата публикация се трие и се пуска отново със снимката от сайта
        import ilu
        iid = mode.split(':', 1)[1].strip(); i = items_all()[iid]
        old = [p for p in posts() if f'ptp24.eu/n/{iid}' in (p.get('message') or '')]
        if not old or not ilu.live(i.get('img')): sys.exit('няма публикация или снимката не е готова')
        i['cr'] = ilu.credit(i['img']) if str(i['img']).startswith('c') else ''
        for p in old: call(f'https://graph.facebook.com/{fb.VER}/{p["id"]}', {}, method='DELETE'); print('изтрит', p['id'])
        print('публикувано:', iid, i['img'], fb.post(i))
    elif mode.startswith('custom:'):
        # еднократна ръчна публикация (мнение, документ): scripts/fb_custom/<име>.json с img, link, message
        c = json.load(open(os.path.join(ROOT, 'scripts', 'fb_custom', mode.split(':', 1)[1].strip() + '.json'), encoding='utf-8'))
        try:
            print('публикувано (снимка):', fb._api('photos', {'url': fb.SITE + c['img'], 'caption': c['message']}))
        except urllib.error.HTTPError as e:
            print('снимка – грешка', e.code, e.read().decode('utf-8', 'ignore')[:300], '→ публикувам като линк')
            print('публикувано (линк):', fb._api('feed', {'message': c['message'], 'link': fb.SITE + c['link']}))
    elif mode in ('plan', 'fix'):
        todo = news_posts()
        print('публикации на новини:', len(todo))
        for p, i in todo: print(p['created_time'], p['id'], i['id'], 'снимка:', i.get('img'), '|', i['title'][:60])
        if mode == 'fix':
            import ilu
            n, seen = 0, set()
            for p, i in todo:
                try:
                    key = re.sub(r'\W+', '', i['title'].lower())[:45]
                    if key in seen:            # дублирана новина – само се трие
                        call(f'https://graph.facebook.com/{fb.VER}/{p["id"]}', {}, method='DELETE'); print('изтрит дубликат', p['id']); continue
                    seen.add(key)
                    if not ilu.live(i.get('img')): i['img'] = ilu.pick(i)   # същата снимка като на сайта; изтритите – нова от запаса
                    i['cr'] = ilu.credit(i['img']) if str(i.get('img') or '').startswith('c') else ''
                    call(f'https://graph.facebook.com/{fb.VER}/{p["id"]}', {}, method='DELETE')
                    print('изтрит', p['id'], '→ нов', fb.post(i)); n += 1; time.sleep(6)
                except urllib.error.HTTPError as e:
                    print('грешка', p['id'], e.code, e.read().decode('utf-8', 'ignore')[:300])
            print('пуснати отново:', n, 'от', len(todo))
    elif mode.startswith('comment1:'):
        # Коментар с линка под публикацията на новината (comment1:<id на новина> или comment1:last – последната)
        iid = mode.split(':', 1)[1].strip()
        np_ = news_posts()
        hit = np_[-1:] if iid == 'last' else [x for x in np_ if x[1]['id'] == iid][-1:]
        if not hit: sys.exit('няма такава публикация: ' + iid)
        p, i = hit[0]
        print('публикация', p['id'], p['created_time'], i['id'])
        r = call(f'https://graph.facebook.com/{fb.VER}/{p["id"]}/comments', {'message': f'👉 {fb.label(fb.cut(i))} {fb.SITE}/n/{i["id"]}'})
        print('коментар:', r.get('id'))
    elif mode in ('linkplan', 'linkfix'):
        # „👉 линк“ → „👉 Пълният текст на сайта: линк“ (или „Прочетете на сайта:“); редът „(Пълният текст – на сайта.)“ отпада.
        # Редактира текста на същата публикация – реакциите, коментарите и гледанията остават.
        todo = []
        for p in posts():
            m = p.get('message') or ''
            if re.search(r'👉 https://ptp24\.eu/n/[\w-]+', m) and 'на сайта: https://ptp24.eu/n/' not in m:
                todo.append(p)
        print('за поправка:', len(todo))
        n = bad = 0
        for p in sorted(todo, key=lambda x: x['created_time']):
            old = p['message']; short = '(Пълният текст – на сайта.)' in old
            new = re.sub(r'\n*\(Пълният текст – на сайта\.\)', '', old)
            new = re.sub(r'👉 (https://ptp24\.eu/n/[\w-]+)', lambda m: f'👉 {fb.label(short)} {m[1]}', new, count=1)
            if mode == 'linkplan':
                print(p['created_time'], p['id'], 'съкратен' if short else 'пълен'); continue
            try:
                call(f'https://graph.facebook.com/{fb.VER}/{p["id"]}', {'message': new}); n += 1
            except urllib.error.HTTPError:
                bad += 1
                if bad >= 5 and n == 0: break        # редакцията не се приема – спира, без да опитва всички
            time.sleep(1.5)
        print('поправени:', n, 'неуспешни:', bad, 'от', len(todo))
    else:
        sys.exit('режим: about | videos | reels | plan | fix | linkplan | linkfix | post1:<id> | comment1:<id|last> | custom:<име>')

if __name__ == '__main__':
    main()
