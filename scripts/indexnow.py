#!/usr/bin/env python3
"""ПТП 24 – IndexNow: съобщава новите и променените страници на Bing, Yandex, Seznam, Naver и др.
Пуска се след публикуването; взима файловете, променени от началото на пускането (GITHUB_SHA..HEAD)."""
import json, os, subprocess, sys, time, urllib.request
sys.dont_write_bytecode = True
SITE, HOST = 'https://ptp24.eu', 'ptp24.eu'
KEY = 'f6e7f7cebc2ad8b230b8db1e4f3f34b5'          # публичен ключ за потвърждение (файлът /<ключ>.txt е на сайта)
STATIC = {'index.html': '/', 'arhiv.html': '/arhiv', 'karta.html': '/karta',
          'za-nas.html': '/za-nas', 'pravila.html': '/pravila', 'poveritelnost.html': '/poveritelnost'}

def url(f):
    if f in STATIC: return SITE + STATIC[f]
    for d in ('n/', 'oblast/', 'mesec/'):
        if f.startswith(d) and f.endswith('.html') and '/' not in f[len(d):]: return SITE + '/' + f[:-5]
    return None

def main():
    base = os.environ.get('GITHUB_SHA') or 'HEAD~1'
    r = subprocess.run(['git', 'diff', '--name-only', base, 'HEAD'], capture_output=True, text=True)
    urls = sorted({u for u in map(url, r.stdout.split()) if u})
    if not urls: print('IndexNow: няма нови страници'); return
    time.sleep(int(os.environ.get('INDEXNOW_WAIT', '90')))     # Cloudflare Pages публикува след push
    body = json.dumps({'host': HOST, 'key': KEY, 'keyLocation': f'{SITE}/{KEY}.txt', 'urlList': urls[:10000]}).encode()
    req = urllib.request.Request('https://api.indexnow.org/indexnow', data=body,
                                 headers={'Content-Type': 'application/json; charset=utf-8'})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp: print('IndexNow:', resp.status, len(urls), 'адреса')
    except Exception as e:
        print('IndexNow грешка:', e)

if __name__ == '__main__':
    main()
