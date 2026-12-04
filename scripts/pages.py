#!/usr/bin/env python3
"""ПТП 24 – статични страници за търсачките и за споделяне (без Claude API):
  /n/<id>          – отделна страница за всяка новина
  /oblast/<slug>   – всички новини за областта (+ /rss/<slug>.xml)
  /mesec/<ГГГГ-ММ> – всички новини за месеца
  /arhiv           – списък на областите и месеците
  /karta           – карта на ПТП по области и месеци
  sitemap.xml      – всички адреси
Пуска се от crawl.py и backfill.py след записа на новините. Записва само променените файлове."""
import json, os, re, html, glob, datetime as dt
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo('Europe/Sofia')
SITE = 'https://ptp24.eu'
PSLUG = {'Благоевград':'blagoevgrad','Бургас':'burgas','Варна':'varna','Велико Търново':'veliko-tarnovo','Видин':'vidin',
         'Враца':'vratsa','Габрово':'gabrovo','Добрич':'dobrich','Кърджали':'kardzhali','Кюстендил':'kyustendil','Ловеч':'lovech',
         'Монтана':'montana','Пазарджик':'pazardzhik','Перник':'pernik','Плевен':'pleven','Пловдив':'plovdiv','Разград':'razgrad',
         'Русе':'ruse','Силистра':'silistra','Сливен':'sliven','Смолян':'smolyan','София област':'sofia-oblast','Стара Загора':'stara-zagora',
         'Търговище':'targovishte','Хасково':'haskovo','Шумен':'shumen','Ямбол':'yambol','София (столица)':'sofia-grad'}
# приблизителни центрове на областите (за картата)
GEO = {'Благоевград':(41.80,23.30),'Бургас':(42.58,27.25),'Варна':(43.20,27.70),'Велико Търново':(43.10,25.65),'Видин':(43.85,22.75),
       'Враца':(43.40,23.65),'Габрово':(42.88,25.25),'Добрич':(43.60,27.90),'Кърджали':(41.60,25.40),'Кюстендил':(42.30,22.75),
       'Ловеч':(43.05,24.75),'Монтана':(43.45,23.15),'Пазарджик':(42.20,24.30),'Перник':(42.65,22.85),'Плевен':(43.40,24.60),
       'Пловдив':(42.15,24.85),'Разград':(43.55,26.55),'Русе':(43.70,25.95),'Силистра':(43.95,27.15),'Сливен':(42.70,26.30),
       'Смолян':(41.60,24.70),'София област':(42.60,23.70),'Стара Загора':(42.40,25.60),'Търговище':(43.25,26.50),'Хасково':(41.90,25.70),
       'Шумен':(43.25,27.00),'Ямбол':(42.40,26.65),'София (столица)':(42.70,23.32)}
MES = ['', 'януари', 'февруари', 'март', 'април', 'май', 'юни', 'юли', 'август', 'септември', 'октомври', 'ноември', 'декември']
e = lambda x: html.escape(str(x or ''), quote=True)

def mes_bg(m):                      # 2025-03 -> март 2025
    y, mm = m.split('-'); return f'{MES[int(mm)]} {y}'
def date_bg(d):
    try: y, m, dd = d.split('-'); return f'{int(dd)} {MES[int(m)]} {y}'
    except Exception: return d

FONTS = '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Golos+Text:wght@400;500;600;700&family=PT+Serif:wght@700&display=swap" rel="stylesheet">'
CSS = ''':root{color-scheme:light dark;--bg:light-dark(#fff,#0f1113);--ink:light-dark(#111315,#eceef0);--mut:light-dark(#5b6168,#9aa1a8);--ln:light-dark(#e4e4e0,#262a2f);--soft:light-dark(#f4f4f1,#171a1d);--red:#e10600;--blue:light-dark(#0b4fd6,#7aa7ff)}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:16.5px/1.6 "Golos Text",system-ui,"Segoe UI",Arial,sans-serif}
a{color:var(--blue)}.wrap{max-width:980px;margin:0 auto;padding:0 max(4vw,16px)}
h1,h2,h3{font-family:"PT Serif",Georgia,serif;line-height:1.15;text-wrap:balance}h1{font-size:clamp(28px,4vw,40px);margin:.3em 0 .4em}h2{font-size:24px;margin:1.4em 0 .5em}h3{font-size:19px;margin:0 0 .25em}
.mast{border-bottom:3px solid var(--ink);background:var(--bg);position:sticky;top:0;z-index:5}.mast .wrap{display:flex;align-items:center;gap:18px;padding-block:10px;flex-wrap:wrap}
.logo{text-decoration:none;color:var(--ink)}.logo b{font:700 32px/1 "PT Serif",Georgia,serif}.logo i{font-style:normal;color:var(--red)}
nav{display:flex;gap:14px;flex-wrap:wrap;font-size:15px}nav a{color:var(--ink);text-decoration:none;font-weight:500}nav a:hover{color:var(--red)}
.kick{display:flex;gap:10px;flex-wrap:wrap;align-items:center;font-size:14px;color:var(--mut)}.tag{background:var(--red);color:#fff;font-weight:700;font-size:12.5px;padding:3px 8px;border-radius:5px}.tag.g{background:var(--ink);color:var(--bg)}
.lead{font-size:18.5px}.box{background:var(--soft);border-left:4px solid var(--red);padding:12px 16px;border-radius:8px;margin:18px 0}.box b{display:block;margin-bottom:4px}
.toll{color:var(--red);font-weight:700}.kom{border:1px solid var(--ln);border-radius:10px;padding:12px 16px;margin:10px 0}.kom b{font-size:14.5px}.kom p{margin:.3em 0 0}.crumb{font-size:14px;color:var(--mut);margin-top:16px}.crumb a{color:var(--mut)}
ul.list{list-style:none;padding:0;margin:0}ul.list li{border-bottom:1px solid var(--ln);padding:14px 0}ul.list h3 a{color:var(--ink);text-decoration:none}ul.list h3 a:hover{color:var(--red)}ul.list p{margin:.3em 0 0;color:var(--mut);font-size:15.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:8px 18px;padding:0;list-style:none}
.tbl{border-collapse:collapse;width:100%;font-size:14.5px}.tbl td,.tbl th{border:1px solid var(--ln);padding:7px 9px;text-align:left;vertical-align:top}.tbl th{background:var(--soft)}
.btn{display:inline-block;background:var(--red);color:#fff;text-decoration:none;font-weight:700;padding:10px 18px;border-radius:999px}
footer{border-top:3px solid var(--ink);margin-top:40px;padding-block:22px;font-size:14px;color:var(--mut)}footer a{color:var(--mut)}
'''
NAV = ('<header class="mast"><div class="wrap"><a class="logo" href="/"><b>ПТП<i>24</i></b></a><nav>'
       '<a href="/#emisia">Емисия</a><a href="/#sadebna">Съдебна хроника</a><a href="/arhiv">Архив</a><a href="/karta">Карта</a>'
       '<a href="/#pishete">Пишете ни</a></nav></div></header>')
FOOT = ('<footer><div class="wrap"><b>ПТП 24</b> · ptp24.eu · пътни новини от цяла България<br>'
        '<a href="/za-nas">За нас</a> · <a href="/pravila">Общи условия</a> · <a href="/poveritelnost">Поверителност</a> · '
        '<a href="/arhiv">Архив</a> · <a href="/rss.xml">RSS</a> · <a href="mailto:redakcia@ptp24.eu">redakcia@ptp24.eu</a></div></footer>')

def page(title, desc, path, body, jsonld=None, extra_head=''):
    ld = f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ''
    return (f'<!DOCTYPE html>\n<html lang="bg"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(title)}</title><meta name="description" content="{e(desc[:300])}"><link rel="canonical" href="{SITE}{path}">'
            f'<meta property="og:type" content="article"><meta property="og:site_name" content="ПТП 24"><meta property="og:title" content="{e(title)}">'
            f'<meta property="og:description" content="{e(desc[:300])}"><meta property="og:url" content="{SITE}{path}">'
            f'<meta property="og:image" content="{SITE}/og.png"><meta property="og:locale" content="bg_BG"><meta name="twitter:card" content="summary_large_image">'
            f'<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="alternate" type="application/rss+xml" title="ПТП 24" href="/rss.xml">'
            f'{FONTS}<link rel="stylesheet" href="/p.css?v=1">{extra_head}{ld}</head><body>{NAV}<main class="wrap">{body}</main>{FOOT}</body></html>\n')

def write(rel, text, changed):
    p = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p) and open(p, encoding='utf-8').read() == text: return
    open(p, 'w', encoding='utf-8').write(text); changed.append(rel)

def toll(i):
    t = []
    if i.get('killed'): t.append(f'{i["killed"]} загинал{"и" if i["killed"] > 1 else ""}')
    if i.get('injured'): t.append(f'{i["injured"]} ранен{"и" if i["injured"] > 1 else ""}')
    return f'<span class="toll">{", ".join(t)}</span>' if t else ''

def li(i):
    return (f'<li><div class="kick"><span class="tag{"" if i["type"] == "ПТП" else " g"}">{e(i["type"])}</span>'
            f'<span>{e(i["region"])} · {e(date_bg(i["date"]))} {e(i.get("time", ""))}</span>{toll(i)}</div>'
            f'<h3><a href="/n/{e(i["id"])}">{e(i["title"])}</a></h3><p>{e(i["summary"][:220])}{"…" if len(i["summary"]) > 220 else ""}</p></li>')

def load_items():
    by = {}
    for f in sorted(glob.glob(os.path.join(ROOT, 'novini', 'arhiv', '20*.json'))):
        try:
            for i in json.load(open(f, encoding='utf-8')): by[i['id']] = i
        except Exception: pass
    try:
        for i in json.load(open(os.path.join(ROOT, 'novini', 'news.json'), encoding='utf-8')).get('items', []): by[i['id']] = i
    except Exception: pass
    items = [i for i in by.values() if i.get('region') in PSLUG and re.fullmatch(r'20\d\d-\d\d-\d\d', i.get('date', ''))]
    return sorted(items, key=lambda i: (i['date'], i.get('time', '')), reverse=True)

def news_page(i):
    sl = PSLUG[i['region']]; m = i['date'][:7]
    body = (f'<div class="crumb"><a href="/">Начало</a> › <a href="/oblast/{sl}">{e(i["region"])}</a> › <a href="/mesec/{m}">{e(mes_bg(m))}</a></div>'
            f'<article><div class="kick" style="margin-top:14px"><span class="tag{"" if i["type"] == "ПТП" else " g"}">{e(i["type"])}</span>'
            f'<span>{e(i["region"])} · {e(date_bg(i["date"]))} {e(i.get("time", ""))}</span>{toll(i)}</div>'
            f'<h1>{e(i["title"])}</h1>' + (f'<p class="kick">{e(i["place"])}</p>' if i.get('place') else '') +
            f'<p class="lead">{e(i["summary"])}</p>' +
            (f'<div class="box"><b>Етап на делото</b>{e(i["case"])}</div>' if i.get('case') else '') +
            '<h2>Коментари</h2>' +
            (f'<div class="kom"><b>Експертът обяснява</b><p>{e(i["expert"])}</p></div>' if i.get('expert') else '') +
            f'<p><a class="btn" href="/#{e(i["id"])}">Коментирайте или изпратете становище →</a></p>'
            f'<p class="crumb">Още новини: <a href="/oblast/{sl}">{e(i["region"])}</a> · <a href="/mesec/{m}">{e(mes_bg(m))}</a></p></article>')
    ld = {'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': i['title'][:110], 'description': i['summary'][:300],
          'datePublished': i['date'] + 'T' + (i.get('time') or '12:00') + ':00+02:00', 'dateModified': (i.get('added') or i['date'] + 'T12:00:00+02:00'),
          'mainEntityOfPage': f'{SITE}/n/{i["id"]}', 'image': [f'{SITE}/og.png'], 'inLanguage': 'bg',
          'contentLocation': {'@type': 'Place', 'name': (i.get('place') or i['region']) + ', България'},
          'author': {'@type': 'Organization', 'name': 'ПТП 24', 'url': SITE},
          'publisher': {'@type': 'Organization', 'name': 'ПТП 24', 'logo': {'@type': 'ImageObject', 'url': f'{SITE}/logo.png'}}}
    return page(f'{i["title"]} – ПТП 24', i['summary'], f'/n/{i["id"]}', body, ld)

def rss(title, link, items):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>', f'<title>{e(title)}</title><link>{e(link)}</link>',
           f'<description>{e(title)}</description><language>bg</language>']
    for i in items[:40]:
        out.append(f'<item><title>{e(i["title"])}</title><link>{SITE}/n/{e(i["id"])}</link><guid>{SITE}/n/{e(i["id"])}</guid>'
                   f'<category>{e(i["type"])}</category><description>{e(i["summary"])}</description></item>')
    return '\n'.join(out + ['</channel></rss>']) + '\n'

def karta(items, months):
    agg = {}
    for i in items:
        a = agg.setdefault(i['date'][:7], {}).setdefault(i['region'], [0, 0, 0])
        a[0] += 1
        if i['type'] == 'ПТП': a[1] += int(i.get('killed') or 0); a[2] += int(i.get('injured') or 0)
    geo = {r: [GEO[r][0], GEO[r][1], PSLUG[r]] for r in PSLUG}
    opts = ''.join(f'<option value="{m}">{e(mes_bg(m))}</option>' for m in months)
    years = sorted({m[:4] for m in months}, reverse=True)
    yopts = ''.join(f'<option value="y{y}">цялата {y} г.</option>' for y in years)
    head = ('<link rel="stylesheet" href="/lib/leaflet/leaflet.css">'
            '<style>#map{height:min(70vh,620px);border-radius:12px;border:1px solid var(--ln);margin:12px 0}.ctl{display:flex;gap:12px;align-items:center;flex-wrap:wrap}'
            '.ctl select{font:inherit;padding:8px 10px;border-radius:8px;border:1px solid var(--ln);background:var(--bg);color:var(--ink)}.sum{font-size:15px;color:var(--mut)}</style>')
    body = (f'<h1>Карта на ПТП по области</h1><p>Кръговете показват броя на новините за ПТП и съдебни дела в областта за избрания период; '
            f'в скоби – загинали и ранени при самите ПТП по публикуваните данни (без статистики и съдебни дела, за да не се броят два пъти). Натиснете кръг за подробности.</p>'
            f'<div class="ctl"><label>Период <select id="per"><option value="all">всички месеци</option>{yopts}{opts}</select></label>'
            f'<span class="sum" id="sum"></span></div><div id="map" role="img" aria-label="Карта на България с броя ПТП по области"></div>'
            f'<p class="sum">Данните са по новините в ПТП 24 (медии и ОДМВР) и не са официална статистика. Местоположението е центърът на областта.</p>'
            '<script src="/lib/leaflet/leaflet.js"></script><script>'
            f'const A={json.dumps(agg, ensure_ascii=False, separators=(",", ":"))},G={json.dumps(geo, ensure_ascii=False, separators=(",", ":"))};'
            '''const map=L.map('map',{scrollWheelZoom:false}).setView([42.75,25.3],7);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:12,attribution:'&copy; OpenStreetMap'}).addTo(map);
let lay=L.layerGroup().addTo(map);const per=document.getElementById('per');
function draw(){lay.clearLayers();const v=per.value,tot={};let N=0,K=0,I=0;
 for(const m in A){if(v!=='all'&&!(v[0]==='y'?m.startsWith(v.slice(1)):m===v))continue;for(const r in A[m]){const t=tot[r]||(tot[r]=[0,0,0]);A[m][r].forEach((x,k)=>t[k]+=x)}}
 for(const r in tot){const [n,k,i]=tot[r];N+=n;K+=k;I+=i;const g=G[r];if(!g)continue;
  L.circleMarker([g[0],g[1]],{radius:6+Math.sqrt(n)*3,color:'#e10600',weight:2,fillColor:'#e10600',fillOpacity:.35})
   .bindPopup('<b>'+r+'</b><br>'+n+' новини'+(k||i?' ('+k+' загинали, '+i+' ранени)':'')+'<br><a href="/oblast/'+g[2]+'">Всички новини за областта →</a>')
   .bindTooltip(r+': '+n).addTo(lay)}
 document.getElementById('sum').textContent='Общо: '+N+' новини, '+K+' загинали, '+I+' ранени'}
per.onchange=draw;draw();</script>''')
    return page('Карта на ПТП по области – ПТП 24', 'Интерактивна карта на катастрофите в България по области и месеци – брой ПТП, загинали и ранени.', '/karta', body, extra_head=head)

def build():
    changed = []; write('p.css', CSS, changed)
    items = load_items()
    by_r, by_m = {}, {}
    for i in items:
        by_r.setdefault(i['region'], []).append(i); by_m.setdefault(i['date'][:7], []).append(i)
    for i in items: write(f'n/{i["id"]}.html', news_page(i), changed)
    for r, sl in PSLUG.items():
        lst = by_r.get(r, [])
        k = sum(int(i.get('killed') or 0) for i in lst if i['type'] == 'ПТП')
        body = (f'<div class="crumb"><a href="/">Начало</a> › <a href="/arhiv">Архив</a> › {e(r)}</div><h1>Катастрофи и ПТП – {e(r)}</h1>'
                f'<p>{len(lst)} новини за ПТП и съдебни дела в област {e(r)} от архива на ПТП 24' + (f', {k} загинали' if k else '') +
                f'. <a href="/rss/{sl}.xml">RSS за областта</a> · <a href="/karta">Карта</a></p><ul class="list">{"".join(li(i) for i in lst)}</ul>')
        write(f'oblast/{sl}.html', page(f'Катастрофи {r} – ПТП и пътни новини | ПТП 24', f'Всички катастрофи, ПТП и съдебни дела в област {r}: последни новини и архив.', f'/oblast/{sl}', body), changed)
        write(f'rss/{sl}.xml', rss(f'ПТП 24 – {r}', f'{SITE}/oblast/{sl}', lst), changed)
    months = sorted(by_m, reverse=True)
    for m in months:
        lst = by_m[m]; days = {}
        for i in lst: days.setdefault(i['date'], []).append(i)
        body = (f'<div class="crumb"><a href="/">Начало</a> › <a href="/arhiv">Архив</a> › {e(mes_bg(m))}</div><h1>Катастрофи и ПТП – {e(mes_bg(m))}</h1>'
                f'<p>{len(lst)} новини от цялата страна.</p>' +
                ''.join(f'<h2>{e(date_bg(d))}</h2><ul class="list">{"".join(li(i) for i in days[d])}</ul>' for d in sorted(days, reverse=True)))
        write(f'mesec/{m}.html', page(f'Катастрофи {mes_bg(m)} – ПТП 24', f'Всички катастрофи и ПТП в България за {mes_bg(m)} – по дни и области.', f'/mesec/{m}', body), changed)
    body = ('<h1>Архив на катастрофите</h1><h2>По области</h2><ul class="grid">' +
            ''.join(f'<li><a href="/oblast/{sl}">{e(r)}</a> ({len(by_r.get(r, []))})</li>' for r, sl in sorted(PSLUG.items())) +
            '</ul><h2>По месеци</h2><ul class="grid">' + ''.join(f'<li><a href="/mesec/{m}">{e(mes_bg(m))}</a> ({len(by_m[m])})</li>' for m in months) +
            '</ul><p><a href="/karta">Карта на ПТП по области →</a></p>')
    write('arhiv.html', page('Архив на катастрофите по области и месеци – ПТП 24', 'Архив на новините за ПТП и съдебни дела в България по области и по месеци.', '/arhiv', body), changed)
    write('karta.html', karta(items, months), changed)
    import static_pages as SP
    for k, (t, d, b) in SP.PAGES.items(): write(f'{k}.html', page(t, d, f'/{k}', b), changed)
    now = dt.datetime.now(TZ).strftime('%Y-%m-%d')
    urls = [('/', now, 'hourly', '1.0'), ('/arhiv', now, 'daily', '0.8'), ('/karta', now, 'daily', '0.7'), ('/za-nas', None, 'yearly', '0.3'), ('/pravila', None, 'yearly', '0.2'), ('/poveritelnost', None, 'yearly', '0.2')]
    urls += [(f'/oblast/{sl}', by_r[r][0]['date'] if by_r.get(r) else None, 'daily', '0.7') for r, sl in PSLUG.items()]
    urls += [(f'/mesec/{m}', by_m[m][0]['date'], 'weekly', '0.5') for m in months]
    urls += [(f'/n/{i["id"]}', i['date'], None, '0.6') for i in items]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, lm, cf, pr in urls:
        sm.append(f' <url><loc>{SITE}{u}</loc>' + (f'<lastmod>{lm}</lastmod>' if lm else '') + (f'<changefreq>{cf}</changefreq>' if cf else '') + f'<priority>{pr}</priority></url>')
    write('sitemap.xml', '\n'.join(sm + ['</urlset>']) + '\n', changed)
    return changed

if __name__ == '__main__':
    ch = build(); print('променени файлове:', len(ch))
