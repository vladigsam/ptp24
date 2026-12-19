#!/usr/bin/env python3
"""ПТП 24 – следене на законопроекти в Народното събрание (parliament.bg, публичното API).
При ново развитие (разпореждане, доклад на комисия, гласуване, приемане, обнародване, оттегляне):
  1) добавя ред в таблицата „Етапи“ на страницата на законопроекта;
  2) публикува кратка новина (тип „Анализ“) с връзка към страницата и към parliament.bg.
Текстът се съставя само от данните в API – без изкуствен интелект и без оценки.
Първото пускане само запомня сегашното състояние (без публикуване)."""
import datetime as dt, hashlib, json, os, re, sys, urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, 'novini', 'zakonoproekti.json')
API = 'https://www.parliament.bg/api/v1/bill/{}'
PAGE_NS = 'https://www.parliament.bg/bg/bills/ID/{}'
TZ = ZoneInfo('Europe/Sofia')

WATCH = {
    167687: {
        'page': 'mnenie/edinstvoto-na-veshtite-lica-dava-rezultat.html',
        'url': '/mnenie/edinstvoto-na-veshtite-lica-dava-rezultat',
        'ime': 'законопроекта за изменение на НПК за още 2 години за изпита на вещите лица автоексперти',
        'kratko': 'Изпитът на автоекспертите',
        'predmet': 'законопроекта за изпита на вещите лица автоексперти',
    },
}

LISTS = {   # списъци в API → вид на етапа
    'order': 'Разпореждане на председателя на Народното събрание',
    'stan_list': 'Доклад на комисия',
    'stan_list2': 'Доклад на комисия за второ гласуване',
    'stan_list2_1': 'Доклад на комисия за второ гласуване',
    'standp_list': 'Становище по законопроекта',
    'stan_list_veto': 'Доклад по наложено вето',
    'steno_com': 'Обсъждане в комисия',
    'steno_hall': 'Обсъждане в пленарна зала',
    'activity': 'Гласуване',              # уточнява се в events(): решение на комисия или гласуване в пленарна зала
    'proposal_12_list': 'Предложения между първо и второ гласуване',
    'union_list': 'Обединяване с друг законопроект',
    'trans_list': 'Преразпределяне на законопроекта',
}

# Отделна новина излиза само при тези етапи; всичко останало (доклади, становища, стенограми…) влиза само в таблицата „Етапи“.
VAZHNI = ('activity', 'final', 'dv', 'veto', 'withdrawn')

# Проверка два пъти на ден, само в работни дни (понеделник–петък): при пълните обхождания в 13:23 и 18:23 ч.
# Ако обхождането в някой от часовете е пропуснато или parliament.bg не отговори, проверката става при следващото.
CHASOVE = ((13, 20), (18, 20))

def vreme_e(now, checked):
    """Дължима ли е проверка: минал е часът ѝ за днес и след него още не е проверявано."""
    now = now.astimezone(TZ)
    if now.weekday() > 4: return False
    minali = [now.replace(hour=h, minute=m, second=0, microsecond=0) for h, m in CHASOVE if (now.hour, now.minute) >= (h, m)]
    if not minali: return False
    try: return dt.datetime.fromisoformat(checked) < minali[-1]
    except Exception: return True

def log(*a): print('законопроекти:', *a, file=sys.stderr, flush=True)

def fetch(bid):
    req = urllib.request.Request(API.format(bid), headers={'User-Agent': 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)',
                                                            'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def _date(x):
    for k, v in x.items():
        if re.search(r'dat|date', k, re.I) and isinstance(v, str):
            m = re.match(r'(\d{4})-(\d{2})-(\d{2})', v)
            if m and m.group(1) != '0000' and m.group(1) != '0001': return m.group(0)
    return ''

def _text(x):
    out = []
    for k, v in x.items():
        if isinstance(v, str) and v.strip() and not re.search(r'file|id$|_id|dat|date|link|url', k, re.I) and len(v) > 3:
            out.append(v.strip())
    return ' · '.join(dict.fromkeys(out))[:400]

def _kom(x):
    k = (x.get('A_ns_CL_value') or '').strip()
    return k if k and not (x.get('Pl_Sten_id') or 0) else ''

def _cetene(x):
    return re.sub(r'^\s*(комисии|зала|пленарна зала)\s+', '', (x.get('L_Act_St2_name') or '').strip(), flags=re.I)

def glasuvane(x):
    """Запис от 'activity': решение на комисия (има комисия, няма стенограма от зала) или гласуване в пленарна зала."""
    kom, st, ct = _kom(x), (x.get('L_Act_St_name') or '').strip(), _cetene(x)
    if kom:
        return 'Решение на комисия', f'{kom} – {st or "решение"}{(" на " + ct) if ct else ""}'
    return 'Гласуване в пленарна зала', f'Народното събрание – {st or "гласуване"}{(" на " + ct) if ct else ""}'

def zaglavie(w, e):
    """Заглавие и следващ етап за новина по запис от 'activity'."""
    lab, txt = e[2], e[3]
    subj, _, rest = txt.partition(' – ')
    subj = re.sub(r'^Комисия\b', 'Комисията', subj)
    st, _, ct = rest.partition(' на ')
    if st == 'приет':
        t = f'{subj} прие{(" на " + ct) if ct else ""} {w.get("predmet") or w["ime"]}'
    else:
        t = f'{w["kratko"]}: {subj} – законопроектът е {rest}'
    if lab == 'Решение на комисия' and 'първо' in ct: nxt = 'Предстои първо гласуване в пленарна зала.'
    elif lab == 'Решение на комисия' and 'второ' in ct: nxt = 'Предстои второ гласуване в пленарна зала.'
    elif 'първо' in ct: nxt = 'Предстои обсъждане в комисия и второ гласуване в пленарна зала.'
    elif 'второ' in ct: nxt = 'Предстои обнародване в „Държавен вестник“.'
    else: nxt = ''
    return t[:180], nxt

def events(d):
    """Всички етапи в записа на законопроекта: (ключ, дата, вид, описание, файл)."""
    ev = []
    folder = d.get('A_ns_folder') or ''
    act_ids = {x.get('L_Act_A_id') for x in d.get('activity') or [] if isinstance(x, dict) and x.get('L_Act_A_id')}
    for name, label in LISTS.items():
        for x in d.get(name) or []:
            if not isinstance(x, dict): continue
            key = name + ':' + hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
            fn = x.get('FILENAME') or ''
            txt = _text(x)
            if name == 'activity':
                label, txt = glasuvane(x)
            elif name == 'steno_com' and x.get('L_Act_A_id') in act_ids:
                label = None                      # същото събитие като в 'activity' – само се запомня, без нов ред
            ev.append((key, _date(x), label, txt, f'https://www.parliament.bg/bills/{folder}/{fn}' if fn and folder else ''))
    if (d.get('L_ActL_final') or '').strip():
        ev.append(('final:' + d['L_ActL_final'][:60], '', 'Приет окончателно от Народното събрание', d['L_ActL_final'].strip(), ''))
    if (d.get('L_Act_dv_iss') or '').strip():
        ev.append(('dv:' + str(d['L_Act_dv_iss']), _date({'d': d.get('L_Act_date2') or ''}),
                   'Обнародван в „Държавен вестник“', f'ДВ, бр. {d["L_Act_dv_iss"]}' + (f' от {d["L_Act_dv_year"]} г.' if d.get('L_Act_dv_year') else ''), ''))
    if d.get('L_Act_veto_date'):
        ev.append(('veto:' + str(d['L_Act_veto_date']), _date({'d': str(d['L_Act_veto_date'])}), 'Наложено вето', str(d.get('L_Act_veto') or ''), ''))
    if d.get('withdrawn'):
        ev.append(('withdrawn', '', 'Законопроектът е оттеглен', '', ''))
    return ev

def bg(d):
    return '.'.join(reversed(d.split('-'))) if d else ''

def esc(s):
    return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')

def add_rows(page, new):
    p = os.path.join(ROOT, page)
    t = open(p, encoding='utf-8').read()
    def row(dt_, label, txt, fl):
        doc = ' (<a href="%s" target="_blank" rel="noopener">документ</a>)' % esc(fl) if fl else ''
        return ('<tr><td style="padding:6px;border-bottom:1px solid #ddd">%s</td>'
                '<td style="padding:6px;border-bottom:1px solid #ddd">%s%s%s</td></tr>\n'
                % (esc(bg(dt_) or '—'), esc(label), (' – ' + esc(txt)) if txt else '', doc))
    rows = ''.join(row(d_, l, t_, f) for _, d_, l, t_, f in new)
    m = re.search(r'<tr><td[^>]*>предстои</td>', t)
    if m: t = t[:m.start()] + rows + t[m.start():]
    else: t = t.replace('</tbody></table>', rows + '</tbody></table>', 1)
    upd = dt.datetime.now(TZ).strftime('%d.%m.%Y %H:%M')
    t = re.sub(r'Етапите се обновяват при всяко ново развитие\.(?: Последна проверка с промяна: [^<]*? ч\.(?=\s|$))?',
               f'Етапите се обновяват при всяко ново развитие. Последна проверка с промяна: {upd} ч.', t, 1)
    open(p, 'w', encoding='utf-8').write(t)

def news_item(bid, w, new, now):
    day = now.strftime('%Y-%m-%d')
    labels = '; '.join(dict.fromkeys(l for _, _, l, _, _ in new))
    first = new[-1]
    if first[2] in ('Решение на комисия', 'Гласуване в пленарна зала'):
        title, nxt = zaglavie(w, first)
    else:
        title, nxt = f'{w["kratko"]}: {first[2][0].lower() + first[2][1:]}'[:180], ''
    kog = f' на {bg(first[1])}' if first[1] else ''
    lines = [f'{label}{(" (" + bg(d_) + ")") if d_ else ""}: {txt.rstrip(" .")}.' if txt else f'{label}{(" (" + bg(d_) + ")") if d_ else ""}.'
             for _, d_, label, txt, _ in new]
    if first[2] in ('Решение на комисия', 'Гласуване в пленарна зала') and first[1]:
        head = f'На {bg(first[1])} г. {title}.'
    else:
        head = f'{title}{kog}.'
    summary = head + (f' {nxt}' if nxt else '') + ' Пълният текст и всички етапи – на страницата на законопроекта.'
    text = '\n\n'.join([f'По данните в сайта на Народното събрание по {w["ime"]} (вх. № 52-654-01-183) има ново развитие:'] + lines +
                       ([nxt] if nxt else []) +
                       [f'Пълният текст на законопроекта, мотивите и таблицата с всички етапи са на страницата https://ptp24.eu{w["url"]} .',
                        'Новината е съставена автоматично по публичните данни на Народното събрание и се обновява при всяко следващо развитие.'])
    hid = hashlib.sha1(('zak' + str(bid) + '|'.join(k for k, *_ in new)).encode()).hexdigest()[:8]
    return {'date': day, 'time': now.strftime('%H:%M'), 'region': 'София (столица)', 'place': 'София, Народно събрание',
            'type': 'Анализ', 'title': title, 'summary': summary, 'expert': '', 'case': labels[:200], 'icon': 'gavel',
            'killed': 0, 'injured': 0, 'sources': [{'name': 'Народно събрание', 'url': PAGE_NS.format(bid)}],
            'id': f'{day}-{hid}', 'text': text, 'sx': 1, 'scene': ['court'], 'added': now.isoformat(timespec='seconds'), 'zak': bid}

def check(items, now=None, vinagi=False):
    """Проверява законопроектите; връща броя публикувани новини (добавени в items)."""
    now = now or dt.datetime.now(TZ)
    try: st = json.load(open(STATE, encoding='utf-8'))
    except Exception: st = {}
    pub = 0
    for bid, w in WATCH.items():
        s0 = st.get(str(bid)) or {}
        if s0.get('seen') and not vinagi and not vreme_e(now, s0.get('checked')): continue
        try:
            d = fetch(bid)
        except Exception as e:
            log(bid, 'грешка при четене', e); continue
        ev = events(d)
        s = st.setdefault(str(bid), {})
        seen = set(s.get('seen') or [])
        if not s.get('seen'):                 # първо пускане – само запомня
            s['seen'] = [k for k, *_ in ev]; s['checked'] = now.isoformat(timespec='seconds')
            log(bid, 'начално състояние', len(ev), 'етапа'); continue
        new = [e for e in ev if e[0] not in seen]
        s['checked'] = now.isoformat(timespec='seconds')
        s['seen'] = list(seen | {k for k, *_ in new if k})
        prev = {tuple(x) for l in s.get('log') or [] for x in l.get('new') or []}
        # дублирани записи (стенограма = решение) и вече отразени етапи (parliament.bg понякога обновява стари записи) – само се запомнят
        new = [e for e in new if e[2] and (e[1], e[2], e[3]) not in prev]
        if not new:
            log(bid, 'без промяна'); continue
        new.sort(key=lambda e: e[1] or '9999')
        try: add_rows(w['page'], new)
        except Exception as e: log(bid, 'таблица', e)
        vazhni = [e for e in new if e[0].split(':')[0] in VAZHNI
                  and (not e[0].startswith('activity:') or re.search(r' – (приет|отхвърлен|неприет)', e[3]))]   # „внесен“ и „обсъждане“ – без новина
        if vazhni:
            it = news_item(bid, w, vazhni, now)
            if it['id'] not in {i['id'] for i in items}:
                items.append(it); pub += 1
        s.setdefault('log', []).append({'t': now.isoformat(timespec='seconds'), 'new': [[e[1], e[2], e[3]] for e in new]})
        log(bid, 'ново развитие:', '; '.join(e[2] for e in new))
    json.dump(st, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return pub

if __name__ == '__main__':      # ръчна проверка: python scripts/zakonoproekti.py
    its = []; print(check(its, vinagi=True)); print(json.dumps(its, ensure_ascii=False, indent=1)[:2000])
