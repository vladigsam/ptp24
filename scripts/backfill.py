#!/usr/bin/env python3
"""ПТП 24 – еднократно попълване на архива назад във времето (от 01.01.2025).
Всяко пускане обработва няколко седмици (от по-новите към по-старите), записва ги в
novini/arhiv/ГГГГ-ММ.json и пуска следващото, докато стигне 2025-01-01.
Източници: съобщенията на 28-те ОДМВР (официални) + Google News за седмицата."""
import json, os, re, sys, time, subprocess, urllib.parse, datetime as dt
sys.dont_write_bytecode = True
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crawl as C

MODE = os.environ.get('BF_MODE', 'all')   # all – всички ПТП (2024); sad – само съдебни дела за ПТП (2025 – 2026)
START = dt.date(2024, 1, 1) if MODE == 'all' else dt.date(2025, 1, 1)
if os.environ.get('BF_START'): START = dt.date.fromisoformat(os.environ['BF_START'])   # по-стари дела: напр. 2024-01-01
DKEY = 'done' if MODE == 'all' else 'done_sad'
END = dt.date(2026, 11, 5)          # от 06.11.2026 нататък новините ги има от ежечасния обход
if os.environ.get('BF_END'): END = dt.date.fromisoformat(os.environ['BF_END'])   # за попълване на пропуск, напр. 2026-12-01
STATE = os.path.join(C.ARCH_DIR, 'backfill.json')
BUDGET = int(os.environ.get('BF_BUDGET_SEC', '1080'))   # секунди работа в едно пускане
T0 = time.time()
log = C.log
# Само по-значимите събития – иначе архивът излиза твърде скъп (кредитът е ограничен).
BG_QUERIES = ['катастрофа загина', 'блъсна пешеходец', 'тежка катастрофа', 'присъда катастрофа',
              'катастрофа ранени', 'катастрофа обвинение шофьор', 'съд дело катастрофа', 'осъден шофьор']
SAD_QUERIES = ['присъда катастрофа', 'осъден шофьор загинал', 'съд дело катастрофа', 'обвинение шофьор катастрофа',
               'прокуратура катастрофа загина', 'споразумение катастрофа съд', 'апелативен съд катастрофа']
if MODE == 'sad': BG_QUERIES = SAD_QUERIES
MAX_MEDIA = 70 if MODE == 'all' else 40                       # заглавия от медиите на седмица
COST_CAP = float(os.environ.get('BF_COST_CAP', '113'))   # $ – спира, когато прогнозният разход го достигне
PRICE_IN, PRICE_OUT, PRICE_WS = 3e-6, 15e-6, 0.01   # $ за токен / търсене (ориентировъчно)
SPENT = [0.0]
ST = {'cost': 0.0}

SAD_NOTE = ('САМО СЪДЕБНА ХРОНИКА: включвай единствено новини за съдебни дела и досъдебни производства, свързани с ПТП – '
            'обвинения, мерки за неотклонение, присъди, споразумения, обжалвания, решения на апелативни и върховни съдилища. '
            'Категория (tag): „Съдебна хроника“. Не включвай самите катастрофи без съдебна част.\n\n')
def weeks():
    """Седмиците (пон–нед), от последната към първата."""
    d = END
    while d >= START:
        a = max(START, d - dt.timedelta(days=d.weekday()))
        yield a, d
        d = a - dt.timedelta(days=1)

# ---------- ОДМВР: новините на областта за периода ----------
NEWS_SEC = {}
def news_section(reg):
    if reg in NEWS_SEC: return NEWS_SEC[reg]
    home = C.HOMES.get(reg) or ''
    u = None
    for h in C.SEC_RE.findall(home):
        if 'бюлетин' not in urllib.parse.unquote(h).lower():
            u = urllib.parse.urljoin('https://www.mvr.bg/', h); break
    NEWS_SEC[reg] = u
    return u

def od_period(reg, a, b, seen):
    su = news_section(reg)
    if not su: return []
    out, links = [], []
    for p in range(1, 6):
        q = {'from': a.strftime('%d.%m.%Y'), 'to': b.strftime('%d.%m.%Y')}
        if p > 1: q['p'] = str(p)
        try:
            lp = C.get(su + '?' + urllib.parse.urlencode(q))
        except Exception as e:
            log('ОДМВР списък', reg, e); break
        n0 = len(links)
        for m in C.ITEM_RE.finditer(lp):
            u = urllib.parse.urljoin('https://www.mvr.bg/', m.group(1))
            if u in seen or u in [x[0] for x in links]: continue
            d = C.near_date(lp, m)
            if d and not (a.isoformat() <= d <= b.isoformat()): continue
            t = re.sub(r'\s+', ' ', C.html.unescape(re.sub(r'<[^>]+>', '', m.group(3)))).strip()
            if C.ROAD.search(t) and not C.NOT_ROAD.search(t):
                links.append((u, t, d))
        if len(links) == n0 and p > 1: break
        if not re.search(r'[?&]p=%d"' % (p + 1), lp): break
    for u, t, d in links[:15]:
        try:
            txt = ' '.join(C.body_paras(C.get(u)))[:1200]
        except Exception as e:
            log('ОДМВР статия', reg, e); continue
        if C.CRASH.search(t + ' ' + txt):
            out.append({'title': f'{t} ({d}) – {txt}', 'source': f'ОДМВР – {reg}', 'url': u, 'od': True})
    return out

# ---------- Google News за седмицата ----------
def media(a, b, known):
    seen, out = set(), []
    for q in BG_QUERIES:
        qq = f'{q} after:{a.isoformat()} before:{(b + dt.timedelta(days=1)).isoformat()}'
        url = 'https://news.google.com/rss/search?' + urllib.parse.urlencode({'q': qq, 'hl': 'bg', 'gl': 'BG', 'ceid': 'BG:bg'})
        root = None
        for k in range(3):
            try:
                root = ET.fromstring(C.get(url)); break
            except Exception as e:
                log('RSS', q, e); time.sleep(30 * (k + 1))
        time.sleep(6)
        if root is None: continue
        for it in root.iter('item'):
            t = (it.findtext('title') or '').strip(); src = (it.findtext('source') or '').strip()
            if src and t.endswith(' - ' + src): t = t[: -len(src) - 3]
            k = C.norm(t)
            if not t or k in seen or k in known: continue
            seen.add(k)
            out.append({'title': t, 'source': src, 'published': it.findtext('pubDate') or ''})
    return out[:MAX_MEDIA]

# ---------- Claude ----------
# Токенът за достъп от GitHub OIDC изтича след ~10 минути – опресняваме го.
FED = {'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'federation_rule_id': 'fdrl_016dHVaQETbHVJthQMn1fNGQ',
       'organization_id': '1fc195fa-ac80-45fe-878e-5087fe6bd9fd', 'service_account_id': 'svac_018pYumiu1vkbE3UZyhDTdsn',
       'workspace_id': 'wrkspc_014ibSsUeb41JdwJ1raCpnfN'}
TOK_T = [time.time()]
import threading
TOK_LOCK = threading.Lock()
def refresh_token(force=False):
    with TOK_LOCK:
        if not force and time.time() - TOK_T[0] < 420: return
        u, t = os.environ.get('ACTIONS_ID_TOKEN_REQUEST_URL'), os.environ.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN')
        if not u or not t: return
        try:
            r = C.urllib.request.Request(u + '&audience=' + urllib.parse.quote('https://api.anthropic.com'), headers={'Authorization': 'Bearer ' + t})
            jwt = json.load(C.urllib.request.urlopen(r, timeout=30))['value']
            body = dict(FED, assertion=jwt)
            r = C.urllib.request.Request('https://api.anthropic.com/v1/oauth/token', data=json.dumps(body).encode(),
                                         headers={'content-type': 'application/json'})
            C.TOKEN = json.load(C.urllib.request.urlopen(r, timeout=60))['access_token']
            TOK_T[0] = time.time(); log('токенът е опреснен')
        except Exception as e:
            log('опресняване на токена', e)

def ask(cands, a, b, published):
    body = {
        'model': C.MODEL, 'max_tokens': 16000, 'system': C.SYSTEM + '\n\n' + C.EXPERT_STYLE,
        'tools': [{'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 10 if MODE == 'all' else 6}],
        'messages': [{'role': 'user', 'content':
            f'АРХИВНО ПОПЪЛВАНЕ. Събитията са от периода {a:%d.%m.%Y} – {b:%d.%m.%Y}. „date“ и „time“ са на самото събитие '
            f'(ако часът не е известен – празно). Ако едно заглавие се отнася за по-ранно събитие (напр. присъда), date е датата на новината.\n\n'
            + (SAD_NOTE if MODE == 'sad' else '') +
            'Заглавия от медиите:\n' + '\n'.join(f'- {c["title"]} ({c["source"]}, {c["published"]})' for c in cands if not c.get('od')) +
            '\n\nСъобщения на ОДМВР (официален източник):\n' +
            '\n'.join(f'- [{c["source"]}] {c["title"]} URL: {c["url"]}' for c in cands if c.get('od')) +
            '\n\nВече публикувани (не ги повтаряй):\n' + '\n'.join(f'- {t}' for t in published[-60:])}]}
    req = C.urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
        headers={'authorization': f'Bearer {C.TOKEN}', 'anthropic-version': os.environ.get('ANTHROPIC_VERSION', '2023-06-01'),
                 'content-type': 'application/json'})
    for k in range(3):
        refresh_token()
        req.headers['Authorization'] = f'Bearer {C.TOKEN}'
        try:
            with C.urllib.request.urlopen(req, timeout=400) as r:
                res = json.load(r); break
        except C.urllib.error.HTTPError as e:
            msg = e.read().decode('utf-8', 'replace')[:600]
            log('Claude HTTP', e.code, msg)
            if e.code == 401 and k < 2: refresh_token(force=True); continue
            if e.code in (400, 401, 403) or 'credit' in msg.lower(): raise SystemExit('Claude: ' + str(e.code))
            time.sleep(20 * (k + 1))
        except Exception as e:
            log('Claude', e); time.sleep(20 * (k + 1))
    else:
        return None
    text = ''.join(x.get('text', '') for x in res.get('content', []) if x.get('type') == 'text')
    m = re.search(r'\[.*\]', text, re.S)
    u = res.get('usage') or {}
    SPENT[0] += u.get('input_tokens', 0) * PRICE_IN + u.get('output_tokens', 0) * PRICE_OUT + \
        (u.get('server_tool_use') or {}).get('web_search_requests', 0) * PRICE_WS
    log('usage', u.get('input_tokens'), u.get('output_tokens'), (u.get('server_tool_use') or {}).get('web_search_requests'), f'≈${SPENT[0]:.2f}')
    try:
        return json.loads(m.group(0)) if m else []
    except Exception:
        return []

# ---------- запис в архива (винаги върху последната версия от GitHub) ----------
def load_month(m):
    p = os.path.join(C.ARCH_DIR, m + '.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else []

def git(*a):
    return subprocess.run(['git', *a], cwd=C.ROOT, capture_output=True, text=True)

def publish(new_items, done_weeks):
    for k in range(6):
        git('fetch', 'origin', 'main'); git('reset', '--hard', 'origin/main')
        st = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {'done': []}
        st[DKEY] = sorted(set(st.get(DKEY, [])) | set(done_weeks)); st['updated'] = C.NOW.isoformat(timespec='seconds')
        st['cost'] = round(ST['cost'] + SPENT[0], 2); st['items'] = st.get('items', 0) + len(new_items)
        C.archive(new_items)
        try:
            import pages; pages.build()
        except Exception as e:
            log('страници', e)
        json.dump(st, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False)
        git('add', '-A', '.')
        if git('diff', '--cached', '--quiet').returncode == 0: return st
        git('commit', '-m', f'Архив{" (съд)" if MODE == "sad" else ""}: {min(done_weeks)} – {max(done_weeks)} (+{len(new_items)})')
        r = git('push')
        if r.returncode == 0: return st
        log('push', r.stderr[-300:]); time.sleep(10)
    raise SystemExit('push неуспешен')

def main():
    os.makedirs(C.ARCH_DIR, exist_ok=True)
    git('config', 'user.name', 'ptp24-bot'); git('config', 'user.email', 'ptp24-bot@users.noreply.github.com')
    st = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {'done': []}
    ST['cost'] = st.get('cost', 0.0)
    if os.path.exists(os.path.join(C.ARCH_DIR, 'backfill_stop')): log('спряно'); return
    if ST['cost'] > COST_CAP: log('лимитът е достигнат'); return
    todo = [(a, b) for a, b in weeks() if a.isoformat() not in st.get(DKEY, [])]
    log('режим', MODE, 'остават седмици', len(todo))
    if not todo:
        nxt = 'sad' if MODE == 'all' else ''
        with open(os.environ.get('GITHUB_OUTPUT', os.devnull), 'a') as f:
            f.write(f'left={1 if nxt else 0}\nmode={nxt}\n')
        return
    C.odmvr()                                    # начални страници на ОДМВР (за адресите на секциите)
    new, done, stop = [], [], False
    try:
        weeks_loop(todo, new, done)
    except SystemExit as e:
        log('спиране', e); stop = True
    if done:
        st = publish(new, done)
    left = 0 if stop else len([1 for a, b in weeks() if a.isoformat() not in st.get(DKEY, [])])
    nxt = MODE
    if left == 0 and not stop and MODE == 'all': left, nxt = 1, 'sad'     # след 2024 – съдебните дела за 2025 – 2026
    log('готови седмици', len(st.get(DKEY, [])), 'остават', left, 'следващ режим', nxt)
    with open(os.environ.get('GITHUB_OUTPUT', os.devnull), 'a') as f:
        f.write(f'left={left}\nmode={nxt}\n')

def weeks_loop(todo, new, done):
    for a, b in todo:
        if time.time() - T0 > BUDGET: break
        arch = load_month(a.strftime('%Y-%m')) + load_month(b.strftime('%Y-%m'))
        known_t = {C.norm(i['title']) for i in arch + new}
        known_u = {s['url'] for i in arch + new for s in i.get('sources', [])}
        od = []
        if MODE == 'all':
            with ThreadPoolExecutor(6) as ex:
                od = [x for lst in ex.map(lambda r: od_period(r, a, b, known_u), C.REGIONS) for x in lst]
        md = media(a, b, known_t)
        cands = od + md
        log(f'{a}–{b}: ОДМВР {len(od)}, медии {len(md)}')
        chunks = ([od[i:i + 40] for i in range(0, len(od), 40)] + [md]) if md else [od[i:i + 40] for i in range(0, len(od), 40)]
        chunks = [c for c in chunks if c]
        pub = [i['title'] for i in arch]
        with ThreadPoolExecutor(3) as ex:
            res = list(ex.map(lambda ch: ask(ch, a, b, pub), chunks))
        if ST['cost'] + SPENT[0] > COST_CAP:
            raise SystemExit(f'лимит ${COST_CAP} достигнат')
        if any(r is None for r in res):
            log(f'{a}–{b}: Claude не отговори – седмицата остава за следващото пускане'); continue
        added = 0
        for raw in [x for lst in res for x in lst]:
            o = C.clean(raw)
            if not o or not (START.isoformat() <= o['date'] <= END.isoformat()): continue
            if C.norm(o['title']) in known_t or o['id'] in {i['id'] for i in new}: continue
            o['arhiv'] = 1
            new.append(o); known_t.add(C.norm(o['title'])); added += 1
        try:
            refresh_token(); C.ensure_style(new[len(new) - added:]) if added else None   # стилът на бележката на експерта
        except Exception as e:
            log('стил', e)
        done.append(a.isoformat())
        log(f'{a}–{b}: добавени {added}')

if __name__ == '__main__':
    main()
