#!/usr/bin/env python3
"""Пазач на ПТП 24. Само гледа – не променя сайта, новините и робота.
Проверява: 1) новите новини излезли ли са на ptp24.eu; 2) работи ли роботът; 3) работи ли формата за сигнали.
При проблем отваря Issue, възложен на собственика – GitHub праща имейл с това заглавие. Докато проблемът трае, няма втори имейл; като се оправи, Issue се затваря."""
import datetime as dt, json, os, subprocess, sys, time, urllib.request
from zoneinfo import ZoneInfo

SITE, REPO, OWNER = 'https://ptp24.eu', os.environ['REPO'], os.environ['OWNER']
NOW = dt.datetime.now(ZoneInfo('Europe/Sofia'))
WAIT, STEP = int(os.getenv('WAIT', '600')), int(os.getenv('STEP', '30'))
TITLE = {'sait': '!!! ПТП 24: новините НЕ ИЗЛИЗАТ на сайта',
         'robot': '!!! ПТП 24: роботът НЕ РАБОТИ',
         'signali': '!!! ПТП 24: формата за сигнали НЕ РАБОТИ',
         'proba': 'ПТП 24: пробно известие – всичко е наред'}

def get(url):
    r = urllib.request.Request(url, headers={'user-agent': 'Mozilla/5.0 (compatible; ptp24-pazach)', 'cache-control': 'no-cache'})
    with urllib.request.urlopen(r, timeout=20) as f: return f.read().decode('utf-8', 'replace')

def gh(*a): return subprocess.run(['gh', *a], check=True, capture_output=True, text=True).stdout

def repo_news():
    subprocess.run(['git', 'fetch', '-q', '--depth=1', 'origin', 'main'], check=True)
    d = json.loads(subprocess.run(['git', 'show', 'origin/main:novini/news.json'], check=True, capture_output=True, text=True).stdout)
    return sorted(d['items'], key=lambda x: x.get('added') or '')[-5:]

def sait():
    """None = наред, иначе текст. Чака до WAIT секунди – Cloudflare публикува за 1–2 минути."""
    start, want = time.time(), {x['id'] for x in repo_news()}
    while True:
        try:
            have = {x['id'] for x in json.loads(get(f'{SITE}/novini/news.json?t={int(time.time())}'))['items']}
            err, miss = '', want - have
        except Exception as e: err, miss = f'Сайтът не отговаря: {e}', want
        if not miss: return None
        if time.time() - start > WAIT: break
        time.sleep(STEP)
    last = repo_news()                                    # ако междувременно новина е свалена нарочно – не е проблем
    miss = [x for x in last if x['id'] in miss]
    if err: return err
    if not miss: return None
    return 'Роботът е записал тези новини, но ги няма на сайта повече от 10 минути:\n\n' + '\n'.join('- ' + x['title'] for x in miss) + \
        '\n\nНай-вероятно Cloudflare е спрял публикуването (лимит 500 на месец) или има повреда при него. Сайтът си стои с последната версия.'

def robot():
    if not 10 <= NOW.hour <= 23: return None              # нощем не обхожда; първото пускане е в 7:08
    runs = json.loads(gh('api', f'repos/{REPO}/actions/workflows/crawl.yml/runs?per_page=40'))['workflow_runs']
    ok = [dt.datetime.fromisoformat(r['updated_at'].replace('Z', '+00:00')) for r in runs if r['conclusion'] == 'success']
    if ok and (NOW - max(ok)).total_seconds() < 2 * 3600: return None
    when = max(ok).astimezone(NOW.tzinfo).strftime('%d.%m.%Y, %H:%M') if ok else 'няма данни'
    return f'Роботът не е завършвал успешно повече от 2 часа. Последно успешно обхождане: {when}.'

def signali():
    for i in range(3):
        try:
            if json.loads(get('https://signal.ptp24.eu/health')).get('ok'): return None
            err = 'неочакван отговор'
        except Exception as e: err = e
        if i < 2: time.sleep(min(60, STEP * 2))
    return f'signal.ptp24.eu не отговаря ({err}). Читателите не могат да пращат снимки и видео. Провери включено ли е устройството, което приема файловете.'

def main():
    if os.getenv('PROBA') == 'true':
        u = gh('issue', 'create', '-R', REPO, '-t', TITLE['proba'], '-a', OWNER, '-b', f'@{OWNER} Така ще изглежда известието, ако нещо спре. Не е нужно да правиш нищо.').strip()
        gh('issue', 'close', u); print('пробно известие:', u); return
    opened = {i['title']: i['number'] for i in json.loads(gh('issue', 'list', '-R', REPO, '--state', 'open', '--json', 'number,title', '-L', '50'))}
    checks = {'sait': sait, 'robot': robot, 'signali': signali}
    if os.getenv('EVENT') == 'workflow_run': del checks['signali']          # формата – веднъж на час стига
    bad = 0
    for k, f in checks.items():
        try: p = f()
        except Exception as e: print(k, 'проверката не можа да се направи:', e); bad = 1; continue
        n = opened.get(TITLE[k]); print(k, '–', p or 'наред')
        if p and not n: gh('issue', 'create', '-R', REPO, '-t', TITLE[k], '-a', OWNER, '-b', f'@{OWNER} {p}\n\nОтвори чата с Claude и прати това съобщение.')
        elif n and not p: gh('issue', 'close', str(n), '-R', REPO, '-c', f'Оправи се – {NOW:%d.%m.%Y, %H:%M}.')
    sys.exit(bad)

if __name__ == '__main__': main()
