#!/usr/bin/env python3
"""ПТП 24 – автоматично публикуване на новите новини във Facebook страницата.
Пуска се от crawl.yml след публикуването на сайта. Чете /tmp/ptp24_new.json (новите id от този обход, записани от crawl.py).
Нужни тайни в GitHub (Settings → Secrets and variables → Actions): FB_PAGE_ID и FB_PAGE_TOKEN (дълготраен токен на страницата).
Без тях скриптът не прави нищо. FB_API_VERSION – по избор (по подразбиране v26.0)."""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = 'https://ptp24.eu'
PAGE = (os.environ.get('FB_PAGE_ID') or '').strip()
TOKEN = (os.environ.get('FB_PAGE_TOKEN') or '').strip()
VER = (os.environ.get('FB_API_VERSION') or 'v26.0').strip()
NEW = '/tmp/ptp24_new.json'

def _page_token(tok):
    """Ако в тайната е сложен ключ на потребител (а не на страницата), взема от него ключа на страницата ПТП 24."""
    if not (PAGE and tok): return tok
    try:
        q = urllib.parse.urlencode({'fields': 'access_token', 'access_token': tok})
        with urllib.request.urlopen(f'https://graph.facebook.com/{VER}/{PAGE}?{q}', timeout=30) as r:
            pt = json.load(r).get('access_token')
        if pt and pt != tok:
            print('FB: ползва се ключът на страницата, получен от ключа на потребителя', file=sys.stderr)
        return pt or tok
    except Exception as e:
        print('FB: ключът на страницата не можа да се провери:', e, file=sys.stderr)
        return tok

TOKEN = _page_token(TOKEN)
MAX_POSTS = 15          # таван за един обход – да не се „залива“ страницата

TAG = {'ПТП': '🔴 ГОРЕЩО', 'Съдебна хроника': '⚖️ СЪДЕБНА ХРОНИКА', 'Анализ': '📊 АНАЛИЗ', 'Пътна обстановка': '⚠️ ПЪТНА ОБСТАНОВКА'}

def log(*a): print(*a, file=sys.stderr, flush=True)

def hashtag(s):
    return '#' + ''.join(ch for ch in s.replace(' ', '') if ch.isalnum())

def big(i):
    """Тежко ПТП – загинал или 3+ пострадали."""
    return int(i.get('killed') or 0) > 0 or int(i.get('injured') or 0) >= 3

def body(i):
    """Целият преразказ от сайта (а ако няма – резюмето). Facebook приема до 63 000 знака – съкращава се само над 60 000."""
    t = (i.get('text') or '').strip()
    if not t:
        return i['summary']
    out = ''
    for par in [x.strip() for x in t.split('\n\n') if x.strip()]:
        if out and len(out) + len(par) > 60000: break
        out += ('\n\n' if out else '') + par
    return out

def cut(i):
    """Съкратен ли е текстът във Facebook спрямо сайта."""
    t = (i.get('text') or '').strip()
    return bool(t and len(body(i)) < len(t))

COMMENT_NOTE = '👉 Прочетете на сайта – линкът е в първия коментар 👇'
# Линкът в първия коментар иска разрешение pages_manage_engagement за ключа на страницата.
# Докато го няма (Facebook връща #200), линкът остава в самата публикация.
LINK_IN_COMMENT = os.environ.get('FB_LINK_IN_COMMENT') == '1'

def label(short):
    return 'Пълният текст на сайта:' if short else 'Прочетете на сайта:'

def message(i, link=None):
    if link is None: link = not LINK_IN_COMMENT
    """link=False – линкът към сайта отива в първия коментар (както при медиите), а в публикацията се казва това."""
    head = TAG.get(i.get('type'), '🔴 ГОРЕЩО')
    if i.get('region') == 'Чужбина':     # ПТП в чужбина с пострадали българи
        head = '🌍 ЧУЖБИНА' if i.get('type') in (None, 'ПТП') else head + ' · 🌍 ЧУЖБИНА'
    toll = []
    if int(i.get('killed') or 0): toll.append(f'загинали: {i["killed"]}')
    if int(i.get('injured') or 0): toll.append(f'пострадали: {i["injured"]}')
    parts = [f'{head} | {i["title"]}', '',
             f'📍 {i.get("place") or i["region"]} · {".".join(reversed(i["date"].split("-")))} {i.get("time", "")}'.strip() + (f' · {", ".join(toll)}' if toll else ''),
             '', body(i)]
    if i.get('type') == 'ПТП':
        parts += ['', '📢 Търсят се очевидци: ако сте видели това ПТП или имате снимки, видеозапис или други данни за него – пишете ни в съобщение или на ptp24.eu. Материалите могат да бъдат публикувани след преценка и обработка от редакцията.']
    parts += ['', f'👉 {label(cut(i))} {SITE}/n/{i["id"]}' if link else COMMENT_NOTE, '', kw.hashtags(i)]
    if i.get('cr'): parts += ['', i['cr']]
    return '\n'.join(parts)

def live(url, tries=12):
    """Изчаква страницата да е публикувана (Cloudflare), за да има Facebook правилен преглед на връзката."""
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)'})
            with urllib.request.urlopen(req, timeout=20) as r:
                if url.rsplit('/', 1)[-1] in r.read().decode('utf-8', 'ignore'):
                    return True
        except Exception:
            pass
        time.sleep(15)
    return False

def _call(path, fields):
    data = urllib.parse.urlencode(dict(fields, access_token=TOKEN)).encode()
    req = urllib.request.Request(f'https://graph.facebook.com/{VER}/{path}', data=data)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def _api(edge, fields):
    res = _call(f'{PAGE}/{edge}', fields)
    return res.get('post_id') or res.get('id')

def link_comment(pid, i):
    """Първият коментар под публикацията – линкът към новината на сайта.
    Ако коментарът не мине, линкът се добавя в самата публикация, за да не остане без него."""
    url = f'{SITE}/n/{i["id"]}'
    try:
        _call(f'{pid}/comments', {'message': f'👉 {label(cut(i))} {url}'})
        return True
    except urllib.error.HTTPError as e:
        log('Facebook коментар с линк – грешка:', i['id'], e.code, e.read().decode('utf-8', 'ignore')[:200])
    try:
        _call(pid, {'message': message(i, link=True)})
        log('Facebook: линкът е добавен в публикацията', i['id'])
    except urllib.error.HTTPError as e:
        log('Facebook: и редакцията не мина', i['id'], e.code, e.read().decode('utf-8', 'ignore')[:200])
    return False

def post(i):
    """Публикация със снимка (Facebook показва снимките на повече хора от линковете), линкът – в първия коментар;
    при грешка със снимката – като линк (тогава линкът е и в текста)."""
    if i.get('img'):
        try:
            pid = _api('photos', {'url': f'{SITE}/img/ilu/{i["img"]}.jpg', 'caption': message(i)})
            if LINK_IN_COMMENT:
                time.sleep(3)
                link_comment(pid, i)
            return pid
        except urllib.error.HTTPError as e:
            log('Facebook снимка – грешка, публикувам като линк:', i['id'], e.code, e.read().decode('utf-8', 'ignore')[:200])
    return _api('feed', {'message': message(i, link=True), 'link': f'{SITE}/n/{i["id"]}'})

def main():
    if not (PAGE and TOKEN):
        log('Facebook: няма FB_PAGE_ID / FB_PAGE_TOKEN – пропускам'); return
    try:
        ids = json.load(open(NEW, encoding='utf-8'))
    except Exception:
        log('Facebook: няма нови новини'); return
    items = {i['id']: i for i in json.load(open(os.path.join(ROOT, 'novini', 'news.json'), encoding='utf-8')).get('items', [])}
    todo = [items[x] for x in ids if x in items][:MAX_POSTS]
    if not todo:
        log('Facebook: няма нови новини'); return
    live(f'{SITE}/n/{todo[0]["id"]}')
    n = 0
    for i in reversed(todo):          # по-старите първо – най-новата остава най-отгоре в страницата
        try:
            pid = post(i); n += 1; log('Facebook:', i['id'], pid)
            time.sleep(5)
        except urllib.error.HTTPError as e:
            log('Facebook грешка:', i['id'], e.code, e.read().decode('utf-8', 'ignore')[:300])
            if e.code in (400, 401, 403) and n == 0:
                break                 # грешен или изтекъл токен – няма смисъл да се опитва нататък
        except Exception as e:
            log('Facebook грешка:', i['id'], e)
    log('Facebook: публикувани', n, 'от', len(todo))

if __name__ == '__main__':
    main()
