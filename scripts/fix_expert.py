#!/usr/bin/env python3
"""Еднократна поправка на бележките „Експертът обяснява“ в news.json и в архива по стила от stil.py.
  python scripts/fix_expert.py            – намира бележките извън стила и ги преработва (Claude API), записва картата в /tmp/stil_map.json
  python scripts/fix_expert.py --apply F  – само прилага готова карта (без API), напр. след git pull
Таван на разхода: FIX_BUDGET (в $, по подразбиране 8). FIX_FROM=ГГГГ-ММ-ДД – само новините от тази дата нататък."""
import json, os, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import crawl as C, stil

ROOT = C.ROOT
FILES = [C.NEWS] + sorted(glob.glob(os.path.join(ROOT, 'novini', 'arhiv', '20*.json')))
MAP = '/tmp/stil_map.json'
FROM = (os.environ.get('FIX_FROM') or '').strip()   # напр. 2026-12-04

def lst(d):
    return d.get('items', []) if isinstance(d, dict) else d

def load():
    return {f: json.load(open(f, encoding='utf-8')) for f in FILES}

def apply(docs, m):
    n = 0
    for f, d in docs.items():
        ch = False
        for i in lst(d):
            if isinstance(i, dict) and i.get('id') in m and i.get('expert') != m[i['id']]:
                i['expert'] = m[i['id']]; ch = True; n += 1
        if ch:
            if f == C.NEWS:
                json.dump(d, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            else:                                   # архивът е без отстъпи, както го пише crawl.archive()
                json.dump(d, open(f, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    return n

def main():
    docs = load()
    if len(sys.argv) > 2 and sys.argv[1] == '--apply':
        m = json.load(open(sys.argv[2], encoding='utf-8'))
    else:
        by = {}
        for d in docs.values():
            for i in lst(d):
                if not isinstance(i, dict) or not i.get('expert'):
                    continue
                if FROM:   # само новините от дадена дата нататък – и наново по вариантите за независимост / ценз
                    if i.get('date', '') >= FROM and (stil.needs_fix(i) or stil.needs_nezav(i)):
                        by[i['id']] = i
                elif stil.needs_fix(i):
                    by[i['id']] = i
        bad = list(by.values())
        C.log('бележки извън стила', len(bad))
        budget = float(os.environ.get('FIX_BUDGET') or 8)
        m = {}
        for k in range(0, len(bad), 25):
            if C.SPENT[0] >= budget:
                C.log('таван на разхода', round(C.SPENT[0], 2)); break
            part = bad[k:k + 25]
            try:
                m.update(stil.rewrite(part, C.ask_text))
            except Exception as e:
                C.log('пакет', k, e)
            for i in part:                       # резерва – поправка на думите
                if i['id'] not in m:
                    t = stil.fallback(i)
                    if not stil.problems(t): m[i['id']] = t
            C.log(f'{min(k + 25, len(bad))}/{len(bad)}', f'≈${C.SPENT[0]:.2f}')
        json.dump(m, open(MAP, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    n = apply(docs, m)
    C.log('поправени записи', n)
    try:
        C.statics(lst(json.load(open(C.NEWS, encoding='utf-8'))))
    except Exception as e:
        C.log('statics', e)
    import pages
    C.log('страници', len(pages.build()))

if __name__ == '__main__':
    main()
