#!/usr/bin/env python3
"""ПТП 24 – IndexNow: съобщава новите и променените страници на Bing, Yandex, Seznam, Naver и др.
Пуска се след публикуването; взима файловете, променени от началото на пускането (GITHUB_SHA..HEAD)."""
import json, os, subprocess, sys, time, urllib.error, urllib.request
sys.dont_write_bytecode = True
SITE, HOST = 'https://ptp24.eu', 'ptp24.eu'
KEY = '9570e57af7b99dead3aa32d4a5947667'          # публичен ключ за потвърждение (файлът /<ключ>.txt е на сайта)
STATIC = {'index.html': '/', 'arhiv.html': '/arhiv',
          'za-nas.html': '/za-nas', 'pravila.html': '/pravila', 'poveritelnost.html': '/poveritelnost',
          'karta.html': '/karta', 'patna-obstanovka.html': '/patna-obstanovka', 'simulator.html': '/simulator'}

def url(f):
    if f in STATIC: return SITE + STATIC[f]
    for d in ('n/', 'oblast/', 'mesec/', 'mnenie/'):
        if f.startswith(d) and f.endswith('.html') and '/' not in f[len(d):]: return SITE + '/' + f[:-5]
    return None

def main():
    base = os.environ.get('GITHUB_SHA') or 'HEAD~1'
    r = subprocess.run(['git', 'diff', '--name-only', base, 'HEAD'], capture_output=True, text=True)
    urls = sorted({u for u in map(url, r.stdout.split()) if u})
    nov = [u for u in urls if '/n/' in u]
    if len(nov) > 200: urls = [u for u in urls if '/n/' not in u] + nov[-100:]     # масова промяна на шаблона – не засипваме търсачките
    if not urls: print('IndexNow: няма нови страници'); return
    time.sleep(int(os.environ.get('INDEXNOW_WAIT', '90')))     # Cloudflare Pages публикува след push
    body = json.dumps({'host': HOST, 'key': KEY, 'keyLocation': f'{SITE}/{KEY}.txt', 'urlList': urls[:10000]}).encode()
    # първо общият адрес, при отказ – директно Bing и Yandex; в лога – пълният отговор
    for ep in ('https://api.indexnow.org/indexnow', 'https://www.bing.com/indexnow', 'https://yandex.com/indexnow'):
        req = urllib.request.Request(ep, data=body, headers={'Content-Type': 'application/json; charset=utf-8',
                                                             'User-Agent': 'ptp24-indexnow/1.0 (+https://ptp24.eu)'})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                print('IndexNow:', ep.split('/')[2], resp.status, len(urls), 'адреса')
                if ep.startswith('https://api.'): return
        except urllib.error.HTTPError as e:
            try: txt = e.read().decode('utf-8', 'replace')[:300].replace('\n', ' ')
            except Exception: txt = ''
            print('IndexNow грешка:', ep.split('/')[2], e.code, e.reason, '|', txt)
        except Exception as e:
            print('IndexNow грешка:', ep.split('/')[2], e)

if __name__ == '__main__':
    main()
