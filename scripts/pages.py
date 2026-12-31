#!/usr/bin/env python3
"""ПТП 24 – статични страници за търсачките и за споделяне (без Claude API):
  /n/<id>          – отделна страница за всяка новина
  /oblast/<slug>   – всички новини за областта (+ /rss/<slug>.xml)
  /mesec/<ГГГГ-ММ> – всички новини за месеца
  /arhiv           – архив: търсене по област, дата и дума + официална статистика (МВР и НСИ)
  /karta           – карта на всички ПТП по отворените данни на МВР (novini/mvr, scripts/mvr.py)
  sitemap.xml      – всички адреси
  news-sitemap.xml – новините от последните 2 дни (Google News)
Пуска се от crawl.py и backfill.py след записа на новините. Записва само променените файлове."""
import json, os, re, html, glob, datetime as dt
from zoneinfo import ZoneInfo
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ilu
import kw
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo('Europe/Sofia')
SITE = 'https://ptp24.eu'
FB = 'https://www.facebook.com/profile.php?id=61597278331496'   # страницата „ПТП 24“
CFB = '<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon=\'{"token": "a4cbc505a61b42ab9e10493efcbea1a4"}\'></script>'   # Cloudflare Web Analytics
PSLUG = {'Благоевград':'blagoevgrad','Бургас':'burgas','Варна':'varna','Велико Търново':'veliko-tarnovo','Видин':'vidin',
         'Враца':'vratsa','Габрово':'gabrovo','Добрич':'dobrich','Кърджали':'kardzhali','Кюстендил':'kyustendil','Ловеч':'lovech',
         'Монтана':'montana','Пазарджик':'pazardzhik','Перник':'pernik','Плевен':'pleven','Пловдив':'plovdiv','Разград':'razgrad',
         'Русе':'ruse','Силистра':'silistra','Сливен':'sliven','Смолян':'smolyan','София област':'sofia-oblast','Стара Загора':'stara-zagora',
         'Търговище':'targovishte','Хасково':'haskovo','Шумен':'shumen','Ямбол':'yambol','София (столица)':'sofia-grad'}
PSLUG_X = {**PSLUG, 'Чужбина': 'chuzhbina'}   # новини за ПТП в чужбина с българи – без карта и статистика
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
.logo{text-decoration:none;color:var(--ink);display:flex;align-items:center}.logo img{display:block;height:40px;width:auto;border-radius:6px}.ci{height:34px;width:auto;vertical-align:middle;border-radius:5px;margin-right:4px}.logo b{font:700 32px/1 "PT Serif",Georgia,serif}.logo i{font-style:normal;color:var(--red)}
.kick{display:flex;gap:10px;flex-wrap:wrap;align-items:center;font-size:14px;color:var(--mut)}.tag{background:var(--red);color:#fff;font-weight:700;font-size:12.5px;padding:3px 8px;border-radius:5px}.tag.g{background:var(--ink);color:var(--bg)}
.lead{font-size:18.5px}.box{background:var(--soft);border-left:4px solid var(--red);padding:12px 16px;border-radius:8px;margin:18px 0}.box b{display:block;margin-bottom:4px}
.toll{color:var(--red);font-weight:700}.ochev{border-left:4px solid var(--red);background:light-dark(#fff5f4,#1d1514);border-radius:8px;padding:12px 16px;margin:14px 0}.ochev b{color:var(--red);font-size:15px}.ochev p{margin:.3em 0 .6em}.ochev .pill{display:inline-block;background:var(--red);color:#fff;border-radius:999px;padding:7px 14px;font-weight:700;text-decoration:none;font-size:14px}.kom{border:1px solid var(--ln);border-radius:10px;padding:12px 16px;margin:10px 0}.kom b{font-size:14.5px}.kom p{margin:.3em 0 0}.crumb{font-size:14px;color:var(--mut);margin-top:16px}.crumb a{color:var(--mut)}
ul.list{list-style:none;padding:0;margin:0}ul.list li{border-bottom:1px solid var(--ln);padding:14px 0}ul.list h3 a{color:var(--ink);text-decoration:none}ul.list h3 a:hover{color:var(--red)}ul.list p{margin:.3em 0 0;color:var(--mut);font-size:15.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:8px 18px;padding:0;list-style:none}
.tbl{border-collapse:collapse;width:100%;font-size:14.5px}.tbl td,.tbl th{border:1px solid var(--ln);padding:7px 9px;text-align:left;vertical-align:top}.tbl th{background:var(--soft)}
.btn{display:inline-block;background:var(--red);color:#fff;text-decoration:none;font-weight:700;padding:10px 18px;border-radius:999px}
footer{border-top:3px solid var(--ink);margin-top:40px;padding-block:22px;font-size:14px;color:var(--mut)}footer a{color:var(--mut)}
.mast{border-bottom:3px solid var(--ink);background:var(--bg);position:sticky;top:0;z-index:10}
.mast .wrap{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:4px 16px;padding-block:8px}
.mast .logo{grid-column:1;grid-row:1}.mast .mact{grid-column:3;grid-row:1;display:flex;gap:8px;align-items:center}
.mast .mnav{grid-column:2;grid-row:1;display:flex;justify-content:center;gap:2px;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;margin:0;-webkit-overflow-scrolling:touch}
.mast .mnav::-webkit-scrollbar{display:none}
.mast .mnav a{flex:none;white-space:nowrap;padding:8px 11px;border-radius:8px;font-weight:600;font-size:15px;color:var(--ink);text-decoration:none;margin:0;border:0}
.mast .mnav a:hover,.mast .mnav a:focus-visible{background:var(--soft);color:var(--red)}
.mast .mnav a[aria-current]{color:var(--red)}
.mast .pill{display:inline-block;background:var(--red);color:#fff;border-radius:999px;padding:8px 14px;font-weight:700;font-size:14.5px;text-decoration:none;white-space:nowrap}
.mast .pill:hover{filter:brightness(1.1)}
.mast .mact .acct{display:inline-block;border:1px solid var(--ln);border-radius:999px;padding:7px 14px;color:var(--ink);font-weight:600;font-size:14.5px;text-decoration:none;white-space:nowrap;margin:0}
@media(max-width:600px){.mast .mnav{-webkit-mask-image:linear-gradient(90deg,#000 88%,transparent);mask-image:linear-gradient(90deg,#000 88%,transparent)}}
@media(max-width:600px){.mast .logo span{display:none}.mast .mnav a{padding:7px 9px;font-size:14.5px}}
.mast .mnav{grid-column:1/-1;grid-row:2;justify-content:flex-start;border-top:1px solid var(--ln);padding-top:4px}
.mast .sx{display:none}
@media(max-width:600px){.mast .lx{display:none}.mast .sx{display:inline}}
.mnav a.simb{background:#d40000;color:#fff;font-weight:700;display:inline-flex;align-items:center;gap:6px;animation:simp 2.4s ease-in-out infinite}.mnav a.simb:hover,.mnav a.simb:focus-visible{background:#ff1a1a;color:#fff;animation:none;box-shadow:0 0 0 3px rgba(212,0,0,.25)}.mnav a.simb .sw{display:inline-block;animation:simw 3s ease-in-out infinite}@keyframes simp{0%,100%{box-shadow:0 0 0 0 rgba(212,0,0,.45)}50%{box-shadow:0 0 0 6px rgba(212,0,0,0)}}@keyframes simw{0%,70%,100%{transform:rotate(0)}80%{transform:rotate(-25deg)}90%{transform:rotate(25deg)}}@media (prefers-reduced-motion:reduce){.mnav a.simb,.mnav a.simb .sw{animation:none}}
'''
NAV = ('<header class="mast"><div class="wrap"><a class="logo" href="/"><img src="/img/ptp24-logo.png" alt="ПТП 24" width="114" height="40"></a>'
       '<div class="mact"><a class="pill" href="/#pishete">Пишете ни</a></div>'
       '<nav class="mnav" aria-label="Разделите на сайта"><a href="/#emisia">Новини</a><a href="/#sadebna"><span class="lx">Съдебна хроника</span><span class="sx">Дела</span></a><a href="/karta">Карта<span class="lx"> и статистика</span></a><a class="simb" href="/simulator" title="Можете ли да спрете навреме? Тренажорен симулатор на ПТП 24"><span class="sw" aria-hidden="true">🛞</span><span class="lx">Симулатор на ПТП</span><span class="sx">Симулатор</span></a><a href="/#eksperti"><span class="lx">Експертите разясняват</span><span class="sx">Експерти</span></a><a href="/arhiv">Архив</a></nav></div></header>')
FOOT = ('<footer><div class="wrap"><b>ПТП 24</b> · ptp24.eu · пътни новини от цяла България<br>'
        '<a href="/za-nas">За нас</a> · <a href="/avtor/vladislav-samohodov">Автор</a> · <a href="/pravila">Общи условия</a> · <a href="/poveritelnost">Поверителност</a> · '
        '<a href="/arhiv">Архив</a> · <a href="/rss.xml">RSS</a> · <a href="mailto:redakcia@ptp24.eu">redakcia@ptp24.eu</a><br>'
        '<a href="/patna-obstanovka">Пътна обстановка сега</a> · <a href="/karta">Карта на ПТП</a> · <a href="/simulator">Симулатор на ПТП „Спри навреме!“</a></div></footer>')

def cur_nav(path):
    return NAV.replace('<a href="' + path + '">', '<a href="' + path + '" aria-current="page">')

ROBOTS = '<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1">'


def og_img(pid):
    """(адрес, ширина, височина) на снимката за Google – 16:9, ако я има; иначе вариантът 1200x630."""
    if not pid: return f'{SITE}/og.png', 1200, 630
    if os.path.exists(os.path.join(ROOT, 'img', 'ilu', pid + '-g.jpg')): return f'{SITE}/img/ilu/{pid}-g.jpg', 1200, 675
    return f'{SITE}/img/ilu/{pid}.jpg', 1200, 630

def page(title, desc, path, body, jsonld=None, extra_head='', nav=None, robots='', og=None):
    ld = f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ''
    return (f'<!DOCTYPE html>\n<html lang="bg"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(title)}</title><meta name="description" content="{e(desc[:300])}"><link rel="canonical" href="{SITE}{path}">'
            f'<meta property="og:type" content="article"><meta property="og:site_name" content="ПТП 24"><meta property="og:title" content="{e(title)}">'
            f'<meta property="og:description" content="{e(desc[:300])}"><meta property="og:url" content="{SITE}{path}">'
            f'<meta property="og:image" content="{og or SITE + "/og.png"}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="{675 if og and og.endswith("-g.jpg") else 630}">'
            f'<meta name="twitter:image" content="{og or SITE + "/og.png"}"><meta property="og:locale" content="bg_BG"><meta name="twitter:card" content="summary_large_image">'
            f'<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="alternate" type="application/rss+xml" title="ПТП 24" href="/rss.xml">'
            f'{FONTS}<link rel="apple-touch-icon" href="/apple-touch-icon.png"><link rel="stylesheet" href="/p.css?v=5">{robots or ROBOTS}{extra_head}{ld}</head><body>{nav or cur_nav(path)}<main class="wrap">{body}</main>{FOOT}{CFB}</body></html>\n')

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
    items = [i for i in by.values() if i.get('region') in PSLUG_X and re.fullmatch(r'20\d\d-\d\d-\d\d', i.get('date', ''))]
    return sorted(items, key=lambda i: (i['date'], i.get('time', '')), reverse=True)

def iso_bg(i):
    """Дата и час на новината по ISO 8601 с българското отместване за деня (+02:00 зимно, +03:00 лятно)."""
    try:
        d = dt.datetime.strptime(i['date'] + ' ' + (i.get('time') or '12:00'), '%Y-%m-%d %H:%M').replace(tzinfo=TZ)
        return d.isoformat()
    except Exception:
        return i['date'] + 'T12:00:00+02:00'

YT = 'https://www.youtube.com/@ptp24eu'   # канал „ПТП 24“
AVTOR_PATH = '/avtor/vladislav-samohodov'
AVTOR = {'@type': 'Person', '@id': SITE + AVTOR_PATH + '#person', 'name': 'инж. Владислав Самоходов',
         'jobTitle': 'вещо лице по автотехнически експертизи', 'url': SITE + AVTOR_PATH,
         'knowsAbout': ['автотехническа експертиза', 'механизъм на ПТП', 'реконструкция на ПТП', 'пътна безопасност'],
         'alumniOf': {'@type': 'CollegeOrUniversity', 'name': 'Технически университет – София, филиал Пловдив'},
         'hasCredential': {'@type': 'EducationalOccupationalCredential', 'credentialCategory': 'degree',
                           'name': 'Транспортна техника и технологии', 'recognizedBy': {'@type': 'CollegeOrUniversity', 'name': 'Технически университет – София'}}}
ORG = {'@type': 'NewsMediaOrganization', '@id': SITE + '/#org', 'name': 'ПТП 24', 'url': SITE + '/',
       'logo': {'@type': 'ImageObject', 'url': f'{SITE}/logo.png', 'width': 720, 'height': 720}, 'sameAs': [FB, YT],
       'publishingPrinciples': SITE + '/za-nas#politika', 'correctionsPolicy': SITE + '/za-nas#korekcii', 'ethicsPolicy': SITE + '/za-nas#politika'}

def avtor_page():
    mn = ''.join(f'<li><a href="{e(pth)}">{e(t)}</a> <span style="color:var(--mut)">· мнение, {e(date_bg(w[:10]))}</span></li>' for pth, w, t in MNENIA if pth not in MNENIA_ANON)
    body = (f'<div class="crumb"><a href="/">Начало</a> › <a href="/#eksperti">Експертите разясняват</a> › Автор</div>'
            '<h1>инж. Владислав Самоходов</h1>'
            '<p class="lead"><b>Вещо лице по автотехнически експертизи от 2010 г.</b> Изготвя съдебни автотехнически експертизи '
            'за съдилищата и за органите на досъдебното производство в цялата страна – механизъм на ПТП, скорости, техническа възможност '
            'за предотвратяване на произшествието, щети по МПС и пазарна стойност на МПС.</p>'
            '<h2>Образование и квалификация</h2><ul class="list">'
            '<li>Технически университет – София, филиал Пловдив – специалност „Транспортна техника и технологии“</li>'
            '<li>Вещо лице по автотехнически експертизи от 2010 г.</li>'
            '<li>Вписан в списъците на вещите лица към Окръжен съд – Пловдив, Окръжен съд – Пазарджик, Окръжен съд – Смолян, '
            'Окръжен съд – Стара Загора, Окръжен съд – Хасково, Софийски окръжен съд и Софийски градски съд</li></ul>'
            '<h2>В ПТП 24</h2><p>Автор е на мненията и анализите в рубриката „Експертите разясняват“ и на видео наръчниците на ПТП 24 '
            '– как се прави оглед на ПТП, опасна зона за спиране, оглед на гуми.</p>'
            f'<ul class="list">{mn}<li><a href="/#video">Видео наръчници на ПТП 24</a></li><li><a href="{YT}" target="_blank" rel="noopener">Канал „ПТП 24“ в YouTube</a></li></ul>'
            '<h2>Принципи</h2><p>Автотехническата експертиза следва да е обективна и независима – да почива единствено на материалите по делото '
            'и на техническите методики, без да се влияе от външен натиск, политически, медийни или материални интереси.</p>'
            '<p>Мненията на автора в ПТП 24 са лични, не са експертиза по конкретно дело и не съдържат изводи за вина.</p>'
            '<p>Връзка: <a href="mailto:redakcia@ptp24.eu">redakcia@ptp24.eu</a> · <a href="/#pishete">Пишете ни</a></p>')
    ld = {'@context': 'https://schema.org', '@type': 'ProfilePage', 'url': SITE + AVTOR_PATH, 'name': 'инж. Владислав Самоходов – автор в ПТП 24',
          'inLanguage': 'bg', 'mainEntity': dict(AVTOR, worksFor={'@id': SITE + '/#org'}), 'isPartOf': {'@type': 'WebSite', 'url': SITE + '/', 'name': 'ПТП 24'}}
    return page('инж. Владислав Самоходов – вещо лице по автотехнически експертизи | ПТП 24',
                'инж. Владислав Самоходов – вещо лице по автотехнически експертизи от 2010 г., ТУ – София, филиал Пловдив. Автор на мненията, анализите и видео наръчниците в ПТП 24.',
                AVTOR_PATH, body, ld)

MNENIA_ANON = {'/mnenie/edinstvoto-na-veshtite-lica-dava-rezultat'}   # мнения „на нашия експерт“ – без името на автора (не се показват в страницата на автора)
MNENIA = [('/mnenie/edinstvoto-na-veshtite-lica-dava-rezultat', '2026-12-15T12:00:00+02:00', 'Единството на вещите лица автоексперти в България дава резултат: държавата предприема мерки за тяхната работа, очаква се и да започне да ги защитава'),
          ('/mnenie/nezavisimostta-na-veshtoto-lice', '2026-12-10T23:00:00+02:00', 'Независимостта на вещото лице – химера в България?')]

def news_sitemap(items, changed):
    """news-sitemap.xml за Google News – само новините от последните 2 дни (до 1000), по правилата на Google."""
    lim = dt.datetime.now(TZ) - dt.timedelta(days=2)
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">']
    for path, when, title in MNENIA:   # мнения (статични страници) – първите 2 дни след публикуването
        pub = dt.datetime.fromisoformat(when)
        if pub >= lim:
            sm.append(f' <url><loc>{SITE}{path}</loc><news:news><news:publication><news:name>ПТП 24</news:name>'
                      f'<news:language>bg</news:language></news:publication><news:publication_date>{pub.isoformat()}</news:publication_date>'
                      f'<news:title>{e(title)}</news:title></news:news></url>')
    for i in items:
        try:
            pub = dt.datetime.fromisoformat(iso_bg(i))   # датата на събитието, не на добавянето (архивът се попълва и със стари новини)
        except Exception:
            continue
        if pub < lim:
            continue
        sm.append(f' <url><loc>{SITE}/n/{e(i["id"])}</loc><news:news><news:publication><news:name>ПТП 24</news:name>'
                  f'<news:language>bg</news:language></news:publication><news:publication_date>{pub.isoformat()}</news:publication_date>'
                  f'<news:title>{e(i["title"])}</news:title></news:news></url>')
        if len(sm) > 1001:
            break
    write('news-sitemap.xml', '\n'.join(sm + ['</urlset>']) + '\n', changed)

CI = {'ПТП': '<img class="ci" src="/img/ptp24-ptp.png" alt="" width="30" height="34">', 'Пътна обстановка': '<img class="ci" src="/img/ptp24-ptp.png" alt="" width="30" height="34">', 'Съдебна хроника': '<img class="ci" src="/img/ptp24-sad.png" alt="" width="30" height="34">'}

LIPSI = re.compile(r'(?:^|(?<=[.!?…»“"]\s))[^.!?]*?(?:В наличните данни (?:не се съдържа|няма|не е посочен)|[Нн]яма сведения за|[Нн]е се съдържа информация за)[^.!?]*[.!?]\s*')

def bez_lipsi(t):
    """Маха изреченията за липсващи данни и координатите (решение на редакцията 30.12.2026)."""
    t = re.sub(r'\s*(?:Отбелязани|Посочени) са координати:?\s*\d+[.,]\d+\s*,\s*\d+[.,]\d+\s*\.?', ' ', str(t or ''))
    return re.sub(r'\s{2,}', ' ', LIPSI.sub('', t)).strip()

def geo_map(i):
    """Мини карта на участъка по данни на АПИ (OpenStreetMap) – за новините от АПИ и „Както ПТП 24 първи съобщи…“."""
    g = i.get('geo') or {}
    if not (g.get('l') or g.get('p')): return ''
    G = json.dumps({'l': g.get('l') or [], 'p': g.get('p')}, separators=(',', ':'))
    return ('<figure class="gmap"><div id="gm" role="img" aria-label="Карта на участъка" style="height:340px;border-radius:12px;border:1px solid #e3e5e8;position:relative;z-index:0"></div>'
            '<figcaption style="font-size:13px;color:#5f6368;margin-top:6px">Участъкът по данни на АПИ (червено) и мястото на ПТП · карта © OpenStreetMap · '
            '<a href="/karta#sega">цялата пътна обстановка сега →</a></figcaption></figure>'
            '<link rel="stylesheet" href="/lib/leaflet/leaflet.css"><script src="/lib/leaflet/leaflet.js"></script>'
            '<script>(()=>{try{const G=' + G + ',m=L.map("gm",{scrollWheelZoom:false});'
            'L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:18,attribution:"&copy; OpenStreetMap"}).addTo(m);const b=[];'
            'G.l.forEach(l=>{L.polyline(l,{color:"#d00",weight:5,opacity:.85}).addTo(m);b.push(...l)});'
            'if(G.p){L.circleMarker(G.p,{radius:8,color:"#fff",weight:2,fillColor:"#d00",fillOpacity:1}).addTo(m);b.push(G.p)}'
            'if(b.length>1)m.fitBounds(b,{padding:[30,30],maxZoom:15});else m.setView(b[0],14)}catch(e){}})()</script>')

def news_page(i):
    sl = PSLUG_X[i['region']]; m = i['date'][:7]
    pid = i.get('img') if ilu.live(i.get('img')) else ilu.pick(i)   # махната снимка → нова от запаса
    body = (f'<div class="crumb"><a href="/">Начало</a> › <a href="/oblast/{sl}">{e(i["region"])}</a> › <a href="/mesec/{m}">{e(mes_bg(m))}</a></div>'
            f'<article><div class="kick" style="margin-top:14px">{CI.get(i["type"], "")}<span class="tag{"" if i["type"] == "ПТП" else " g"}">{e(i["type"])}</span>'
            f'<span>{e(i["region"])} · {e(date_bg(i["date"]))} {e(i.get("time", ""))}</span>{toll(i)}</div>'
            f'<h1>{e(i["title"])}</h1>' + (f'<p class="kick">{e(i["place"])}</p>' if i.get('place') else '') +
            (f'<figure class="ilu"><img src="{ilu.src(pid)}" alt="Илюстрация: {e(i["title"])}" width="1200" height="800" loading="eager"><figcaption>{ilu.credit_html(pid)}</figcaption></figure>' if pid else '') +
            (''.join(f'<p>{e(x)}</p>' for x in (bez_lipsi(y) for y in re.split(r'\n\s*\n', i['text'])) if x.strip()) if i.get('text') else f'<p class="lead">{e(bez_lipsi(i["summary"]))}</p>') +
            geo_map(i) +
            (f'<div class="box"><b>Етап на делото</b>{e(i["case"])}</div>' if i.get('case') else '') +
            '<h2>Коментари</h2>' + f'<div id="kl" data-id="{e(i["id"])}"></div>' +
            ('<div class="ochev"><b>Търсят се очевидци</b><p>Ако сте очевидец на това ПТП или разполагате със снимки, видеозапис или други данни за него, пишете на ПТП 24. Изпратените материали могат да бъдат публикувани след преценка и обработка от редакцията (например заличаване на лица и регистрационни номера).</p><a class="pill" href="/#pishete">Пишете ни</a></div>' if i.get('type') == 'ПТП' else '') +
            (f'<div class="kom"><b><img class="ci" src="/img/ptp24-eksperti.png" alt="" width="33" height="34">Експертът обяснява</b><p>{e(i["expert"])}</p></div>' if i.get('expert') and (int(i.get('killed') or 0) > 0 or int(i.get('injured') or 0) >= 3) else '') +
            f'<p><a class="btn" href="/#{e(i["id"])}">Коментирайте или изпратете становище →</a></p>'
            f'<p class="crumb">Още новини: <a href="/oblast/{sl}">{e(i["region"])}</a> · <a href="/mesec/{m}">{e(mes_bg(m))}</a></p>' +
            f'<p class="fbf"><a href="{FB}" target="_blank" rel="noopener">👍 Следвайте ПТП 24 във Facebook – горещите новини първи</a></p>' +
            ('<p class="etk">' + ' '.join(f'<a href="/?q={urllib.parse.quote(q)}">{e(w)}</a>' for w, q in kw.tags(i)) + '</p>') +
            (f'<p class="izt">По информация на: ' + ', '.join(f'<a href="{e(s["url"])}" rel="nofollow noopener" target="_blank">{e(s["name"])}</a>' for s in i.get('sources', [])[:6]) + '</p>' if i.get('sources') else '') +
            '</article><script>(()=>{const L=document.getElementById("kl");if(!L)return;const es=s=>String(s??"").replace(/[&<>"\']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",\'"\':"&quot;","\'":"&#39;"}[c]));const dt=d=>{try{return new Date(d).toLocaleString("bg-BG",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})}catch(x){return ""}};fetch("/api/komentari?id="+encodeURIComponent(L.dataset.id)).then(r=>r.json()).then(l=>{if(!Array.isArray(l)||!l.length)return;L.innerHTML=l.map(c=>\'<div class="kom"><b>\'+es(c.n)+\'</b>\'+\' <span style="color:var(--mut);font-size:13px">\'+dt(c.d)+\'</span><p>\'+es(c.t).replace(/\\n/g,"<br>")+\'</p></div>\').join("")}).catch(()=>{})})()</script><style>.ilu{margin:16px 0}.ilu img{width:100%;height:auto;border-radius:12px;display:block;aspect-ratio:3/2;object-fit:cover}.ilu figcaption{font-size:9px;line-height:1.2;color:#c3c7cb;margin-top:2px}.ilu figcaption a{color:inherit;text-decoration:none}'
            '.fbf a{display:inline-block;background:#1877f2;color:#fff;padding:9px 16px;border-radius:999px;font-weight:600;text-decoration:none;margin-top:6px}.etk{margin-top:18px}.etk a{display:inline-block;font-size:12px;color:#5f6368;border:1px solid #e3e5e8;border-radius:999px;padding:3px 10px;margin:0 6px 6px 0;text-decoration:none}.izt{font-size:11px;color:#d3d6da;margin-top:28px}.izt a{color:#d3d6da;text-decoration:none}</style>')
    ld = {'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': i['title'][:110], 'description': i['summary'][:300],
          'datePublished': iso_bg(i), 'dateModified': (i.get('added') or iso_bg(i)),
          'mainEntityOfPage': f'{SITE}/n/{i["id"]}', 'image': [dict(zip(('@type', 'url', 'width', 'height'), ('ImageObject',) + og_img(pid)))], 'inLanguage': 'bg',
          'keywords': ', '.join(kw.words(i)),
          'contentLocation': {'@type': 'Place', 'name': (i.get('place') or i['region']) + ('' if i['region'] == 'Чужбина' else ', България')},
          'author': {'@type': 'Organization', 'name': 'Редакция ПТП 24', 'url': SITE + '/za-nas'},
          'publisher': ORG}
    return page(f'{i["title"]} – ПТП 24', i['summary'], f'/n/{i["id"]}', body, ld, extra_head=f'<meta name="keywords" content="{e(", ".join(kw.words(i)))}">', og=og_img(pid)[0])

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
        if i['region'] not in PSLUG: continue   # „Чужбина“ не влиза в картата
        a = agg.setdefault(i['date'][:7], {}).setdefault(i['region'], [0, 0, 0])
        a[0] += 1
        if i['type'] == 'ПТП': a[1] += int(i.get('killed') or 0); a[2] += int(i.get('injured') or 0)
    geo = {r: [GEO[r][0], GEO[r][1], PSLUG[r]] for r in PSLUG}
    opts = ''.join(f'<option value="{m}">{e(mes_bg(m))}</option>' for m in months)
    years = sorted({m[:4] for m in months}, reverse=True)
    yopts = ''.join(f'<option value="y{y}">цялата {y} г.</option>' for y in years)
    head = ('<link rel="stylesheet" href="/lib/leaflet/leaflet.css">'
            '<style>#map{position:relative;z-index:0;isolation:isolate;height:min(70vh,620px);border-radius:12px;border:1px solid var(--ln);margin:12px 0}.ctl{display:flex;gap:12px;align-items:center;flex-wrap:wrap}'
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

# ---------- Архив: търсене с падащи менюта и календар + официална статистика (МВР и НСИ) ----------
# ---------- Карта на ПТП по отворените данни на МВР (novini/mvr/*.json, scripts/mvr.py) ----------
KARTA_CSS = '''<link rel="stylesheet" href="/lib/leaflet/leaflet.css"><link rel="stylesheet" href="/lib/markercluster/MarkerCluster.css"><link rel="stylesheet" href="/lib/markercluster/MarkerCluster.Default.css"><style>
.kpop .kw{margin-top:4px;padding-top:4px;border-top:1px solid #e5e7eb;color:#334155}
#kmap{position:relative;z-index:0;isolation:isolate;height:min(72vh,680px);border-radius:14px;border:1px solid var(--ln);margin:12px 0;background:light-dark(#e9ebed,#1b1e22)}
#kmap .leaflet-control-zoom a,#kmap .khome a{width:44px;height:44px;line-height:44px;font-size:26px}#kmap .khome a{display:block;text-align:center;background:#fff;color:#111;text-decoration:none;font-size:13px;line-height:1.1;font-weight:700;padding-top:6px;box-sizing:border-box}
#kmap .khome a:hover{background:#f4f4f4}#kmap .kfsc a{display:block;width:52px;height:44px;text-align:center;background:#fff;color:#111;text-decoration:none;font-size:13px;line-height:1.1;font-weight:700;padding-top:6px;box-sizing:border-box}#kmap .kfsc a:hover{background:#f4f4f4}#kmap.kfs{position:fixed!important;inset:0;width:100vw;height:100vh;height:100dvh;margin:0;border:0;border-radius:0;z-index:2000}html.kfsb,html.kfsb body{overflow:hidden;overscroll-behavior:none}.kfsx{display:none;position:absolute;top:calc(10px + env(safe-area-inset-top,0px));left:50%;transform:translateX(-50%);z-index:1001;font:inherit;font-size:16px;font-weight:700;padding:10px 18px;border-radius:999px;border:0;background:#111;color:#fff;box-shadow:0 2px 8px rgba(0,0,0,.35);cursor:pointer}#kmap.kfs .kfsx{display:block}#kmap.kfs .khint{display:none}#kmap.kfs .leaflet-top{top:env(safe-area-inset-top,0px)}#kmap.kfs .leaflet-bottom{bottom:env(safe-area-inset-bottom,0px)}#kmap.kfs .leaflet-left{left:env(safe-area-inset-left,0px)}#kmap.kfs .leaflet-right{right:env(safe-area-inset-right,0px)}.khint{position:absolute;left:50%;bottom:14px;transform:translateX(-50%);z-index:800;background:rgba(17,17,17,.78);color:#fff;font-size:13px;padding:6px 12px;border-radius:999px;pointer-events:none;transition:opacity .3s}
.kctl{display:flex;gap:10px;align-items:end;flex-wrap:wrap;margin:14px 0 6px}.kctl label{display:grid;gap:4px;font-size:13px;color:var(--mut)}
.kctl select,.kctl input[type=datetime-local],.ctl input[type=datetime-local]{font:inherit;font-size:15px;padding:8px 10px;border-radius:8px;border:1px solid var(--ln);background:var(--bg);color:var(--ink)}
.kctl .kcus{display:flex;gap:10px;align-items:end;flex-wrap:wrap}.kctl .kcus[hidden],.ctl [hidden]{display:none}
.kctl .chk{display:flex;gap:6px;align-items:center;font-size:15px;color:var(--ink);padding-bottom:8px}
.klg{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:6px;margin:8px 0}.klg button{font:inherit;font-size:14px;display:flex;gap:8px;align-items:center;border:1px solid var(--ln);background:var(--bg);color:var(--ink);border-radius:10px;padding:8px 10px;min-height:42px;cursor:pointer;text-align:left;width:100%}.klg button span:not(.ai){flex:1;line-height:1.25}.klg button:hover{border-color:#9aa0a6}
.klg button[aria-pressed=false]{opacity:.45;background:transparent}.klg button[aria-pressed=false] i,.klg button[aria-pressed=false] .ai{filter:grayscale(1)}.klg i{width:12px;height:12px;border-radius:50%;display:inline-block;border:1.5px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.25)}
.klg em{font-style:normal;font-weight:700;font-size:13px;color:var(--ink);background:#f1f3f5;border-radius:999px;padding:1px 8px;margin-left:auto}
.kst{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0}@media(max-width:700px){.kst{grid-template-columns:repeat(2,1fr)}}
.kst div{border:1px solid var(--ln);border-radius:12px;padding:12px 14px;background:var(--soft)}.kst b{display:block;font-size:28px;line-height:1.1}.kst span{font-size:13px;color:var(--mut)}
.kst .d b{color:#6d3b1f}.kst .i b{color:var(--red)}
.kgr{display:grid;grid-template-columns:1fr 1fr;gap:18px}@media(max-width:860px){.kgr{grid-template-columns:1fr}}
.kgr h3{font-size:17px;margin:14px 0 8px}
.ktabs{display:flex;gap:6px;flex-wrap:wrap;margin:4px 0 8px}.ktabs a{padding:8px 14px;border:1px solid var(--ln);border-radius:999px;text-decoration:none;color:var(--ink);font-weight:600;font-size:14.5px}.ktabs a:hover{background:var(--soft)}
#statistika{scroll-margin-top:120px;margin-top:30px;border-top:3px solid var(--ink);padding-top:6px}.bar{display:grid;grid-template-columns:minmax(120px,38%) 1fr auto;gap:8px;align-items:center;font-size:13.5px;margin:3px 0}
.bar s{display:block;height:10px;border-radius:5px;text-decoration:none}.bar u{text-decoration:none;color:var(--mut);font-variant-numeric:tabular-nums}
.hrs{display:grid;grid-template-columns:repeat(24,1fr);gap:2px;align-items:end;height:90px}.hrs s{display:block;background:var(--red);border-radius:2px 2px 0 0;text-decoration:none;min-height:1px}
.hrl{display:grid;grid-template-columns:repeat(24,1fr);font-size:10.5px;color:var(--mut);text-align:center}
.knote{font-size:13px;color:var(--mut);line-height:1.5}.kpop b{font-size:14px}.kpop{font-size:13px;line-height:1.45}
.klay{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:14px 0 4px}@media(max-width:700px){.klay{grid-template-columns:1fr}}
.klay label{display:flex;gap:12px;align-items:center;border:2px solid var(--ln);border-radius:14px;padding:10px 14px;cursor:pointer;background:var(--bg)}
.klay label:has(input:checked){border-color:var(--ink);background:var(--soft)}.klay input{width:22px;height:22px;accent-color:#111;flex:none;margin:0}
.klay b{display:block;font-size:16px}.klay small{display:block;font-size:13px;color:var(--mut);line-height:1.35}
.klay .ld{width:34px;height:34px;flex:none;display:grid;place-items:center}
#kalg{border-left:0;padding-left:0}#kalg button{border-color:#cfe8d6}.kanote{margin:4px 0 0;font-size:13px;color:#1a7f37}
.kpl hr{border:0;border-top:1px solid #e3e6ea;margin:8px 0}
.leaflet-apiL-pane>svg{pointer-events:none}
.ksbar{margin:10px 0 2px}.ksbar button{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;width:100%;text-align:left;border:2px solid #1a7f37;border-radius:14px;padding:10px 14px;background:#f0fbf3;cursor:pointer;font:inherit;color:var(--ink)}.ksbar button b{font-size:16px}.ksbar small{flex-basis:100%;font-size:13px;color:var(--mut)}.ksbar button[aria-pressed=true]{background:#1a7f37;color:#fff}.ksbar button[aria-pressed=true] small{color:#e6f4ea}.ksbar button[aria-pressed=true] .kalive{background:#fff}.ksnote{color:#1a7f37}.kslist{display:inline-block;margin:6px 2px 0;font-size:14px;font-weight:600}.klc{background:#fff;border-radius:12px;box-shadow:0 1px 6px rgba(0,0,0,.25);padding:4px;display:flex;flex-direction:column;gap:2px;font:13px/1.2 system-ui}.klc label[hidden]{display:none}.klc label{display:flex;align-items:center;gap:7px;padding:6px 8px;border-radius:9px;cursor:pointer;color:#111}.klc label:has(input:checked){background:#f1f3f5}.klc input{width:18px;height:18px;margin:0;accent-color:#111;flex:none}.klc i{font-style:normal;width:12px;text-align:center;flex:none}.klc i.c1{height:12px;border-radius:50%;background:#e10600;box-shadow:0 0 0 2px #fff,0 0 0 3px #e10600}.klc i.kalive{margin:0;width:10px;height:10px}.klc i.c3{font-size:14px}.klc span{font-weight:700}.klc small{display:block;font-weight:400;color:#57606a;font-size:11px}@media(max-width:600px){.klc{font-size:12px}.klc small{display:none}.klc label{padding:5px 6px}}.kwi{background:#fff;border-radius:13px;box-shadow:0 1px 4px rgba(0,0,0,.35);font:700 13px/26px system-ui;text-align:center;white-space:nowrap;color:#111}.kwi span{font-size:14px;margin-right:2px}.ksega #kctl,.ksega #klg,.ksega #kgm,.ksega #kanote,.ksega #kinfo,.ksega #kst,.ksega #kgr,.ksega #ksrc,.ksega #klay{display:none!important}.kwh{display:flex;gap:6px;overflow-x:auto;margin-top:6px}.kwh span{flex:none;min-width:58px;text-align:center;background:#f3f5f7;border-radius:8px;padding:4px 5px;font-size:12px;line-height:1.3}.kwh em{display:block;font-style:normal;font-weight:700}.kwh small{color:#57606a;font-size:11px}
.ktab[hidden]{display:none}#klay{display:none!important}.kmvrm .klc{display:none}#kmnote{color:var(--mut)}.ktab{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0 6px}.ktab button{display:flex;flex-wrap:wrap;align-items:center;gap:2px 8px;border:2px solid var(--ln);border-radius:14px;padding:10px 12px;min-height:56px;background:var(--bg);color:var(--ink);cursor:pointer;font:inherit;text-align:left}.ktab button b{font-size:16px}.ktab small{flex-basis:100%;font-size:12.5px;color:var(--mut)}.ktab #ksega[aria-selected=true]{border-color:#1a7f37;background:#1a7f37;color:#fff}.ktab #ksega[aria-selected=true] small{color:#e6f4ea}.ktab #ksega[aria-selected=true] .kalive{background:#fff}.ktab #kmvrb[aria-selected=true]{border-color:#111;background:#111;color:#fff}.ktab #kmvrb[aria-selected=true] small{color:#ddd}.kdot{width:10px;height:10px;border-radius:50%;background:#e10600;box-shadow:0 0 0 2px #fff}.kmvrm #kga,.kmvrm #kalg,.kmvrm #kainfo,.kmvrm #kanote{display:none!important}.kgrp{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.kall{margin-left:auto;display:flex;gap:4px}.kall button{font:600 12.5px system-ui;text-transform:none;letter-spacing:0;border:1px solid var(--ln);background:var(--bg);color:var(--ink);border-radius:999px;padding:5px 10px;min-height:32px;cursor:pointer}@media(max-width:600px){.ktab button{padding:8px 10px;min-height:52px}.ktab button b{font-size:14.5px}.ktab small{font-size:11.5px}.kctl{display:grid;grid-template-columns:1fr 1fr;gap:8px}.kctl select{width:100%}.kctl label{min-width:0}.kctl .chk,.kctl .kcus{grid-column:1/-1}.klg{grid-template-columns:1fr 1fr;gap:5px}.klg button{font-size:13px;padding:7px 8px;min-height:44px;gap:6px}.klg em{font-size:12px;padding:1px 6px}.kall button{min-height:36px;padding:6px 12px}}
.kgrp{font:700 12px/1 system-ui;text-transform:uppercase;letter-spacing:.06em;color:var(--mut);margin:12px 0 0}
.klg .ai{width:18px;height:18px;border:0;box-shadow:none;border-radius:0;display:inline-grid}
.kalive{display:inline-block;width:8px;height:8px;border-radius:50%;background:#1a7f37;margin-right:5px;vertical-align:1px;animation:kpl 2s infinite}@keyframes kpl{50%{opacity:.3}}
.aico{background:none;border:0}.aico svg{filter:drop-shadow(0 1px 2px rgba(0,0,0,.45));display:block}
.apop{font-size:13.5px;line-height:1.45;max-width:300px}.apop .h{display:flex;gap:8px;align-items:center;margin-bottom:4px}.apop .h b{font-size:15px}
.apop .r{display:inline-block;background:#f1f3f5;border:1px solid #dfe3e8;border-radius:6px;padding:0 6px;font-weight:700;font-size:13px;color:#111}
.apop .t{margin:6px 0;color:#1f2328}.apop .m{color:#57606a;font-size:12.5px}
</style>'''

KARTA_BODY = '''<h1 style="margin-top:18px">Карта и статистика на ПТП</h1>
<div class="ktabs" role="navigation" aria-label="Раздели на страницата"><a href="#karta">Карта на ПТП</a><a href="#statistika">Статистика по области</a></div>
<section id="karta"><span id="api"></span>
<p>Картата има два раздела: <b>актуалната пътна обстановка</b> в България по данни на АПИ – затворени участъци, обходи, ремонти, ограничения, срутища и неблагоприятни условия, обновявани на 15 минути, с времето сега и прогноза при натискане на място, и <b>ПТП по данни на МВР</b> – всички регистрирани произшествия от 2024 г. до днес по вид, място, загинали и ранени. Натиснете знак или точка за подробности; видовете се включват и изключват от легендата под картата.<span id="kapit" hidden></span></p><div class="ktab" id="ksbar" role="tablist" aria-label="Раздели на картата"><button type="button" role="tab" id="ksega" aria-selected="true"><span class="kalive"></span><b>Пътна обстановка сега</b><small>АПИ · данни</small></button><button type="button" role="tab" id="kmvrb" aria-selected="false"><span class="kdot"></span><b>ПТП – статистика</b><small>МВР · данни</small></button></div><p class="knote ksnote" id="ksnote">Текущите събития по пътищата по данни на АПИ. Натиснете знак за подробности или място на картата за времето там. <a href="/patna-obstanovka">Списък на затворените пътища и ремонтите →</a></p><p class="knote ksnote" id="kmnote" hidden>Регистрираните ПТП по данни на МВР – изберете период, област и вид път; натиснете точка за подробности.</p><div class="klay" id="klay" hidden role="group" aria-label="Слоеве на картата"><label><input type="checkbox" id="lmvr" checked><span class="ld"><svg width="30" height="30" viewBox="0 0 30 30"><circle cx="10" cy="12" r="5" fill="#e10600" stroke="#fff" stroke-width="1.5"/><circle cx="20" cy="9" r="4" fill="#1f6feb" stroke="#fff" stroke-width="1.5"/><circle cx="18" cy="21" r="6" fill="#6d3b1f" stroke="#fff" stroke-width="1.5"/></svg></span><span><b>ПТП – данни на МВР</b><small id="lmvrs">произшествията за избрания период</small></span></label><label><input type="checkbox" id="lapi" checked><span class="ld"><svg width="30" height="30" viewBox="0 0 30 30"><path d="M3 22 Q10 6 16 15 T28 8" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round"/><path d="M3 22 Q10 6 16 15 T28 8" fill="none" stroke="#111" stroke-width="4" stroke-linecap="round"/><path d="M3 22 Q10 6 16 15 T28 8" fill="none" stroke="#e10600" stroke-width="4" stroke-dasharray="5 5"/></svg></span><span><b>Сега на пътя – данни на АПИ</b><small id="lapis">зареждане…</small></span></label></div>
<div class="kctl" id="kctl">
 <label>Период (ПТП – МВР)<select id="kper"><option value="7">последните 7 дни</option><option value="30" selected>последните 30 дни</option><option value="90">последните 90 дни</option></select></label>
 <span class="kcus" id="kcus" hidden><label>от (дата и час)<input type="datetime-local" id="kfrom"></label><label>до (дата и час)<input type="datetime-local" id="kto"></label></span>
 <label>Област<select id="kreg"><option value="">цялата страна</option></select></label>
 <label>Път<select id="kroad"><option value="">всички</option><option value="1121">автомагистрала</option><option value="1122">път I клас</option><option value="1123">път II клас</option><option value="1124">път III клас</option><option value="out">извън населено място</option><option value="in">в населено място</option></select></label>
 <span class="chk"><input type="checkbox" id="ksev"><label for="ksev" style="display:inline;color:var(--ink);font-size:15px">само с пострадали</label></span>
</div>
<div id="kmap" role="region" aria-label="Карта на ПТП"></div>
<p class="kgrp" id="kgm" hidden><span>Видове ПТП · МВР</span><span class="kall" data-t="m"><button type="button" data-all="1">всички</button><button type="button" data-all="0">нито един</button></span></p><div class="klg" id="klg" role="group" aria-label="Видове ПТП"></div><p class="kgrp" id="kga" hidden><span id="kgat">Събития по пътищата · АПИ</span><span class="kall" data-t="a"><button type="button" data-all="1">всички</button><button type="button" data-all="0">нито един</button></span></p><p class="knote kanote" id="kanote" hidden>Периодът, областта и видът път се отнасят само за ПТП по данни на МВР. „Сега на пътя“ показва текущата обстановка по данни на АПИ, независимо от тях.</p><div class="klg" id="kalg" hidden role="group" aria-label="Видове събития по данни на АПИ"></div>
<p class="knote" id="kinfo">Зареждане на данните…</p><p class="knote" id="kainfo"></p>
<div class="kst" id="kst"></div>
<div class="kgr" id="kgr"><div><h3>По вид на ПТП (първите 12)</h3><div id="ktype"></div><h3>По вид път</h3><div id="kroadst"></div></div>
<div><h3>По час от денонощието</h3><div class="hrs" id="khrs"></div><div class="hrl">''' + ''.join(f'<span>{h if h % 3 == 0 else ""}</span>' for h in range(24)) + '''</div>
<h3>По ден от седмицата</h3><div id="kdow"></div><h3>Населени места с най-много ПТП</h3><div id="ktop"></div></div></div>
<p class="knote" id="ksrc"></p></section>
<script src="/lib/leaflet/leaflet.js"></script><script src="/lib/markercluster/leaflet.markercluster.js"></script>
<script>'''

KARTA_JS = r'''
const $=i=>document.getElementById(i),nf=n=>String(n).replace(/\B(?=(\d{3})+(?!\d))/g,' '),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const CATS={d:['загинали','#6d3b1f'],p:['пешеходец','#e10600'],v:['велосипедист','#ff8c00'],c:['сблъскване между МПС','#1f6feb'],s:['паркирано / спряно ППС','#4fb3d9'],
 o:['удар в препятствие','#8e44ad'],r:['преобръщане','#2e7d32'],t:['влак','#111111'],a:['животно / каруца','#9e9d24'],x:['друг вид','#8a8f98']};
const ON={};Object.keys(CATS).forEach(k=>ON[k]=true);
const DOW=['понеделник','вторник','сряда','четвъртък','петък','събота','неделя'],MON=['ян','фев','мар','апр','май','юни','юли','авг','сеп','окт','ное','дек'];
const E0=Date.UTC(2024,0,1),wall=m=>new Date(E0+m*6e4);
const pad=n=>String(n).padStart(2,'0'),fdt=m=>{const d=wall(m);return `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} ч.`};
const tc=s=>String(s||'').toLowerCase().replace(/(^|[\s.\-(])(\S)/g,(a,b,c)=>b+c.toUpperCase()).replace(/^(Гр|С|Кв|Ж\.к|Вз|Ман)\.\s*/,(a,b)=>b.toLowerCase()+'. ');
let META,ROWS=[],LOADED={};
const WX={};
async function loadYear(y){if(LOADED[y]||(META&&!META.years.includes(y)))return;LOADED[y]=1;const [d,w]=await Promise.all([fetch('/novini/mvr/'+y+'.json').then(r=>r.json()),fetch('/novini/mvr/vreme-'+y+'.json').then(r=>r.ok?r.json():{d:{}}).catch(()=>({d:{}}))]);Object.assign(WX,w.d||{});
 d.r.forEach(r=>ROWS.push({id:r[0],m:r[1],la:r[2]/1e5,lo:r[3]/1e5,t:r[4],d:r[5],i:r[6],n:r[7],out:r[8],road:r[9],spot:r[10],reg:d.s[r[11]],mun:d.s[r[12]],loc:d.s[r[13]],ap:r[14]||0}))}
const cat=r=>r.d>0?'d':(META.cat[r.t]||'x');
const BG=[[41.2,22.3],[44.25,28.65]],map=L.map('kmap',{preferCanvas:true,scrollWheelZoom:false,zoomControl:true}).fitBounds(BG);
const Home=L.Control.extend({options:{position:'topleft'},onAdd(){const d=L.DomUtil.create('div','leaflet-bar khome');d.innerHTML='<a href="#" role="button" title="Цяла България" aria-label="Цяла България">цяла<br>БГ</a>';L.DomEvent.disableClickPropagation(d);d.firstChild.onclick=e=>{e.preventDefault();map.closePopup();map.fitBounds(BG)};return d}});new Home().addTo(map);
let KFS=false,KPUSH=false;const FSB=L.Control.extend({options:{position:'topright'},onAdd(){const d=L.DomUtil.create('div','leaflet-bar kfsc');d.innerHTML='<a href="#" role="button" title="Цял екран" aria-label="Карта на цял екран">цял<br>екран</a>';L.DomEvent.disableClickPropagation(d);d.firstChild.onclick=e=>{e.preventDefault();kfs(!KFS)};return d}});const FSC=new FSB().addTo(map);
{const x=L.DomUtil.create('button','kfsx',map.getContainer());x.type='button';x.textContent='✕ Затвори';L.DomEvent.disableClickPropagation(x);x.onclick=()=>kfs(false)}
function kfs(on,pop){if(on===KFS)return;KFS=on;const c=map.getContainer(),a=FSC.getContainer().firstChild;c.classList.toggle('kfs',on);document.documentElement.classList.toggle('kfsb',on);a.innerHTML=on?'малък<br>екран':'цял<br>екран';a.title=on?'Затвори цял екран':'Цял екран';a.setAttribute('aria-label',a.title);if(on){map.scrollWheelZoom.enable();try{history.pushState({kfs:1},'',location.href);KPUSH=true}catch(e){}}else{map.scrollWheelZoom.disable();if(pop)KPUSH=false;else if(KPUSH){KPUSH=false;try{history.back()}catch(e){}}}[60,350,800].forEach(t=>setTimeout(()=>map.invalidateSize(),t))}
if(window.ResizeObserver)new ResizeObserver(()=>map.invalidateSize()).observe(map.getContainer());   // размерът на картата се следи винаги (цял екран, завъртане на телефона)
addEventListener('popstate',()=>{if(KFS)kfs(false,1)});addEventListener('keydown',e=>{if(e.key==='Escape'&&KFS)kfs(false)});
{const h=L.DomUtil.create('div','khint',map.getContainer());h.textContent='Натиснете картата, за да мащабирате с колелцето на мишката';h.style.opacity=0;let t;
 map.getContainer().addEventListener('wheel',()=>{if(map.scrollWheelZoom.enabled())return;h.style.opacity=1;clearTimeout(t);t=setTimeout(()=>h.style.opacity=0,1500)},{passive:true});
 map.on('click focus',()=>{map.scrollWheelZoom.enable();h.style.opacity=0});map.getContainer().addEventListener('mouseleave',()=>{if(!KFS)map.scrollWheelZoom.disable()})}
const OSM=L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:18,attribution:'&copy; OpenStreetMap · данни: МВР, АПИ'}).addTo(map);
const ESRI='https://server.arcgisonline.com/ArcGIS/rest/services/';
const SAT=L.layerGroup([L.tileLayer(ESRI+'World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:18,attribution:'Сателитно изображение &copy; Esri, Maxar, Earthstar Geographics · данни: МВР'}),
 L.tileLayer(ESRI+'Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}',{maxZoom:18}),L.tileLayer(ESRI+'Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',{maxZoom:18})]);
L.control.layers({'Карта':OSM,'Сателит с пътища':SAT},null,{position:'topright'}).addTo(map);
const TOUCH=matchMedia('(pointer:coarse)').matches,R=L.canvas({padding:.3,tolerance:TOUCH?14:7});   // по-голяма зона за натискане на точките
let MLV=[];
function kclick(e){const p0=map.latLngToContainerPoint(e.latlng),lim=(TOUCH?16:9)+e.target.options.radius,near=[];   // всички видими ПТП около мястото на натискане
 for(const m of MLV){if(!m._map)continue;const q=map.latLngToContainerPoint(m.getLatLng());const d=Math.hypot(q.x-p0.x,q.y-p0.y);if(d<=lim)near.push([d,m._r])}
 near.sort((a,b)=>a[0]-b[0]);const L1=near.map(x=>x[1]);if(!L1.length)L1.push(e.target._r);
 const html=L1.length===1?pop(L1[0]):`<div class="kpop"><b>${nf(L1.length)} ПТП на това място</b></div><div class="kpl">`+L1.slice(0,10).map(pop).join('<hr>')+(L1.length>10?`<p class="knote">… и още ${nf(L1.length-10)} – приближете картата.</p>`:'')+'</div>';
 L.popup({maxHeight:TOUCH?300:380,autoPanPadding:[20,20]}).setLatLng(e.target.getLatLng()).setContent(html).openOn(map)}
let lay=L.markerClusterGroup({chunkedLoading:true,maxClusterRadius:40,disableClusteringAtZoom:12,showCoverageOnHover:false,spiderfyOnMaxZoom:false}).addTo(map);
function pop(r){const sp=META.spot[r.spot],rd=META.road[r.road];
 return `<div class="kpop"><b>${esc(META.type[r.t]||'ПТП')}</b><br>${fdt(r.m)}<br>${esc(tc(r.loc))}${r.mun?', общ. '+esc(tc(r.mun)):''}, обл. ${esc(tc(r.reg))}<br>`+
 (r.d?`<b style="color:#6d3b1f">загинали: ${r.d}</b> `:'')+(r.i?`<b style="color:#e10600">ранени: ${r.i}</b> `:'')+(r.d||r.i?'<br>':'')+
 `участници: ${r.n||'–'} · ${r.out?'извън':'в'} населено място${rd?' · '+esc(rd):''}${sp?' · '+esc(sp):''}${r.ap?'<br><span style="color:#b45309">Мястото е приблизително – център на общината (координатите в данните на МВР са извън посочената област).</span>':''}${wx(r.id)}<br><span style="color:#8a8f98">Източник: МВР${WX[r.id]?'; време – Open-Meteo':''}</span></div>`}
const WCODE={0:'ясно',1:'предимно ясно',2:'разкъсана облачност',3:'облачно',45:'мъгла',48:'мъгла със скреж',51:'слаб ръмеж',53:'ръмеж',55:'силен ръмеж',56:'заледяващ ръмеж',57:'заледяващ ръмеж',61:'слаб дъжд',63:'дъжд',65:'силен дъжд',66:'леден дъжд',67:'силен леден дъжд',71:'слаб сняг',73:'сняг',75:'силен сняг',77:'снежни зърна',80:'слаби превалявания',81:'превалявания',82:'силни превалявания',85:'снеговалеж',86:'силен снеговалеж',95:'гръмотевична буря',96:'буря с градушка',99:'буря със силна градушка'};
function wx(id){const w=WX[id];if(!w)return'<div class="kw" style="color:#8a8f98;font-size:13px">Време: данните за това ПТП още се попълват (първо последните дни, после назад).</div>';const [t,p,s,c,v,g,d]=w,f=x=>String(x).replace('.',',');
 return `<div class="kw"><b>Пътна обстановка при ПТП</b> ≈ ${WCODE[c]||'—'}, ${f(t)} °C`+(p>0?`, валеж ${f(p)} mm/ч`:'')+(s>0?`, сняг ${f(s)} cm/ч`:'')+`, вятър ${v} km/h`+(g>v+15?` (пориви ${g} km/h)`:'')+`, ${d?'светла част на денонощието':'тъмна част на денонощието'}<br><span style="color:#8a8f98;font-size:12px">по метеорологичен модел за района</span></div>`}
const dtm=v=>{const m=/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(v||'');return m?(Date.UTC(+m[1],m[2]-1,+m[3],+m[4],+m[5])-E0)/6e4:null};
const mdt=m=>{const d=wall(m);return `${d.getUTCFullYear()}-${pad(d.getUTCMonth()+1)}-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`};
function kab(){let a=dtm($('kfrom').value),b=dtm($('kto').value);if(a==null)a=0;b=b==null?1e12:b+1;if(b<a)[a,b]=[b-1,a+1];return [a,b]}
function klbl(){const [a,b]=kab(),f=m=>{const d=wall(m);return `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`};return `${a?f(a):'началото'} – ${b<1e11?f(b-1):'днес'}`}
function filt(){const per=$('kper').value,reg=$('kreg').value,road=$('kroad').value,sev=$('ksev').checked;
 let a,b=1e12;if(per==='c'){[a,b]=kab()}else if(/^y/.test(per)){const y=+per.slice(1);a=(Date.UTC(y,0,1)-E0)/6e4;b=(Date.UTC(y+1,0,1)-E0)/6e4}else if(per==='all')a=0;else{const now=(Date.now()+2*36e5-E0)/6e4;a=now-(+per)*1440}
 return ROWS.filter(r=>r.m>=a&&r.m<b&&(!reg||r.reg===reg)&&(!road||(road==='out'?r.out:road==='in'?!r.out:String(r.road)===road))&&(!sev||r.d||r.i))}
function bars(el,arr,color){const mx=Math.max(1,...arr.map(x=>x[1]));el.innerHTML=arr.map(([l,v,c])=>`<div class="bar"><span>${l}</span><s style="width:${Math.max(1,v/mx*100)}%;background:${c||color}"></s><u>${nf(v)}</u></div>`).join('')||'<p class="knote">няма данни</p>'}
function draw(){const L0=filt(),cnt={};L0.forEach(r=>{const k=cat(r);cnt[k]=(cnt[k]||0)+1});
 $('klg').innerHTML=Object.entries(CATS).filter(([k])=>cnt[k]).sort((a,b)=>(cnt[b[0]]||0)-(cnt[a[0]]||0)).map(([k,[n,c]])=>`<button type="button" data-k="${k}" aria-pressed="${ON[k]}"><i style="background:${c}"></i><span>${n}</span><em>${nf(cnt[k]||0)}</em></button>`).join('')||'<span class="knote">Няма ПТП за избрания период.</span>';
 const vis=L0.filter(r=>ON[cat(r)]);lay.clearLayers();const pts=vis.filter(r=>r.la>40&&r.lo>21);
 const big=pts.length>120000,shown=big?pts.filter(r=>r.d||r.i):pts;
 const ML=[];shown.sort((x,y)=>(x.d?2:x.i?1:0)-(y.d?2:y.i?1:0)).forEach(r=>{const k=cat(r),c=CATS[k][1];
  const m=L.circleMarker([r.la,r.lo],{renderer:R,radius:r.d?7:r.i?5:4.5,color:r.d||r.i?'#fff':c,weight:r.d||r.i?1.5:.5,fillColor:c,fillOpacity:r.d?1:.85});m._r=r;ML.push(m.on('click',kclick))});lay.addLayers(ML);MLV=ML;
 const D=vis.reduce((s,r)=>s+r.d,0),I=vis.reduce((s,r)=>s+r.i,0),S=vis.filter(r=>r.d||r.i).length;
 $('lmvrs').textContent=`${nf(vis.length)} ПТП за избрания период · ${nf(D)} загинали, ${nf(I)} ранени`;$('kst').innerHTML=`<div><b>${nf(vis.length)}</b><span>ПТП</span></div><div><b>${nf(S)}</b><span>с пострадали (тежки)</span></div><div class="d"><b>${nf(D)}</b><span>загинали</span></div><div class="i"><b>${nf(I)}</b><span>ранени</span></div>`;
 $('kinfo').textContent=($('kper').value==='c'?`Период: ${klbl()} ч. `:'')+(big?`На картата са само ПТП с пострадали (${nf(shown.length)}) – за всички точки изберете по-кратък период или област. `:'')+(pts.length<vis.length?`${nf(vis.length-pts.length)} ПТП са без координати и са само в статистиката. `:'')+`Данните на МВР са обновени на ${META.updated.slice(8,10)}.${META.updated.slice(5,7)}.${META.updated.slice(0,4)} в ${META.updated.slice(11,16)} ч.`;
 const bt={};vis.forEach(r=>{const n=META.type[r.t]||'друг вид';bt[n]=bt[n]||[n,0,CATS[cat({d:0,t:r.t})][1]];bt[n][1]++});bars($('ktype'),Object.values(bt).sort((a,b)=>b[1]-a[1]).slice(0,12));
 const br={};vis.forEach(r=>{const n=r.road?META.road[r.road]||'друг':(r.out?'извън н.м., без вид път':'в населено място');br[n]=(br[n]||0)+1});bars($('kroadst'),Object.entries(br).sort((a,b)=>b[1]-a[1]).slice(0,8),'#1f6feb');
 const h=Array(24).fill(0);vis.forEach(r=>h[wall(r.m).getUTCHours()]++);const hm=Math.max(1,...h);$('khrs').innerHTML=h.map((v,i)=>`<s style="height:${v/hm*100}%" title="${pad(i)}:00 – ${nf(v)} ПТП"></s>`).join('');
 const w=Array(7).fill(0);vis.forEach(r=>w[(wall(r.m).getUTCDay()+6)%7]++);bars($('kdow'),DOW.map((n,i)=>[n,w[i]]),'#e10600');
 const tp={};vis.forEach(r=>{const n=tc(r.loc)+(r.reg&&tc(r.loc).toLowerCase().indexOf(r.reg.toLowerCase())<0?' ('+tc(r.reg)+')':'');tp[n]=(tp[n]||0)+1});bars($('ktop'),Object.entries(tp).sort((a,b)=>b[1]-a[1]).slice(0,10),'#8e44ad')}
$('klg').onclick=e=>{const b=e.target.closest('button');if(!b)return;ON[b.dataset.k]=!ON[b.dataset.k];draw()};
/* ---- Слой „Сега на пътя“ – АПИ (DATEX II, обновяване на 15 мин) ---- */
const ACAT={ptp:['ПТП','#e10600'],zatvoren:['затворен участък / обход','#b00020'],prechka:['срутище / препятствие','#8e44ad'],uslovia:['сняг, лед, мъгла','#1f6feb'],
 nastilka:['нарушена настилка / габарит','#8d6e63'],remont:['ремонт','#f26b00'],ogranichenie:['ограничение (вкл. обход за тежки МПС)','#e8a200'],sabitie:['събитие','#2e7d32']};
const AON={};Object.keys(ACAT).forEach(k=>AON[k]=true);
const AMAJOR={ptp:1,zatvoren:1,prechka:1},ATIER={ptp:0,zatvoren:8,prechka:8,uslovia:9};   // от кой мащаб се показва иконата (линиите – винаги)
function asvg(k,z){z=z||26;const c=ACAT[k][1],w='#fff';const S=b=>`<svg width="${z}" height="${z}" viewBox="0 0 26 26">${b}</svg>`;
 if(k==='ptp')return S(`<path d="M13 2 L25 23 H1 Z" fill="${c}" stroke="${w}" stroke-width="2" stroke-linejoin="round"/><rect x="11.8" y="9" width="2.4" height="7.5" rx="1" fill="${w}"/><circle cx="13" cy="19.6" r="1.5" fill="${w}"/>`);
 if(k==='zatvoren')return S(`<circle cx="13" cy="13" r="11.5" fill="${c}" stroke="${w}" stroke-width="2"/><rect x="6" y="10.8" width="14" height="4.4" rx="1" fill="${w}"/>`);
 if(k==='prechka')return S(`<path d="M13 2 L25 23 H1 Z" fill="${c}" stroke="${w}" stroke-width="2" stroke-linejoin="round"/><circle cx="9.5" cy="18.5" r="2.4" fill="${w}"/><circle cx="15.5" cy="18" r="2.9" fill="${w}"/><circle cx="12.6" cy="13.5" r="2" fill="${w}"/>`);
 if(k==='uslovia')return S(`<circle cx="13" cy="13" r="11.5" fill="${c}" stroke="${w}" stroke-width="2"/><g stroke="${w}" stroke-width="1.8" stroke-linecap="round"><path d="M13 6v14M6.9 9.5l12.2 7M6.9 16.5l12.2-7"/></g>`);
 if(k==='remont')return S(`<path d="M13 1.5 L24.5 13 L13 24.5 L1.5 13 Z" fill="${c}" stroke="${w}" stroke-width="2" stroke-linejoin="round"/><path d="M8 17h10M10 17l3-8 3 8" stroke="#111" stroke-width="1.8" fill="none" stroke-linejoin="round"/>`);
 if(k==='nastilka')return S(`<circle cx="13" cy="13" r="11.5" fill="${c}" stroke="${w}" stroke-width="2"/><path d="M5.5 15.5c2-3 3.5-3 5 0s3 3 5 0 3.5-3 5 0" stroke="${w}" stroke-width="2.2" fill="none" stroke-linecap="round"/>`);
 if(k==='sabitie')return S(`<circle cx="13" cy="13" r="11.5" fill="${c}" stroke="${w}" stroke-width="2"/><circle cx="13" cy="8" r="1.7" fill="${w}"/><rect x="11.6" y="11" width="2.8" height="8.5" rx="1" fill="${w}"/>`);
 return S(`<circle cx="13" cy="13" r="11.5" fill="${c}" stroke="${w}" stroke-width="2"/><rect x="11.8" y="6.5" width="2.4" height="8.5" rx="1" fill="#111"/><circle cx="13" cy="18.6" r="1.6" fill="#111"/>`)}
map.createPane('apiL').style.zIndex=450;const ASVG=L.svg({pane:'apiL',padding:.3});   // линиите на АПИ – SVG: празните места пропускат натискането към точките на МВР отдолу
let APID=null,ALAY=L.layerGroup().addTo(map),AICO={0:L.layerGroup(),8:L.layerGroup(),9:L.layerGroup(),10:L.layerGroup()};
const adt=s=>{if(!s)return '';const d=new Date(s);return isNaN(d)?'':d.toLocaleString('bg-BG',{timeZone:'Europe/Sofia',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}).replace(' г.,',' г.,')+' ч.'};
function apop(f){const c=ACAT[f.k]||ACAT.ogranichenie,txt=esc(f.x||f.c||'').replace(/\n/g,'<br>');
 return `<div class="apop"><div class="h">${asvg(f.k,22)}<b style="color:${c[1]}">${esc(c[0])}</b>${f.r?` <span class="r">${esc(f.r)}</span>`:''}</div>`+
 (txt?`<div class="t">${txt}</div>`:'')+(f.c&&f.x?`<div class="m">Причина: ${esc(f.c)}</div>`:'')+
 `<div class="m">${f.a?'От '+adt(f.a):''}${f.b?' до '+adt(f.b):(f.a?' – до отстраняване':'')}</div>`+
 `<div class="m">Обновено от АПИ: ${adt(f.u)||'—'}</div>`+((m=>m?`<div class="kwx" data-la="${m[0]}" data-lo="${m[1]}">Време сега: зареждане…</div>`:'')(amid(f)))+`<div class="m" style="color:#8a8f98">Източник: Агенция „Пътна инфраструктура“ – общественодостъпни данни (traffic.api.bg)</div></div>`}
function amid(f){if(f.p&&f.p.length)return f.p[0];let best=null,n=0;for(const l of f.l||[])if(l.length>n){n=l.length;best=l}return best?best[Math.floor(best.length/2)]:null}
function adraw(){ALAY.clearLayers();Object.values(AICO).forEach(g=>g.clearLayers());if(!APID)return;const cnt={};APID.f.forEach(f=>cnt[f.k]=(cnt[f.k]||0)+1);
 $('kalg').innerHTML=Object.entries(ACAT).filter(([k])=>cnt[k]).map(([k,[n]])=>`<button type="button" data-k="${k}" aria-pressed="${AON[k]}"><span class="ai">${asvg(k,18)}</span><span>${n}</span><em>${nf(cnt[k]||0)}</em></button>`).join('')||'<span class="knote">Няма активни събития.</span>';
 const on=$('lapi').checked,ord=['sabitie','ogranichenie','remont','nastilka','uslovia','prechka','zatvoren','ptp'];
 const L0=APID.f.filter(f=>AON[f.k]).sort((a,b)=>ord.indexOf(a.k)-ord.indexOf(b.k));
 for(const f of L0){const c=(ACAT[f.k]||ACAT.ogranichenie)[1],pp=apop(f),tip=`${ACAT[f.k][0]}${f.r?' · '+f.r:''}`,dash=f.k==='remont'?'7 6':f.k==='zatvoren'?'10 7':null;
  for(const l of f.l||[]){if(l.length<2)continue;
   ALAY.addLayer(L.polyline(l,{pane:'apiL',renderer:ASVG,color:'#fff',weight:f.k==='zatvoren'||f.k==='ptp'?9:7,opacity:.9,interactive:false}));
   if(f.k==='zatvoren')ALAY.addLayer(L.polyline(l,{pane:'apiL',renderer:ASVG,color:'#111',weight:5,opacity:1,interactive:false}));
   ALAY.addLayer(L.polyline(l,{pane:'apiL',renderer:ASVG,color:c,weight:f.k==='zatvoren'||f.k==='ptp'?5:4,opacity:1,dashArray:dash,lineCap:dash?'butt':'round'}).bindPopup(pp).bindTooltip(tip,{sticky:true}))}
  const m=amid(f);if(m){const mk=L.marker(m,{icon:L.divIcon({className:'aico',html:asvg(f.k,AMAJOR[f.k]?28:22),iconSize:AMAJOR[f.k]?[28,28]:[22,22]}),zIndexOffset:AMAJOR[f.k]?1000:0,keyboard:true,title:tip}).bindPopup(pp);
   AICO[ATIER[f.k]??10].addLayer(mk)}}
 azoom();const tot=APID.f.length;
 $('lapis').innerHTML=`<span class="kalive"></span>${nf(tot)} активни събития · обновено ${adt(APID.t)}`;$('kgat').textContent=`Събития по пътищата · АПИ · към ${adt(APID.t)}`;
 $('kainfo').innerHTML=on?`<b>Сега на пътя (АПИ):</b> ${nf(tot)} активни събития – ${Object.entries(ACAT).filter(([k])=>cnt[k]).map(([k,[n]])=>n+' '+nf(cnt[k])).join(', ')}. Данните са общественодостъпни – публикувани от Агенция „Пътна инфраструктура“ (АПИ) на traffic.api.bg. Обновени са от АПИ в ${adt(APID.t)} и се опресняват на 15 минути. Отсечките са по координатите на АПИ; при отдалечаване остават само линиите и иконите на ПТП – приближете картата, за да видите иконите на останалите събития.`:''}
function azoom(){const z=map.getZoom(),on=$('lapi').checked;for(const t in AICO){const v=on&&z>=+t,g=AICO[t];if(v&&!map.hasLayer(g))g.addTo(map);if(!v&&map.hasLayer(g))map.removeLayer(g)}}
map.on('zoomend',azoom);
async function aload(){try{const r=await fetch('/api/pat',{cache:'no-cache'});if(!r.ok)throw 0;let b=await r.arrayBuffer();if(new Uint8Array(b)[0]===31&&window.DecompressionStream)b=await new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();const d=JSON.parse(new TextDecoder().decode(b));if(!d||!d.t||!Array.isArray(d.f))throw 0;
 const first=!APID;APID=d;adraw()}catch(e){if(!APID){$('ksbar').hidden=true;$('ksnote').hidden=true;sega(false)}}}   // без данни от АПИ слоят не се показва
$('kalg').onclick=e=>{const b=e.target.closest('button');if(!b)return;AON[b.dataset.k]=!AON[b.dataset.k];adraw()};
function alay(){const on=$('lapi').checked;if(on){ALAY.addTo(map)}else{map.removeLayer(ALAY)}azoom();$('kalg').hidden=!on;$('kga').hidden=!on;$('kanote').hidden=true;if(APID)adraw();else $('kainfo').innerHTML=''}
function mlay(){const on=$('lmvr').checked;if(on)lay.addTo(map);else map.removeLayer(lay);$('klg').hidden=!on;$('kgm').hidden=!on;$('kctl').style.display=on?'':'none';$('kst').style.opacity=on?1:.45;$('kgr').style.opacity=on?1:.45}
$('lapi').onchange=alay;$('lmvr').onchange=mlay;
// ---- бутони за слоевете в самата карта: ПТП (МВР), Сега на пътя (АПИ), Време ----
const LC=L.control({position:'topright'});LC.onAdd=()=>{const d=L.DomUtil.create('div','klc');d.setAttribute('role','group');d.setAttribute('aria-label','Слоеве на картата');
 d.innerHTML='<label><input type="checkbox" id="cwx"><i class="c3">☁</i><span>Време<small>сега и прогноза</small></span></label>';
 L.DomEvent.disableClickPropagation(d);L.DomEvent.disableScrollPropagation(d);return d};LC.addTo(map);
$('cwx').onchange=()=>wlay($('cwx').checked);
// ---- слой „Време“: областните градове и основните проходи (Open-Meteo, по модел) ----
const WPTS=[['Благоевград',42.0209,23.0943],['Бургас',42.5048,27.4626],['Варна',43.2141,27.9147],['Велико Търново',43.0757,25.6172],['Видин',43.9962,22.8679],['Враца',43.2102,23.5529],
 ['Габрово',42.8742,25.3187],['Добрич',43.5726,27.8273],['Кърджали',41.6338,25.3777],['Кюстендил',42.2839,22.6911],['Ловеч',43.137,24.7142],['Монтана',43.4085,23.2257],['Пазарджик',42.1928,24.3336],
 ['Перник',42.6052,23.0378],['Плевен',43.417,24.6067],['Пловдив',42.1354,24.7453],['Разград',43.5333,26.5167],['Русе',43.8356,25.9657],['Силистра',44.1171,27.2606],['Сливен',42.6817,26.3229],
 ['Смолян',41.5774,24.7011],['София',42.6977,23.3219],['Стара Загора',42.4258,25.6345],['Търговище',43.2512,26.5722],['Хасково',41.9344,25.5554],['Шумен',43.2712,26.9361],['Ямбол',42.4842,26.5035],
 ['проход Шипка',42.7486,25.3214],['проход Петрохан',43.1108,23.1336],['проход Троян – Беклемето',42.7783,24.6117],['Кресненско дефиле',41.785,23.155]];
const WICO=c=>c<=1?'☀️':c===2?'⛅':c===3?'☁️':c<=48?'🌫️':c<=57?'🌦️':c<=67?'🌧️':c<=77?'❄️':c<=82?'🌧️':c<=86?'🌨️':'⛈️';
const WXL=L.layerGroup();let WXT=0;
async function wload(){if(Date.now()-WXT<20*6e4&&WXL.getLayers().length)return;
 try{const r=await fetch('https://api.open-meteo.com/v1/forecast?latitude='+WPTS.map(p=>p[1]).join(',')+'&longitude='+WPTS.map(p=>p[2]).join(',')+'&current=temperature_2m,weather_code&timezone=Europe%2FSofia');if(!r.ok)throw 0;
  let d=await r.json();if(!Array.isArray(d))d=[d];WXL.clearLayers();WXT=Date.now();
  d.forEach((w,i)=>{const p=WPTS[i],c=(w&&w.current)||{};if(c.temperature_2m==null)return;
   L.marker([p[1],p[2]],{icon:L.divIcon({className:'kwi',html:`<span>${WICO(c.weather_code)}</span>${Math.round(c.temperature_2m)}°`,iconSize:[54,26]}),keyboard:true,title:p[0]+' – времето сега'})
    .bindPopup(`<div class="apop"><b>${esc(p[0])}</b><div class="kwx" data-la="${p[1]}" data-lo="${p[2]}" data-full="1">зареждане…</div></div>`,{maxWidth:330}).addTo(WXL)})}catch(e){}}
function wlay(on){$('cwx').checked=on;if(on){WXL.addTo(map);wload()}else map.removeLayer(WXL)}
setInterval(()=>{if(map.hasLayer(WXL)&&document.visibilityState==='visible')wload()},20*6e4);
// ---- време сега (Open-Meteo, по модел) – в прозорчетата на АПИ и при натискане на празно място ----
const WXC={};
async function wxNow(la,lo){const k=(+la).toFixed(2)+','+(+lo).toFixed(2),c=WXC[k];if(c&&Date.now()-c.t<20*6e4)return c.d;
 const r=await fetch('https://api.open-meteo.com/v1/forecast?latitude='+(+la).toFixed(3)+'&longitude='+(+lo).toFixed(3)+'&current=temperature_2m,weather_code,wind_speed_10m,wind_gusts_10m,precipitation,snowfall,visibility&hourly=temperature_2m,weather_code,precipitation_probability&forecast_hours=8&timezone=Europe%2FSofia');
 if(!r.ok)throw 0;const d=await r.json();WXC[k]={t:Date.now(),d};return d}
function wxHtml(d,full){const c=d.current||{},f=x=>String(Math.round(x*10)/10).replace('.',','),v=c.visibility;
 let s=`<b>Време сега</b> ≈ ${WCODE[c.weather_code]||'—'}, ${f(c.temperature_2m)} °C`+(c.precipitation>0?`, валеж ${f(c.precipitation)} mm`:'')+(c.snowfall>0?`, сняг ${f(c.snowfall)} cm`:'')+`, вятър ${Math.round(c.wind_speed_10m)} km/h`+(c.wind_gusts_10m>c.wind_speed_10m+15?` (пориви ${Math.round(c.wind_gusts_10m)} km/h)`:'')+(v!=null&&v<5000?`, видимост ${v<1000?Math.round(v)+' m':f(v/1000)+' km'}`:'');
 if(full&&d.hourly&&d.hourly.time){const h=d.hourly,i0=Math.max(0,h.time.findIndex(t=>t>(c.time||'')));s+='<div class="kwh">'+h.time.map((t,i)=>[t,i]).slice(i0,i0+6).map(([t,i])=>`<span><em>${t.slice(11,16)}</em>${f(h.temperature_2m[i])}°<br><small>${WCODE[h.weather_code[i]]||''}${h.precipitation_probability[i]>=30?' · '+h.precipitation_probability[i]+'%':''}</small></span>`).join('')+'</div>'}
 return `<div class="kw">${s}<br><span style="color:#8a8f98;font-size:12px">Изчислено по метеорологичен модел (Open-Meteo) за района. Шофирайте внимателно – условията на пътя може да се различават.</span></div>`}
let WXT0=0,WXT1=0,WXD=0;map.on('dblclick',()=>{WXD=Date.now()});
map.on('popupopen',e=>{WXT0=Date.now();const P=e.popup,c0=P._wx0||P.getContent();if(typeof c0!=='string'||c0.indexOf('class="kwx"')<0)return;P._wx0=c0;
 const m=c0.match(/data-la="([^"]+)" data-lo="([^"]+)"( data-full="1")?/);if(!m)return;if(P.getContent()!==c0)P.setContent(c0);   // всеки път – пресни данни (кеш 20 min)
 wxNow(m[1],m[2]).then(d=>{if(P.isOpen())P.setContent(c0.replace(/<div class="kwx"[^>]*>[^<]*<\/div>/,wxHtml(d,!!m[3])))}).catch(()=>{if(P.isOpen())P.setContent(c0.replace(/(<div class="kwx"[^>]*>)[^<]*/,'$1Време сега: няма връзка с метеорологичните данни.'))})});
map.on('popupclose',()=>{WXT1=Date.now()});
map.on('click',e=>{const t=Date.now();setTimeout(()=>{if(!SEGA||WXT0>=t-50||Date.now()-WXT1<400||Date.now()-WXD<500)return;   // натиснато е празно място (не точка, линия или затваряне на прозорче)
 const la=e.latlng.lat.toFixed(4),lo=e.latlng.lng.toFixed(4);
 L.popup({maxWidth:330,autoPanPadding:[20,20]}).setLatLng(e.latlng).setContent(`<div class="apop"><b>Времето тук</b><div class="kwx" data-la="${la}" data-lo="${lo}" data-full="1">зареждане…</div></div>`).openOn(map)},320)});
// ---- режим „Пътна обстановка сега“: само АПИ + време, без минали ПТП на МВР ----
// ---- два раздела: „Пътна обстановка сега“ (АПИ + време) и „ПТП – статистика“ (МВР) – никога заедно ----
let SEGA=null,WX1=true;   // времето е включено по подразбиране в раздела „сега“
function sega(on){if(on===SEGA)return;const was=SEGA;SEGA=on;
 $('ksega').setAttribute('aria-selected',on);$('kmvrb').setAttribute('aria-selected',!on);document.body.classList.toggle('ksega',on);document.body.classList.toggle('kmvrm',!on);
 $('ksnote').hidden=!on;$('kmnote').hidden=on;$('lmvr').checked=!on;$('lapi').checked=on;mlay();alay();
 if(on){wlay(WX1)}else{if(was!==null)WX1=$('cwx').checked;wlay(false)}
 map.closePopup();if(was!==null)map.fitBounds(BG)}
$('ksega').onclick=()=>sega(true);$('kmvrb').onclick=()=>sega(false);
document.querySelectorAll('.kall').forEach(x=>x.onclick=e=>{const b=e.target.closest('button');if(!b)return;const v=b.dataset.all==='1';
 if(x.dataset.t==='m'){Object.keys(ON).forEach(k=>ON[k]=v);draw()}else{Object.keys(AON).forEach(k=>AON[k]=v);adraw()}});
aload();setInterval(()=>{if(document.visibilityState==='visible')aload()},5*60e3);
if(location.hash==='#api'||location.hash==='#sega')setTimeout(()=>{$('kmap').scrollIntoView({block:'center'})},300);

async function go(){const per=$('kper').value,y=new Date().getFullYear();
 $('kcus').hidden=per!=='c';if(per==='c'&&!$('kfrom').value){const now=Math.floor((Date.now()+2*36e5-E0)/6e4);$('kfrom').value=mdt(now-now%1440);$('kto').value=mdt(now)}
 const need=per==='c'?(()=>{const [a,b]=kab(),y0=wall(a).getUTCFullYear(),y1=wall(Math.min(b,(Date.now()+2*36e5-E0)/6e4)).getUTCFullYear(),o=[];for(let q=y0;q<=y1;q++)o.push(q);return o})():per==='all'?META.years:/^y/.test(per)?[+per.slice(1)]:(+per>new Date().getMonth()*31+new Date().getDate()-3?[y-1,y]:[y]);
 $('kinfo').textContent='Зареждане на данните…';for(const yy of need)if(META.years.includes(yy))await loadYear(yy);draw()}
['kper','kreg','kroad','ksev','kfrom','kto'].forEach(i=>$(i).onchange=go);
(async()=>{META=await fetch('/novini/mvr/meta.json').then(r=>r.json());
 $('kper').insertAdjacentHTML('beforeend',[...META.years].reverse().map(y=>`<option value="y${y}">цялата ${y} г.</option>`).join('')+'<option value="all">всички години</option><option value="c">по избор – дата и час…</option>');
 await loadYear(Math.max(...META.years.filter(q=>q<=new Date().getFullYear())));
 $('kreg').insertAdjacentHTML('beforeend',[...new Set(ROWS.map(r=>r.reg))].filter(Boolean).sort((a,b)=>a.localeCompare(b,'bg')).map(r=>`<option value="${esc(r)}">${esc(tc(r))}</option>`).join(''));
 $('ksrc').innerHTML=`Източник: <a href="${META.url}" rel="noopener" target="_blank">${esc(META.source)}</a>. Тежки ПТП са произшествията с ранени или загинали. Местоположението и видът са по данните на МВР. Времето (където е посочено) е ориентировъчно – по метеорологичен модел на <a href="https://open-meteo.com/" rel="noopener" target="_blank">Open-Meteo</a> (CC BY 4.0). При отдалечаване близките ПТП се групират – приближете картата или натиснете групата. Когато координатите в данните на МВР са извън посочената област (напр. в морето или извън страната), точката е поставена в центъра на общината и е отбелязана като приблизителна.`;
 go()})();
sega(!/^#(mvr|statistika)$/.test(location.hash));   // по подразбиране – „Пътна обстановка сега“
'''


def stat_years():
    """Официалните годишни данни (statistika.py) + текущата година – предварително, по отворените данни на МВР (novini/mvr/<година>.json)."""
    import statistika as ST
    Y, T, S = dict(ST.YEARS), dict(ST.TOTAL), dict(ST.SRC)
    pre = {}
    try:
        meta = json.load(open(os.path.join(ROOT, 'novini', 'mvr', 'meta.json'), encoding='utf-8'))
        yr = str(max(int(x) for x in meta['years']))
        if yr not in Y:
            d = json.load(open(os.path.join(ROOT, 'novini', 'mvr', yr + '.json'), encoding='utf-8'))
            names = {k.upper(): k for k in PSLUG}; names.update({'СОФИЯ': 'София (столица)', 'СОФИЙСКА': 'София област'})
            agg = {k: [0, 0, 0] for k in PSLUG}; last = 0
            for r in d['r']:
                reg = names.get(str(d['s'][r[11]]).upper())
                if not reg: continue
                a = agg[reg]
                if r[5] > 0 or r[6] > 0: a[0] += 1
                a[1] += r[5]; a[2] += r[6]; last = max(last, r[1])
            if last:
                import datetime as _dt
                to = (_dt.datetime(2024, 1, 1) + _dt.timedelta(minutes=last)).strftime('%d.%m.%Y')
                Y[yr] = agg; T[yr] = [sum(v[i] for v in agg.values()) for i in range(3)]; S[yr] = meta.get('url', '')
                pre[yr] = {'to': to, 'src': meta.get('source', 'МВР – отворени данни')}
    except Exception as ex:
        print('stat_years:', ex)
    return Y, T, S, pre

def karta_mvr(ytd=None):
    import statistika as ST
    years = sorted(ST.YEARS, reverse=True)
    SY_, ST_, SS_, PRE_ = stat_years()
    data = {'Y': SY_, 'T': ST_, 'S': SS_, 'PRE': PRE_, 'P': ST.POP, 'PS': ST.POP_SRC, 'tiles': TILES, 'short': SHORT, 'ytd': ytd, 'regions': sorted(PSLUG)}
    sopt = ''.join(f'<option value="{y}">{y}' + (f' (до {PRE_[y]["to"]})' if y in PRE_ else '') + '</option>' for y in sorted(SY_, reverse=True)) + '<option value="P">по избор – дата и час…</option>'
    stats = ('<section id="statistika"><h2>Статистика на ПТП по области</h2>'
     '<p class="note">Официални годишни данни на МВР и НСИ – „Пътнотранспортни произшествия в Република България“; за текущата година – предварителни данни по отворените данни на МВР. '
     'Тежки ПТП са произшествията с ранени или загинали. Изберете година или период по избор (дата и час) и показател; натиснете област за подробности.</p>'
     f'<div class="ctl"><label>Година <select id="sy">{sopt}</select></label>'
     '<span id="scus" hidden><label>от <input type="datetime-local" id="sfrom"></label> <label>до <input type="datetime-local" id="sto"></label></span>'
     '<span class="seg" role="group" aria-label="Показател" id="sm"><button type="button" data-m="0" aria-pressed="true">Тежки ПТП</button><button type="button" data-m="1" aria-pressed="false">Загинали</button>'
     '<button type="button" data-m="2" aria-pressed="false">Ранени</button><button type="button" data-m="3" aria-pressed="false">Загинали на 100 000 жители</button></span></div>'
     '<div class="sum3" id="snat"></div>'
     '<div class="stw"><div><div class="tl" id="stl" role="group" aria-label="Области"></div><div class="lg" id="slg"></div><p class="note" id="sinfo"></p></div>'
     '<div class="tw"><table class="st" id="stb"><thead><tr><th data-k="r">Област</th><th data-k="0">Тежки ПТП</th><th data-k="1">Загинали</th><th data-k="2">Ранени</th><th data-k="3">Загинали /100 хил.</th><th data-k="4">Загинали спрямо пред. г.</th></tr></thead><tbody></tbody></table></div></div>'
     '<div id="sytd"></div><p class="note" id="ssrc"></p></section>')
    body = (KARTA_BODY + KARTA_JS + '</script>' + stats +
            f'<script>const D={json.dumps(data, ensure_ascii=False, separators=(",", ":"))};</script><script>' + STATS_JS + '</script>')
    ld = [{'@context': 'https://schema.org', '@type': 'WebPage', 'name': 'Карта на ПТП и пътна обстановка в България', 'url': SITE + '/karta', 'inLanguage': 'bg',
           'description': 'Интерактивна карта: пътна обстановка сега по данни на АПИ, времето и всички ПТП в България от 2024 г. по данни на МВР.',
           'publisher': {'@type': 'Organization', 'name': 'ПТП 24', 'url': SITE + '/'}},
          {'@context': 'https://schema.org', '@type': 'Dataset', 'name': 'Пътнотранспортни произшествия в България от 2024 г. – карта и статистика',
           'description': 'Всички регистрирани от МВР пътнотранспортни произшествия в България от 2024 г. до днес – дата и час, вид, място, загинали и ранени, с карта, филтри по период, област и вид път и статистика по области.',
           'url': SITE + '/karta', 'inLanguage': 'bg', 'temporalCoverage': '2024-01-01/..', 'spatialCoverage': {'@type': 'Place', 'name': 'България'},
           'isBasedOn': 'https://data.egov.bg', 'creator': {'@type': 'Organization', 'name': 'ПТП 24', 'url': SITE + '/'},
           'keywords': ['ПТП', 'катастрофи', 'пътна обстановка', 'България', 'МВР', 'АПИ', 'статистика']}]
    return page('Карта на ПТП и пътна обстановка в България сега – ПТП 24',
                'Интерактивна карта: пътна обстановка сега по данни на АПИ – затворени пътища, ремонти, ограничения, срутища, времето – и всички ПТП в България от 2024 г. по данни на МВР, със статистика по области.',
                '/karta', body, jsonld=ld, extra_head=AHEAD + KARTA_CSS)


PAT_CAT = [('zatvoren', 'Затворени пътища и участъци, обходи'), ('ptp', 'ПТП по данни на АПИ'), ('prechka', 'Срутища, свлачища и препятствия'),
           ('uslovia', 'Сняг, лед, мъгла и други неблагоприятни условия'), ('ogranichenie', 'Ограничения на движението (вкл. за тежки МПС)'),
           ('remont', 'Ремонти и пътни работи'), ('nastilka', 'Нарушена пътна настилка и габарит'), ('sabitie', 'Публични събития')]

def pat_data():
    import urllib.request, gzip
    try:
        r = urllib.request.urlopen(urllib.request.Request(SITE + '/api/pat', headers={'User-Agent': 'ptp24-bot/1.0 (+https://ptp24.eu)', 'Accept-Encoding': 'gzip'}), timeout=25)
        b = r.read()
        if b[:2] == b'\x1f\x8b': b = gzip.decompress(b)
        d = json.loads(b.decode('utf-8'))
        return d if d.get('t') and isinstance(d.get('f'), list) and d['f'] else None
    except Exception as ex:
        print('pat_data:', ex); return None

def patna_page(d):
    t = dt.datetime.fromisoformat(d['t'].replace('Z', '+00:00')).astimezone(TZ)
    tt = t.strftime('%d.%m.%Y г., %H:%M ч.')
    def dd(s):
        try: return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(TZ).strftime('%d.%m.%Y')
        except Exception: return ''
    by = {}
    for f in d['f']: by.setdefault(f.get('k') or 'ogranichenie', []).append(f)
    cnt = ', '.join(f'{n.split(",")[0].split(" (")[0].lower()} – {len(by[k])}' for k, n in PAT_CAT if by.get(k))
    secs = []
    for k, name in PAT_CAT:
        lst = by.get(k)
        if not lst: continue
        grp = {}
        for f in lst: grp.setdefault((f.get('o') or '').strip() or 'без посочено пътно управление', []).append(f)
        rows = []
        for o in sorted(grp, key=lambda x: (x.startswith('без'), x)):
            items = ''.join(
                f'<li><b>{e(f.get("r") or "–")}</b> – {e((f.get("x") or f.get("c") or "").replace(chr(10), " ")[:600])}'
                + (f' <span class="pm">({"от " + dd(f["a"]) if f.get("a") else ""}{" до " + dd(f["b"]) if f.get("b") else " – до отстраняване" if f.get("a") else ""})</span>' if f.get('a') or f.get('b') else '') + '</li>'
                for f in sorted(grp[o], key=lambda f: f.get('r') or ''))
            rows.append(f'<h3>ОПУ {e(o)}</h3><ul class="list">{items}</ul>' if not o.startswith('без') else f'<h3>{e(o)}</h3><ul class="list">{items}</ul>')
        inner = ''.join(rows)
        secs.append(f'<h2 id="{k}">{e(name)} – {len(lst)}</h2>' + (inner if k in ('zatvoren', 'ptp', 'prechka', 'uslovia') or len(lst) <= 25
                                                                     else f'<details><summary>Покажи всички ({len(lst)})</summary>{inner}</details>'))
    cta = ('<p style="margin:16px 0 20px"><a href="/karta#sega" style="display:inline-block;background:#1a7f37;color:#fff;font-weight:700;font-size:17px;padding:12px 22px;'
           'border-radius:12px;text-decoration:none">🟢 Вижте пътната обстановка на картата</a></p>')
    body = ('<div class="crumb"><a href="/">Начало</a> › <a href="/karta">Карта</a> › Пътна обстановка</div>'
            '<h1>Пътна обстановка в България сега</h1>'
            f'<p style="font-size:18px">Актуална пътна обстановка по републиканската пътна мрежа по данни на Агенция „Пътна инфраструктура“ към <b>{tt}</b>: '
            f'{len(d["f"])} активни събития – {e(cnt)}.</p>' + cta +
            '<p>Списъкът е подреден по вид на събитието и по областно пътно управление (ОПУ). На картата събитията се обновяват на всеки 15 минути, а натискането на място '
            'показва и времето там сега и за следващите часове. Тази страница се обновява на всеки час.</p>' +
            ''.join(secs) + cta +
            '<p class="note" style="color:#57606a">Източник: Агенция „Пътна инфраструктура“ – общественодостъпни данни (traffic.api.bg). ПТП 24 не носи отговорност за пълнотата '
            'и актуалността на данните на АПИ. Преди пътуване проверявайте и указанията на място.</p>')
    ld = {'@context': 'https://schema.org', '@type': 'WebPage', 'name': 'Пътна обстановка в България сега', 'url': SITE + '/patna-obstanovka', 'inLanguage': 'bg',
          'dateModified': t.isoformat(), 'description': f'Актуална пътна обстановка в България: затворени пътища, ремонти, ограничения, срутища – {len(d["f"])} събития по данни на АПИ.',
          'isBasedOn': 'https://traffic.api.bg/road-status/', 'publisher': {'@type': 'Organization', 'name': 'ПТП 24', 'url': SITE + '/'}}
    return page('Пътна обстановка сега – затворени пътища, ремонти и ограничения в България | ПТП 24',
                f'Актуална пътна обстановка в България към {tt}: затворени пътища и участъци, обходи, ремонти, ограничения, срутища и неблагоприятни условия по данни на АПИ, по области.',
                '/patna-obstanovka', body, jsonld=ld)

TILES = [['Видин',0,0],['Монтана',1,0],['Враца',2,0],['Плевен',3,0],['Велико Търново',4,0],['Русе',5,0],['Разград',6,0],['Силистра',7,0],['Добрич',8,0],
         ['София (столица)',1,1],['София област',2,1],['Ловеч',3,1],['Габрово',4,1],['Търговище',5,1],['Шумен',6,1],['Варна',7,1],
         ['Кюстендил',0,2],['Перник',1,2],['Пазарджик',2,2],['Пловдив',3,2],['Стара Загора',4,2],['Сливен',5,2],['Ямбол',6,2],['Бургас',7,2],
         ['Благоевград',1,3],['Смолян',2,3],['Кърджали',3,3],['Хасково',4,3]]
SHORT = {'Монтана':'Монт.','Велико Търново':'В.Търн.','Разград':'Разгр.','Силистра':'Силис.','София (столица)':'София','София област':'Соф.обл.',
         'Габрово':'Габр.','Търговище':'Търг.','Кюстендил':'Кюст.','Пазарджик':'Пазар.','Стара Загора':'Ст.Заг.','Благоевград':'Благ.','Кърджали':'Кърдж.','Хасково':'Хаск.'}
AHEAD = '''<style>
.abar{position:sticky;top:0;z-index:6;background:var(--bg);border-bottom:3px solid var(--ink)}.abar .wrap{display:flex;align-items:center;gap:12px;padding-block:10px;flex-wrap:wrap}
.abar .logo b{font-size:28px}.abar .t{font:700 15px/1 "Golos Text",system-ui;color:var(--mut);text-transform:uppercase;letter-spacing:.06em}.abar .sp{flex:1}
.ab{display:inline-flex;align-items:center;gap:6px;min-height:40px;padding:0 16px;border-radius:999px;border:1px solid var(--ln);background:var(--bg);color:var(--ink);font:inherit;font-size:15px;font-weight:600;text-decoration:none;cursor:pointer}
.ab:hover{border-color:var(--ink)}.ab.x{background:var(--ink);color:var(--bg);border-color:var(--ink)}.ab:focus-visible,.fl select:focus-visible,.fl input:focus-visible,.seg button:focus-visible,.tl button:focus-visible{outline:3px solid var(--blue);outline-offset:2px}
.tabs{display:flex;gap:6px;margin:18px 0 6px;flex-wrap:wrap}.tabs a{padding:8px 14px;border-radius:999px;background:var(--soft);color:var(--ink);text-decoration:none;font-weight:600;font-size:15px}
.fl{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;background:var(--soft);border:1px solid var(--ln);border-radius:14px;padding:14px;margin:12px 0}
.fl label{display:grid;gap:4px;font-size:13px;font-weight:600;color:var(--mut)}.fl select,.fl input{font:inherit;font-size:15px;padding:9px 10px;border-radius:9px;border:1px solid var(--ln);background:var(--bg);color:var(--ink);width:100%}
.fl .q{grid-column:1/-1}.fl .act{display:flex;gap:8px;align-items:end}
.cnt{font-size:15px;color:var(--mut);margin:6px 0 4px}.cnt b{color:var(--ink)}
.res{list-style:none;padding:0;margin:0}.res li{border-bottom:1px solid var(--ln);padding:13px 0}.res h3{font-size:18px;margin:.25em 0}.res h3 a{color:var(--ink);text-decoration:none}.res h3 a:hover{color:var(--red)}
.res p{margin:0;color:var(--mut);font-size:15px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.res .d{margin-top:16px;font:700 13px/1 system-ui;text-transform:uppercase;letter-spacing:.06em;border-bottom:2px solid var(--ink);padding:0 0 6px}
.more{display:block;margin:16px auto;min-height:44px;padding:0 22px;border-radius:999px;border:0;background:var(--red);color:#fff;font:inherit;font-weight:700;cursor:pointer}
.stw{display:grid;grid-template-columns:1fr;gap:18px}.stw>div:first-child{max-width:640px}
.seg{display:inline-flex;flex-wrap:wrap;border:1px solid var(--ln);border-radius:12px;overflow:hidden}.seg button{border:0;border-right:1px solid var(--ln);background:var(--bg);color:var(--ink);font:inherit;font-size:14px;padding:8px 12px;cursor:pointer;min-height:40px}
.seg button:last-child{border-right:0}.seg button[aria-pressed=true]{background:var(--ink);color:var(--bg)}
.ctl{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:10px 0}.ctl select{font:inherit;padding:8px 10px;border-radius:9px;border:1px solid var(--ln);background:var(--bg);color:var(--ink)}
.tl{display:grid;grid-template-columns:repeat(9,minmax(0,1fr));gap:5px}.tl button{aspect-ratio:1;border:0;border-radius:8px;font:inherit;font-size:clamp(9px,1vw,11px);line-height:1.1;display:grid;place-items:center;padding:2px;cursor:pointer;color:#111;overflow:hidden}
.tl button b{display:block;font-size:clamp(11px,1.35vw,15px)}.tl button[aria-pressed=true]{outline:3px solid var(--blue);outline-offset:1px}
.lg{display:flex;gap:10px;flex-wrap:wrap;font-size:12.5px;color:var(--mut);margin-top:10px}.lg i{display:inline-block;width:13px;height:13px;border-radius:3px;vertical-align:-2px;margin-right:4px}
.sum3{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:12px 0}.sum3 div{background:var(--soft);border-radius:10px;padding:10px 12px}.sum3 b{display:block;font:700 24px/1.1 "PT Serif",Georgia,serif}.sum3 span{font-size:13px;color:var(--mut)}
.st{border-collapse:collapse;width:100%;font-size:14px}.st th,.st td{padding:7px 8px;border-bottom:1px solid var(--ln);text-align:right;white-space:nowrap}.st th:first-child,.st td:first-child{text-align:left}
.st th{background:var(--soft);cursor:pointer;user-select:none;position:sticky;top:0}.st th[aria-sort]::after{content:" ▾"}.st tr.sel td{background:light-dark(#fff1ef,#2a1516)}.st .up{color:var(--red)}.st .dn{color:#1a7f37}
.tw{overflow:auto;border:1px solid var(--ln);border-radius:12px}.note{font-size:13.5px;color:var(--mut)}
details.links{margin:26px 0;border:1px solid var(--ln);border-radius:12px;padding:10px 14px}details.links summary{cursor:pointer;font-weight:600}
</style>'''

def arhiv(by_r, by_m, months, ytd):
    import statistika as ST
    years = sorted(ST.YEARS, reverse=True)
    SY_, ST_, SS_, PRE_ = stat_years()
    data = {'Y': SY_, 'T': ST_, 'S': SS_, 'PRE': PRE_, 'P': ST.POP, 'PS': ST.POP_SRC, 'tiles': TILES, 'short': SHORT, 'ytd': ytd,
            'months': months, 'regions': sorted(PSLUG)}
    yopt = ''.join(f'<option value="{y}">{y}</option>' for y in sorted({m[:4] for m in months}, reverse=True))
    ropt = ''.join(f'<option>{e(r)}</option>' for r in sorted(PSLUG))
    mopt = ''.join(f'<option value="{i:02d}">{MES[i].capitalize()}</option>' for i in range(1, 13))
    sopt = ''.join(f'<option value="{y}">{y}' + (f' (до {PRE_[y]["to"]})' if y in PRE_ else '') + '</option>' for y in sorted(SY_, reverse=True))
    links = ('<details class="links"><summary>Всички страници по области и по месеци</summary><h3 style="margin-top:12px">По области</h3><ul class="grid">' +
             ''.join(f'<li><a href="/oblast/{sl}">{e(r)}</a> ({len(by_r.get(r, []))})</li>' for r, sl in sorted(PSLUG_X.items())) +
             '</ul><h3>По месеци</h3><ul class="grid">' + ''.join(f'<li><a href="/mesec/{m}">{e(mes_bg(m))}</a> ({len(by_m[m])})</li>' for m in months) + '</ul></details>')
    body = (
     '<h1 style="margin-top:18px">Архив на новините</h1><p class="note">Търсене във всички публикувани новини и съдебни дела. Картата на всички ПТП и официалната статистика по области са в <a href="/karta">Карта и статистика</a>.</p>'
          '<section id="tarsene"><h2>Търсене в новините</h2>'
     '<form class="fl" id="fl" role="search" onsubmit="return false">'
     f'<label>Област<select id="fr"><option value="">Всички области</option>{ropt}</select></label>'
     f'<label>Година<select id="fy"><option value="">Всички години</option>{yopt}</select></label>'
     f'<label>Месец<select id="fm"><option value="">Всички месеци</option>{mopt}</select></label>'
     '<label>Вид<select id="ft"><option value="">Всички</option><option>ПТП</option><option>Съдебна хроника</option><option>Анализ</option><option>Пътна обстановка</option></select></label>'
     f'<label>Дата (календар)<input type="date" id="fd" min="{months[-1]}-01" max="{dt.datetime.now(TZ).strftime("%Y-%m-%d")}"></label>'
     '<label class="q">Дума или място<input type="search" id="fq" placeholder="напр. Тракия, пешеходец, Асеновград" enterkeyhint="search"></label>'
     '<div class="act"><button type="button" class="ab" id="fx">✕ Изчисти</button></div></form>'
     '<p class="cnt" id="cnt" aria-live="polite">Зареждане…</p><ul class="res" id="res"></ul><button type="button" class="more" id="more" hidden>Покажи още</button></section>'
     + links +
     f'<script>const D={json.dumps(data, ensure_ascii=False, separators=(",", ":"))};</script>'
     '<script>' + ARHIV_JS + '</script>')
    return page('Архив на новините за ПТП и съдебни дела – ПТП 24',
                'Архив на новините за ПТП и съдебни дела в България с търсене по област, дата, вид и дума.',
                '/arhiv', body, extra_head=AHEAD)

ARHIV_JS = r'''
const $=i=>document.getElementById(i),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const MON=['януари','февруари','март','април','май','юни','юли','август','септември','октомври','ноември','декември'];
const fdt=d=>{const p=String(d).split('-');return `${+p[2]} ${MON[+p[1]-1]} ${p[0]}`};const nf=n=>String(n).replace(/\B(?=(\d{3})+(?!\d))/g,' ');
if(location.hash==='#statistika')location.replace('/karta#statistika');
/* ---- търсене ---- */
const IT=new Map(),LOADED={};let LIM=30,BUSY=0;
const nq=t=>String(t||'').toLowerCase().replace(/ё/g,'е');
async function lm(m){if(LOADED[m])return;LOADED[m]=1;try{const a=await fetch('/novini/arhiv/'+m+'.json').then(r=>r.ok?r.json():[]);a.forEach(n=>n&&n.id&&IT.set(n.id,n))}catch(_){}}
const F=()=>({r:$('fr').value,y:$('fy').value,m:$('fm').value,t:$('ft').value,d:$('fd').value,q:$('fq').value.trim()});
function cand(f){return D.months.filter(m=>f.d?m===f.d.slice(0,7):(!f.y||m.slice(0,4)===f.y)&&(!f.m||m.slice(5,7)===f.m))}
function ok(n,f){if(f.r&&n.region!==f.r)return false;if(f.t&&n.type!==f.t)return false;if(f.d&&n.date!==f.d)return false;
 if(!f.d&&f.y&&n.date.slice(0,4)!==f.y)return false;if(!f.d&&f.m&&n.date.slice(5,7)!==f.m)return false;
 if(f.q){const h=nq([n.title,n.summary,n.place,n.region].join(' '));return nq(f.q).split(/\s+/).filter(Boolean).every(w=>h.includes(w))}return true}
const list=f=>[...IT.values()].filter(n=>ok(n,f)).sort((a,b)=>(b.date+(b.time||'')).localeCompare(a.date+(a.time||'')));
function render(){const f=F(),L=list(f),c=cand(f),left=c.some(m=>!LOADED[m]);let out='',last='';
 L.slice(0,LIM).forEach(n=>{if(n.date!==last){out+=`<li class="d">${fdt(n.date)}</li>`;last=n.date}
  out+=`<li><div class="kick"><span class="tag${n.type==='ПТП'?'':' g'}">${esc(n.type)}</span><span>${esc(n.region)}${n.place?' · '+esc(n.place):''}${n.time?' · '+esc(n.time):''}</span></div><h3><a href="/n/${esc(n.id)}">${esc(n.title)}</a></h3><p>${esc(n.summary)}</p></li>`});
 $('res').innerHTML=out||(BUSY?'':'<li class="d" style="border:0;text-transform:none;letter-spacing:0;font-weight:400">Няма новини по избраните условия.</li>');
 const desc=[f.r,f.t,f.d?fdt(f.d):[f.m?MON[+f.m-1]:'',f.y].filter(Boolean).join(' '),f.q?'„'+f.q+'“':''].filter(Boolean).join(' · ');
 $('cnt').innerHTML=BUSY&&!L.length?'Зареждане…':`<b>${nf(L.length)}${left?'+':''}</b> ${L.length===1?'новина':'новини'}${desc?' · '+esc(desc):' · всички'}`;
 $('more').hidden=!(L.length>LIM||left)}
async function fill(){const f=F(),c=cand(f);BUSY=1;render();
 for(const m of c){if(list(f).length>LIM)break;if(!LOADED[m]){await lm(m);render()}}BUSY=0;render()}
let tm;function go(){LIM=30;clearTimeout(tm);tm=setTimeout(fill,250)}
['fr','fy','fm','ft'].forEach(i=>$(i).addEventListener('change',()=>{if(i==='fy'||i==='fm')$('fd').value='';go()}));
$('fd').addEventListener('change',()=>{const v=$('fd').value;if(v){$('fy').value=v.slice(0,4);$('fm').value=v.slice(5,7)}go()});
$('fq').addEventListener('input',go);
$('fx').onclick=()=>{$('fl').reset();go()};
$('more').onclick=()=>{LIM+=30;fill()};
fetch('/novini/news.json').then(r=>r.ok?r.json():{items:[]}).then(j=>{(j.items||[]).forEach(n=>IT.set(n.id,n));fill()}).catch(fill);
'''
STATS_JS = r'''(()=>{
const $=i=>document.getElementById(i),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const MON=['януари','февруари','март','април','май','юни','юли','август','септември','октомври','ноември','декември'];
const fdt=d=>{const p=String(d).split('-');return `${+p[2]} ${MON[+p[1]-1]} ${p[0]}`};const nf=n=>String(n).replace(/\B(?=(\d{3})+(?!\d))/g,' ');

const NAMES=['тежки ПТП','загинали','ранени','загинали на 100 000 жители'],COL=['#f3f1ec','#f9d3cf','#f2a39b','#e8665c','#d32a20','#8f0f09'];
let SY=Object.keys(D.Y).sort().pop(),SM=0,SR='',SK='0';
const val=(y,r,m)=>{const v=D.Y[y]&&D.Y[y][r];if(!v)return null;return m<3?v[m]:Math.round(v[1]/D.P[r]*1e6)/10};
function brk(vals){const s=[...vals].sort((a,b)=>a-b),q=p=>s[Math.min(s.length-1,Math.floor(p*s.length))];return [q(.2),q(.4),q(.6),q(.8)]}
const cls=(v,b)=>v==null?0:v<=b[0]?1:v<=b[1]?2:v<=b[2]?3:v<=b[3]?4:5;
const fm=(v,m)=>v==null?'–':m===3?String(v).replace('.',','):nf(v);
const yl=()=>SY==='P'?((D.PRE||{}).P||{}).lbl||'избрания период':SY+' г.';
function sdraw(){const rs=D.regions,vals=rs.map(r=>val(SY,r,SM)),b=brk(vals),prev=String(+SY-1);
 $('stl').innerHTML=D.tiles.map(([r,x,y])=>{const v=val(SY,r,SM),k=cls(v,b);return `<button type="button" style="grid-column:${x+1};grid-row:${y+1};background:${COL[k]};color:${k>=4?'#fff':'#111'}" data-r="${esc(r)}" aria-pressed="${SR===r}" title="${esc(r)}: ${fm(v,SM)} ${NAMES[SM]} (${esc(yl())})">${esc(D.short[r]||r)}<b>${fm(v,SM)}</b></button>`}).join('');
 $('slg').innerHTML=[1,2,3,4,5].map(k=>`<span><i style="background:${COL[k]}"></i>${k===1?'до '+fm(b[0],SM):k===5?'над '+fm(b[3],SM):(SM<3?fm(b[k-2]+1,SM):'над '+fm(b[k-2],SM))+' – '+fm(b[k-1],SM)}</span>`).join('');
 document.querySelectorAll('#sm button').forEach(x=>x.setAttribute('aria-pressed',String(+x.dataset.m===SM)));
 const T=D.T[SY],pop=Object.values(D.P).reduce((a,b)=>a+b,0);
 $('snat').innerHTML=`<div><b>${nf(T[0])}</b><span>${SY==='P'?'тежки ПТП за '+esc(yl()):'тежки ПТП през '+SY+' г.'+((D.PRE||{})[SY]?' (до '+D.PRE[SY].to+')':'')}</span></div><div><b>${nf(T[1])}</b><span>загинали</span></div><div><b>${nf(T[2])}</b><span>ранени</span></div>`;
 const PR=(D.PRE||{})[SY];const rows=rs.map(r=>{const v=D.Y[SY][r],p=!PR&&D.Y[prev]&&D.Y[prev][r];return {r,a:[v[0],v[1],v[2],val(SY,r,3),p?v[1]-p[1]:null]}});
 rows.sort((x,y)=>SK==='r'?x.r.localeCompare(y.r,'bg'):(y.a[+SK]??-1e9)-(x.a[+SK]??-1e9));
 $('stb').querySelector('tbody').innerHTML=rows.map(o=>`<tr${o.r===SR?' class="sel"':''}><td>${esc(o.r)}</td><td>${nf(o.a[0])}</td><td>${nf(o.a[1])}</td><td>${nf(o.a[2])}</td><td>${fm(o.a[3],3)}</td><td>${o.a[4]==null?'–':`<span class="${o.a[4]>0?'up':o.a[4]<0?'dn':''}">${o.a[4]>0?'+':''}${o.a[4]}</span>`}</td></tr>`).join('');
 $('stb').querySelectorAll('th').forEach(th=>th.toggleAttribute('aria-sort',th.dataset.k===SK));
 if(SR){const v=D.Y[SY][SR],rk=[...rs].sort((x,y)=>val(SY,y,SM)-val(SY,x,SM)).indexOf(SR)+1;
  $('sinfo').innerHTML=`<b>${esc(SR)}, ${esc(yl())}:</b> ${nf(v[0])} тежки ПТП, ${nf(v[1])} загинали, ${nf(v[2])} ранени; ${fm(val(SY,SR,3),3)} загинали на 100 000 жители. ${rk}-о място сред 28-те области по показателя „${NAMES[SM]}“. <a href="/oblast/${esc(SL[SR]||'')}">Новини за областта →</a>`}
 else $('sinfo').textContent='Натиснете област за подробности. Цветовете разделят областите на пет равни по брой групи.';
 const y=(D.PRE||{})[SY]?null:D.ytd;$('sytd').innerHTML=y?`<h3 style="margin-top:22px">${esc(y.year)} г. – от началото на годината (цялата страна)</h3><div class="sum3"><div><b>${nf(y.crashes)}</b><span>тежки ПТП</span></div><div><b>${nf(y.killed)}</b><span>загинали</span></div><div><b>${nf(y.injured)}</b><span>ранени</span></div></div><p class="note">Към ${fdt(y.to_date)} по данни на МВР${y.source&&y.source.url?` (<a href="${esc(y.source.url)}" target="_blank" rel="noopener">${esc(y.source.name)}</a>)`:''}. Разбивка по области за ${esc(y.year)} г. ще бъде добавена след официалната годишна публикация на МВР и НСИ.</p>`:'';
 if(SY==='P'){$('ssrc').innerHTML=`<b>Период по избор</b> (${esc(yl())}): изчислено от всички регистрирани ПТП по <a href="${esc(D.S.P)}" target="_blank" rel="noopener">${esc(D.PRE.P.src)}</a>. Данните на МВР се обновяват и за последните 1–2 дни може да са непълни; не са официална статистика по области.`}else
 if((D.PRE||{})[SY]){$('ssrc').innerHTML=`<b>${SY} г. – предварителни данни</b> към ${esc(D.PRE[SY].to)}: всички регистрирани ПТП по <a href="${esc(D.S[SY])}" target="_blank" rel="noopener">${esc(D.PRE[SY].src)}</a>. Окончателните данни по области излизат в годишната публикация на МВР и НСИ. Промяната спрямо предходната година не се показва, защото годината не е завършила.`}else
 $('ssrc').innerHTML=`Източници: <a href="${esc(D.S[SY])}" target="_blank" rel="noopener">МВР и НСИ – „Пътнотранспортни произшествия в Република България ${SY}“</a>; население по области към 31.12.2024 г. – <a href="${esc(D.PS)}" target="_blank" rel="noopener">НСИ</a> (използва се и за другите години, затова показателят на 100 000 жители е приблизителен).`}
const SL=__SLUG__;
async function sper(){while(typeof META==='undefined'||!META)await new Promise(r=>setTimeout(r,200));
 const dt=v=>{const m=/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(v||'');return m?(Date.UTC(+m[1],m[2]-1,+m[3],+m[4],+m[5])-Date.UTC(2024,0,1))/6e4:null};
 const now=Math.floor((Date.now()+2*36e5-Date.UTC(2024,0,1))/6e4),w=m=>new Date(Date.UTC(2024,0,1)+m*6e4),p2=n=>String(n).padStart(2,'0'),iso=m=>{const d=w(m);return `${d.getUTCFullYear()}-${p2(d.getUTCMonth()+1)}-${p2(d.getUTCDate())}T${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`};
 if(!$('sfrom').value){$('sfrom').value=iso(now-now%1440);$('sto').value=iso(now)}
 let a=dt($('sfrom').value),b=dt($('sto').value);if(a==null)a=0;b=b==null?now+1:b+1;if(b<a)[a,b]=[b-1,a+1];
 for(let y=w(a).getUTCFullYear();y<=w(Math.min(b,now)).getUTCFullYear();y++)if(META.years.includes(y))await loadYear(y);
 const NM={};D.regions.forEach(r=>NM[r.toUpperCase()]=r);NM['СОФИЯ']='София (столица)';NM['СОФИЙСКА']='София област';
 const ag={};D.regions.forEach(r=>ag[r]=[0,0,0]);ROWS.forEach(x=>{if(x.m<a||x.m>=b)return;const r=NM[String(x.reg||'').toUpperCase()];if(!r)return;const v=ag[r];if(x.d>0||x.i>0)v[0]++;v[1]+=x.d;v[2]+=x.i});
 const f=m=>{const d=w(m);return `${d.getUTCDate()}.${p2(d.getUTCMonth()+1)}.${d.getUTCFullYear()} ${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`};
 D.Y.P=ag;D.T.P=[0,1,2].map(i=>Object.values(ag).reduce((s,v)=>s+v[i],0));D.S.P=META.url;D.PRE=D.PRE||{};D.PRE.P={to:'',src:META.source,lbl:`${f(a)} – ${f(Math.min(b,now+1)-1)} ч.`};SY='P';sdraw()}
$('sy').value=SY;$('sy').onchange=()=>{SY=$('sy').value;const c=$('scus');if(c)c.hidden=SY!=='P';if(SY==='P'){$('snat').innerHTML='<div><b>…</b><span>изчисляване</span></div>';sper()}else sdraw()};
['sfrom','sto'].forEach(i=>{const el=$(i);if(el)el.onchange=()=>{if($('sy').value==='P')sper()}});
$('sm').onclick=e=>{const b=e.target.closest('button');if(b){SM=+b.dataset.m;SK=String(SM);sdraw()}};
$('stl').onclick=e=>{const b=e.target.closest('button');if(b){SR=SR===b.dataset.r?'':b.dataset.r;sdraw()}};
$('stb').querySelector('thead').onclick=e=>{const th=e.target.closest('th');if(th){SK=th.dataset.k;sdraw()}};
sdraw();
})();
'''.replace('__SLUG__', json.dumps(PSLUG, ensure_ascii=False))

LOGO_IDX = [   # логата на ПТП 24 в началната страница (index.html се обновява и от crawl.py)
    ('<a class="logo" href="/"><b>ПТП<i>24</i></b><span>', '<a class="logo" href="/"><img src="/img/ptp24-logo.png" alt="ПТП 24" width="119" height="42" style="display:block;height:42px;width:auto;border-radius:6px"><span>'),
    ('<h2 class="emh">Емисия</h2>', '<h2 class="emh"><img src="/img/ptp24-ptp.png" alt="" width="40" height="46" style="height:46px;width:auto;vertical-align:middle;border-radius:5px;margin-right:6px">Емисия</h2>'),
    ('<div class="feedhd"><div><h2>Съдебна хроника</h2>', '<div class="feedhd"><div><h2><img src="/img/ptp24-sad.png" alt="" width="41" height="46" style="height:46px;width:auto;vertical-align:middle;border-radius:5px;margin-right:6px">Съдебна хроника</h2>'),
    ('"logo":{"@type":"ImageObject","url":"https://ptp24.eu/logo.png","width":205,"height":205}', '"logo":{"@type":"ImageObject","url":"https://ptp24.eu/logo.png","width":720,"height":720}'),
    ('alt="ПТП 24" width="125" height="42"', 'alt="ПТП 24" width="119" height="42"'),
    ('<h2>Експертите разясняват</h2>', '<h2><img src="/img/ptp24-eksperti.png" alt="" width="44" height="46" style="height:46px;width:auto;vertical-align:middle;border-radius:5px;margin-right:6px">Експертите разясняват</h2>'),
    ('<span class="tag g">Мнение</span>', '<img src="/img/ptp24-mnenie.png" alt="" width="34" height="34" style="height:34px;width:auto;vertical-align:middle">&nbsp;<span class="tag g">Мнение</span>'),
    ('<span class="tag">МНЕНИЕ</span>', '<img src="/img/ptp24-mnenie.png" alt="" width="46" height="46" style="height:46px;width:auto;vertical-align:middle;margin-right:8px;background:#fff;border-radius:50%;padding:3px"><span class="tag">МНЕНИЕ</span>'),
    ('ME={ime:r.j.ime,email:o.email,mc:r.j.mc};meUI();', "ME={ime:r.j.ime,email:o.email,mc:r.j.mc};try{const z=await api('az');if(z.j&&z.j.ime)ME=z.j}catch(_){};meUI();"),   # след вход – админ флагът от /api/az (връзката „Служебни профили“)
    ('${ME.admin?\'<a class="lnk" href="/api/admin" target="_blank">Служебни профили</a>\':\'\'}', '${ME.admin?\'<a class="lnk" href="/api/admin" target="_blank">Администрация</a>\':\'\'}${ME.staff?\'<a class="lnk" href="/api/chernovi" target="_blank">Моите чернови</a>\':\'\'}'),   # връзки в менюто на профила: администрация и черновите на служителите
    ("""${c.r?'<span class="rg" title="Регистриран потребител">✔</span>':''}""", ''),   # без отметка ✔ до името в коментарите
    ('<a href="/karta">Карта<span class="lx"> и статистика</span></a><a href="#eksperti">', '<a href="/karta">Карта<span class="lx"> и статистика</span></a><a class="simb" href="/simulator" title="Можете ли да спрете навреме? Тренажорен симулатор на ПТП 24"><span class="sw" aria-hidden="true">🛞</span><span class="lx">Симулатор на ПТП</span><span class="sx">Симулатор</span></a><a href="#eksperti">'),   # бутон „Симулатор на ПТП“ в менюто на началната страница
    ('.mnav a[aria-current]{color:var(--red)}', '.mnav a[aria-current]{color:var(--red)}.mnav a.simb{background:#d40000;color:#fff;font-weight:700;display:inline-flex;align-items:center;gap:6px;animation:simp 2.4s ease-in-out infinite}.mnav a.simb:hover,.mnav a.simb:focus-visible{background:#ff1a1a;color:#fff;animation:none;box-shadow:0 0 0 3px rgba(212,0,0,.25)}.mnav a.simb .sw{display:inline-block;animation:simw 3s ease-in-out infinite}@keyframes simp{0%,100%{box-shadow:0 0 0 0 rgba(212,0,0,.45)}50%{box-shadow:0 0 0 6px rgba(212,0,0,0)}}@keyframes simw{0%,70%,100%{transform:rotate(0)}80%{transform:rotate(-25deg)}90%{transform:rotate(25deg)}}@media (prefers-reduced-motion:reduce){.mnav a.simb,.mnav a.simb .sw{animation:none}}'),   # стил на бутона „Симулатор на ПТП“
    ('<a class="lnk" href="/api/admin" target="_blank">Администрация</a>', '<a class="lnk" href="/api/admin" target="_blank">Администрация</a><a class="lnk" href="https://trenazhor.ptp24.eu/admin" target="_blank">Тренажор – потребители</a>'),   # връзка към панела на тренажора (само за админ)
    ('class="simb" href="https://trenazhor.ptp24.eu/"', 'class="simb" href="/simulator"'),   # бутонът води към страницата на симулатора (за търсачките), а от нея – „Започнете“
]

def logo_index(changed):
    p = os.path.join(ROOT, 'index.html')
    if not os.path.exists(p): return
    t = open(p, encoding='utf-8').read(); t2 = t
    for a, b in LOGO_IDX:
        if a in t2 and (not b or b not in t2): t2 = t2.replace(a, b)
    if t2 != t: open(p, 'w', encoding='utf-8').write(t2); changed.append('index.html')

def build():
    changed = []; write('p.css', CSS, changed); logo_index(changed)
    items = load_items()
    by_r, by_m = {}, {}
    for i in items:
        by_r.setdefault(i['region'], []).append(i); by_m.setdefault(i['date'][:7], []).append(i)
    for i in items: write(f'n/{i["id"]}.html', news_page(i), changed)
    for r, sl in PSLUG_X.items():
        lst = by_r.get(r, [])
        k = sum(int(i.get('killed') or 0) for i in lst if i['type'] == 'ПТП')
        body = (f'<div class="crumb"><a href="/">Начало</a> › <a href="/arhiv">Архив</a> › {e(r)}</div><h1>Катастрофи и ПТП – {e(r)}</h1>'
                f'<p>{len(lst)} новини за ПТП и съдебни дела ' + ('в чужбина с пострадали българи' if r == 'Чужбина' else f'в област {e(r)}') + ' от архива на ПТП 24' + (f', {k} загинали' if k else '') +
                f'. <a href="/rss/{sl}.xml">RSS</a></p><ul class="list">{"".join(li(i) for i in lst)}</ul>')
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
    try: ytd = json.load(open(os.path.join(ROOT, 'novini', 'news.json'), encoding='utf-8')).get('ytd')
    except Exception: ytd = None
    write('arhiv.html', arhiv(by_r, by_m, months, ytd), changed)
    if os.path.exists(os.path.join(ROOT, 'novini', 'mvr', 'meta.json')):   # карта на ПТП по отворените данни на МВР
        write('karta.html', karta_mvr(ytd), changed)
    write('avtor/vladislav-samohodov.html', avtor_page(), changed)
    import static_pages as SP
    for k, (t, d, b) in SP.PAGES.items(): write(f'{k}.html', page(t, d, f'/{k}', b), changed)
    pd = pat_data()   # пътна обстановка сега – текст за търсачките (картата е с JavaScript)
    if pd: write('patna-obstanovka.html', patna_page(pd), changed)
    write('simulator.html', page(SP.SIM_TITLE, SP.SIM_DESC, '/simulator', SP.SIM_BODY, jsonld=SP.SIM_LD, og=SITE + '/img/simulator-og-g.jpg'), changed)   # симулатор на ПТП – за търсачките
    now = dt.datetime.now(TZ).strftime('%Y-%m-%d')
    urls = [('/', now, 'hourly', '1.0'), ('/arhiv', now, 'daily', '0.8'), ('/karta', now, 'daily', '0.8'), ('/simulator', '2026-12-30', 'monthly', '0.8'), ('/za-nas', None, 'yearly', '0.3'), ('/pravila', None, 'yearly', '0.2'), ('/poveritelnost', None, 'yearly', '0.2'),
            ('/mnenie/nezavisimostta-na-veshtoto-lice', '2026-12-11', None, '0.8'), ('/mnenie/edinstvoto-na-veshtite-lica-dava-rezultat', '2026-12-15', None, '0.8'), (AVTOR_PATH, None, 'monthly', '0.5')]   # мнение (статична страница)
    if os.path.exists(os.path.join(ROOT, 'patna-obstanovka.html')): urls.append(('/patna-obstanovka', now, 'hourly', '0.9'))
    urls += [(f'/oblast/{sl}', by_r[r][0]['date'] if by_r.get(r) else None, 'daily', '0.7') for r, sl in PSLUG_X.items()]
    urls += [(f'/mesec/{m}', by_m[m][0]['date'], 'weekly', '0.5') for m in months]
    # sitemap.xml е индекс: основните страници и новините по години са в отделни, по-малки файлове
    def urlset(rows):
        sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for u, lm, cf, pr in rows:
            sm.append(f' <url><loc>{SITE}{u}</loc>' + (f'<lastmod>{lm}</lastmod>' if lm else '') + (f'<changefreq>{cf}</changefreq>' if cf else '') + f'<priority>{pr}</priority></url>')
        return '\n'.join(sm + ['</urlset>']) + '\n'
    parts = [('sitemap-osnovni.xml', urls)]
    by_y = {}
    for i in items: by_y.setdefault(i['date'][:4], []).append(i)
    for y in sorted(by_y, reverse=True):
        parts.append((f'sitemap-novini-{y}.xml', [(f'/n/{i["id"]}', i['date'], None, '0.6') for i in by_y[y]]))
    idx = ['<?xml version="1.0" encoding="UTF-8"?>', '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for fn, rows in parts:
        write(fn, urlset(rows), changed)
        lm = max((r[1] for r in rows if r[1]), default=now)
        idx.append(f' <sitemap><loc>{SITE}/{fn}</loc><lastmod>{lm}</lastmod></sitemap>')
    write('sitemap.xml', '\n'.join(idx + ['</sitemapindex>']) + '\n', changed)
    news_sitemap(items, changed)
    return changed

if __name__ == '__main__':
    ch = build(); print('променени файлове:', len(ch))
