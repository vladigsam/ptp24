// АПИ – текуща пътна обстановка → компактни данни за картата на ptp24.eu (/api/pat).
// v2: източник – публичните слоеве на пътната карта на АПИ (traffic.api.bg/road-status), изтеглени от QNAP22 (signal.ptp24.eu/pat),
//     защото АПИ не отговаря на сървъри извън България (GitHub, Cloudflare). DATEX II (apiExtract/apiCat/compact) остава за справка.
// Пуска се на 15 минути (ptp24-cron → workflow api-pat.yml). Нищо не се записва в хранилището.
import { gzipSync, gunzipSync } from 'node:zlib';
const BASE = 'https://traffic.api.bg/EsriBg.RIA.DatexII.WebApi/api/';
const FEEDS = ['Accident', 'ClosedRoads', 'Maintenance', 'Obstruction', 'Weather', 'SurfaceCondition', 'Visibility', 'PublicEvent'];
const SITE = process.env.PAT_SITE || 'https://ptp24.eu';
const QNAP = process.env.PAT_QNAP || 'https://signal.ptp24.eu/pat';
const UA = 'Mozilla/5.0 (compatible; ptp24-bot/1.0; +https://ptp24.eu)';
const sleep = ms => new Promise(r => setTimeout(r, ms));

export function apiExtract(D) {
  const bg = v => { if (!v) return ''; const a = v.values || v; if (!Array.isArray(a)) return ''; const x = a.find(z => z.lang === 'bg') || a[0]; return x ? String(x.value || '').trim() : '' };
  const r5 = n => Math.round(n * 1e5) / 1e5;
  const simp = (pts, tol) => { if (pts.length < 3) return pts; const keep = new Uint8Array(pts.length); keep[0] = keep[pts.length - 1] = 1; const st = [[0, pts.length - 1]];
    while (st.length) { const [a, b] = st.pop(); let md = 0, mi = -1; const [ax, ay] = pts[a], [bx, by] = pts[b], dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy;
      for (let i = a + 1; i < b; i++) { const [px, py] = pts[i]; let t = L ? ((px - ax) * dx + (py - ay) * dy) / L : 0; t = Math.max(0, Math.min(1, t)); const ex = ax + t * dx - px, ey = ay + t * dy - py, d = ex * ex + ey * ey; if (d > md) { md = d; mi = i } }
      if (md > tol * tol) { keep[mi] = 1; st.push([a, mi], [mi, b]) } } return pts.filter((_, i) => keep[i]) };
  const val = z => z.value === 'extendedG' && z.extendedValueG ? z.extendedValueG : z.value;
  const geo = (o, lines, pts, sub, d = 0) => { if (o == null || d > 25) return; if (Array.isArray(o)) { o.forEach(x => geo(x, lines, pts, sub, d + 1)); return } if (typeof o !== 'object') return;
    for (const k in o) { const v = o[k];
      if (k === 'posList' && typeof v === 'string') { const n = v.trim().split(/\s+/).map(Number); const p = []; for (let i = 0; i + 1 < n.length; i += 2) if (isFinite(n[i]) && isFinite(n[i + 1])) p.push([n[i], n[i + 1]]); if (p.length) lines.push(p) }
      else if ((k === 'pointCoordinates' || k === 'locPointCoordinates') && v && v.latitude != null) pts.push([+v.latitude, +v.longitude]);
      else if (/Type$/.test(k) && v && typeof v === 'object' && !Array.isArray(v) && typeof v.value === 'string') sub.add((k === 'causeType' ? 'cause:' : '') + val(v));
      else if (/Type$/.test(k) && Array.isArray(v) && v[0] && typeof v[0].value === 'string') v.forEach(z => sub.add(val(z)));
      else if (k === 'roadNumber' && typeof v === 'string') sub.add('#road:' + v);
      else geo(v, lines, pts, sub, d + 1) } };
  const out = [];
  for (const feed in D) { const sp = D[feed] && D[feed].sitSituationPublication; if (!sp || !Array.isArray(sp.situation)) continue;
    for (const s of sp.situation) { const recs = s.situationRecord || []; if (!recs.length) continue;
      const f = { id: s.idG || '', feed, sev: (s.overallSeverity || {}).value || '', types: [], sub: [], txt: '', cause: '', c: '', u: '', from: '', to: '', road: '', lines: [], pts: [] };
      const sub = new Set(), txts = [], causes = new Set(), L = [], P = [];
      for (const r of recs) { const T = Object.keys(r)[0], b = r[T] || {}; f.types.push(T.replace(/^sit/, ''));
        const c = b.situationRecordCreationTime || '', u = b.situationRecordVersionTime || ''; if (c && (!f.c || c < f.c)) f.c = c; if (u && u > f.u) f.u = u;
        const vt = (b.validity || {}).validityTimeSpecification || {}; if (vt.overallStartTime && (!f.from || vt.overallStartTime < f.from)) f.from = vt.overallStartTime; if (vt.overallEndTime && vt.overallEndTime > f.to) f.to = vt.overallEndTime;
        (b.generalPublicComment || []).forEach(g => { const t = bg(g.comment); if (t && !txts.includes(t)) txts.push(t) });
        const cd = bg((b.cause || {}).causeDescription); if (cd) causes.add(cd);
        const rn = b.locationReference && JSON.stringify(b.locationReference).match(/"roadName":\{"values":\[\{"lang":"bg","value":"([^"]*)"/); if (rn && !f.road) f.road = rn[1];
        geo(b.locationReference || b.groupOfLocations || {}, L, P, sub);
        for (const k in b) { if (k !== 'locationReference' && k !== 'groupOfLocations') geo({ [k]: b[k] }, [], [], sub) } }
      f.types = [...new Set(f.types)]; f.txt = txts.filter(t => !txts.some(u => u !== t && u.includes(t))).join('\n'); f.cause = [...causes].join('; ');
      const roads = [...sub].filter(x => x.startsWith('#road:')).map(x => x.slice(6)), tm = f.txt.match(/(?:път|пътя)\s+((?:I{1,3}|IV)-\d+)/) || f.txt.match(/(АМ\s+„[^“]+“)/);
      f.road = tm ? tm[1].replace(/\s+/, ' ') : (/^(I{1,3}|IV|А)-?\d/.test(f.road) ? f.road : (roads[0] || f.road));
      f.sub = [...sub].filter(x => !x.startsWith('#road:'));
      const seen = new Set(); for (const l of L) { const k = l[0] + ',' + l[l.length - 1] + ',' + l.length; if (seen.has(k)) continue; seen.add(k); f.lines.push(simp(l, 0.0002).map(p => [r5(p[0]), r5(p[1])])) }
      const ps = new Set(); for (const p of P) { const k = r5(p[0]) + ',' + r5(p[1]); if (!ps.has(k)) { ps.add(k); f.pts.push([r5(p[0]), r5(p[1])]) } }
      if (!f.lines.length && !f.pts.length) continue; out.push(f) } }
  return out }

// вид на събитието за картата (по ред на важност)
export function apiCat(f) {
  const s = f.sub.join(' '), t = f.types.join(' '), x = (f.txt + ' ' + f.cause).toLowerCase();
  if (f.feed === 'Accident' || /Accident/.test(t) || /cause:accident/.test(s) || /(^|[^а-яё])птп([^а-яё]|$)|катастроф|пътнотранспортно произшествие|удар между/.test(x)) return 'ptp';
  // текстът на АПИ е по-точен от кода: в потока ClosedRoads много записи са с код „затворен“, а текстът е „с повишено внимание“
  const closeTxt = /затворен[оаи]? (за|поради|е|в)|е затворен|чрез обход|по обходен|обходен маршрут|спряно движението|движението е спряно|преустановено|прекъснато|не се допуска движение|забранено е движението|затворен участък/.test(x) && !/в една лента|в лентата|една от лентите|лента за/.test(x);
  if (!/затворен/.test(x) && /ограничение за (моторни превозни средства|мпс|автомобили|товарни)[^.]{0,30}над|над \d+([,.]\d+)? ?т(\.|\s|$)|за тежкотоварни/.test(x)) return 'ogranichenie';   // обход само за тежки МПС – не е затворен участък
  if (closeTxt || (!f.txt && /roadClosed|carriagewayClosures/.test(s))) return 'zatvoren';
  if (/срутищ|свлачищ|паднал|падащи камъни|камъни на пътя|дърво на пътя/.test(x) || /landslips|fallenTrees|rockfalls|mudSlide|avalanches/i.test(s)) return 'prechka';
  if (/сняг|снеж|лед на|заледен|поледиц|мъгл|силен вятър|наводн|вода на пътя|видимост/.test(x)) return 'uslovia';
  if (/ремонт|асфалт|рехабилит|строител|полагане|маркировк|поддръжка|почистване|косене|сечене|изкоп|мостово|мост/.test(x) || f.feed === 'Maintenance' || /MaintenanceWorks|Roadworks/.test(t)) return 'remont';
  if (/настилка|дупки|неравност|габарит|компрометиран/.test(x) || /roadSurfaceInPoorCondition|damagedRoadSurface/.test(s)) return 'nastilka';
  if (f.feed === 'PublicEvent' || /събитие|мероприятие|състезание|шествие|рали/.test(x)) return 'sabitie';
  if (f.feed === 'Obstruction' || /Obstruction/.test(t)) return 'prechka';
  if (/Weather|SurfaceCondition|Visibility/.test(f.feed) || /PoorEnvironment|WeatherRelatedRoadConditions/.test(t) || /snow|ice|fog|badWeather/i.test(s)) return 'uslovia';
  return 'ogranichenie' }

const PRI = { ptp: 0, zatvoren: 1, prechka: 2, uslovia: 3, nastilka: 4, remont: 5, sabitie: 6, ogranichenie: 7 };
export function compact(raw) {
  const by = new Map();
  for (const f of raw) { const k = apiCat(f);
    const o = { i: f.id || (f.road + '|' + f.txt).slice(0, 80), k, r: f.road, x: f.txt, c: f.cause, a: f.from, b: /^9999/.test(f.to) ? '' : f.to, u: f.u || f.c, s: f.sev, l: f.lines, p: f.pts };
    const key = o.i, prev = by.get(key);
    if (!prev) { by.set(key, o); continue }
    if (PRI[o.k] < PRI[prev.k]) prev.k = o.k;                              // едно и също събитие в няколко потока – по-важният вид
    if (o.x && !prev.x.includes(o.x) && !o.x.includes(prev.x)) prev.x = (prev.x ? prev.x + '\n' : '') + o.x;
    if (o.u > prev.u) prev.u = o.u; prev.l.push(...o.l); prev.p.push(...o.p) }
  // еднакъв текст и път с различен идентификатор – едно събитие
  const byTxt = new Map(), out = [];
  for (const o of by.values()) { const k = o.r + '|' + o.x; const p = o.x ? byTxt.get(k) : null;
    if (p) { if (PRI[o.k] < PRI[p.k]) p.k = o.k; p.l.push(...o.l); p.p.push(...o.p); continue }
    if (o.x) byTxt.set(k, o); out.push(o) }
  for (const o of out) { const s = new Set(); o.l = o.l.filter(l => { const k = JSON.stringify(l); if (s.has(k)) return false; s.add(k); return true }) }
  return out.sort((a, b) => PRI[a.k] - PRI[b.k]) }

// ---- v2: публичните слоеве на АПИ (ArcGIS) ----
const LCAT = { 55: 'ptp', 56: 'prechka', 58: 'sabitie', 59: 'uslovia', 60: 'nastilka', 61: 'uslovia', 63: 'remont' };
const RCAT = { maintenance: 'remont', surfaceCondition: 'nastilka', obstruction: 'prechka', weather: 'uslovia', accident: 'ptp', publicEvent: 'sabitie', poorVisibility: 'uslovia' };
const CLOSED = new Set(['fullRoadClosure', 'bothLanesClosure', 'carriagewayClosures', 'roadClosed']);
const r5 = n => Math.round(n * 1e5) / 1e5;
const iso = ms => (ms && isFinite(ms) ? new Date(+ms).toISOString() : '');
const txt = v => (v == null ? '' : String(v).replace(/\s+/g, ' ').trim());
const isClosed = a => CLOSED.has(a.closure_type) && !a.vehicle_weight_restriction && !a.vehicle_length_restriction_m && !a.vehicle_width_restriction_m && !a.vehicle_height_restriction_m;
const isLimit = a => !!(a.vehicle_weight_restriction || +a.vehicle_length_restriction_m || +a.vehicle_width_restriction_m || +a.vehicle_height_restriction_m);

export function arcCompact(L) {
  const R = (L[25] || []).filter(f => f && f.attributes && f.attributes.record_status !== 'deleted');
  const byCause = new Map(), used = new Set(), out = [];
  for (const f of R) { const c = f.attributes.cause_entity_id; if (!c) continue; if (!byCause.has(c)) byCause.set(c, []); byCause.get(c).push(f) }
  const lines = fs => { const o = []; for (const f of fs) for (const p of ((f.geometry || {}).paths || [])) if (p.length > 1) o.push(p.map(q => [r5(q[1]), r5(q[0])])); return o };
  const make = (id, a, k, rs, pt) => {
    const all = [a, ...rs.map(f => f.attributes)];
    if (rs.some(f => isClosed(f.attributes)) || (a.weather_type && /^closed/.test(a.weather_type))) { if (PRI.zatvoren < PRI[k]) k = 'zatvoren' }
    else if (k === 'remont' && rs.length && rs.every(f => isLimit(f.attributes))) k = 'ogranichenie';
    const x = [], c = [];
    for (const z of all) { const d = txt(z.description); if (d && !x.some(y => y.includes(d))) x.push(d); const cd = txt(z.cause_description); if (cd && !c.includes(cd)) c.push(cd) }
    const adv = rs.map(f => txt(f.attributes.driver_advice)).find(Boolean); if (adv && !x.some(y => y.includes(adv))) x.push(adv);
    const ends = all.map(z => +z.end_time || 0), end = Math.max(...ends);
    const st = all.map(z => +z.start_time || 0).filter(Boolean), up = all.map(z => +z.last_edited_date || +z.version_time || +z.created_date || 0);
    return { i: id, k, r: txt(a.location_description) || txt(a.name), x: x.join('\n'), c: c.join('; '),
      a: iso(st.length ? Math.min(...st) : 0), b: !end || end >= 253402207200000 ? '' : iso(end), u: iso(Math.max(...up)),
      s: txt(a.overall_severity), n: txt(a.name), o: txt(a.opu_name) || rs.map(f => txt(f.attributes.opu_name)).find(Boolean) || '', l: lines(rs), p: pt ? [pt] : [] } };
  for (const id of [55, 56, 58, 59, 60, 61, 63]) for (const f of (L[id] || [])) {
    const a = (f && f.attributes) || {}; if (a.record_status === 'deleted') continue;
    const g = f.geometry || {}, pt = isFinite(g.x) && isFinite(g.y) ? [r5(g.y), r5(g.x)] : null;
    const rs = byCause.get(a.id) || []; rs.forEach(z => used.add(z));
    const o = make(a.id || String(a.globalid || a.objectid), a, LCAT[id], rs, pt);
    if (o.l.length || o.p.length) out.push(o) }
  for (const f of R) { if (used.has(f)) continue; const a = f.attributes;   // ограничение без отделна причина
    const o = make(a.id || String(a.globalid || a.objectid), a, RCAT[a.closure_reason] || 'ogranichenie', [f], null);
    if (o.l.length) out.push(o) }
  return out.sort((p, q) => PRI[p.k] - PRI[q.k] || (q.u > p.u ? 1 : -1)) }

async function getQnap() {
  if (process.env.PAT_LOCAL) return JSON.parse((await import('node:fs')).readFileSync(process.env.PAT_LOCAL, 'utf8'));
  for (let i = 0; i < 3; i++) {
    try { const r = await fetch(QNAP, { headers: { 'user-agent': UA }, signal: AbortSignal.timeout(60000) });
      if (r.ok) { const d = JSON.parse(gunzipSync(Buffer.from(await r.arrayBuffer())).toString('utf8')); const age = (Date.now() - Date.parse(d.t)) / 60000;
        if (!(age < 45)) { console.log('данните от QNAP22 са стари:', d.t); return null } return d }
      console.log('QNAP22 HTTP', r.status, (await r.text()).slice(0, 200)) } catch (e) { console.log('QNAP22', e.message) }
    await sleep(10000) }
  return null }

async function getFeed(name) {
  if (process.env.PAT_LOCAL) { try { return JSON.parse((await import('node:fs')).readFileSync(process.env.PAT_LOCAL + '/' + name + '.json', 'utf8') || '{}') } catch (e) { return {} } }
  for (let i = 0; i < 3; i++) {
    try { const r = await fetch(BASE + name + '/json', { headers: { 'user-agent': UA, accept: 'application/json' }, signal: AbortSignal.timeout(90000) });
      if (r.ok) { const t = await r.text(); return t.trim() ? JSON.parse(t) : {} }
      console.log(name, 'HTTP', r.status) } catch (e) { console.log(name, e.message) }
    await sleep(8000) }
  return null }

async function oidc() {
  const u = process.env.ACTIONS_ID_TOKEN_REQUEST_URL, t = process.env.ACTIONS_ID_TOKEN_REQUEST_TOKEN;
  if (!u || !t) throw new Error('няма OIDC (permissions: id-token: write)');
  const r = await fetch(u + '&audience=' + encodeURIComponent('https://ptp24.eu/api/pat-in'), { headers: { authorization: 'Bearer ' + t } });
  return (await r.json()).value }

// ново ПТП (номер, който не е имало при предишното изтегляне), започнало през последните 6 ч.; само в часовете на робота – 7:08–23:23
export function novoPtp(F, prev, now) {
  const [h, m] = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Sofia', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(now).split(':').map(Number), t = h * 60 + m;
  if (t < 428 || t > 1403) return [];
  return F.filter(f => f.k === 'ptp' && !(f.i in prev) && now - Date.parse(f.a || f.u) < 6 * 3600e3) }

async function main() {
  const d = await getQnap();
  if (!d || !d.L || !(d.L[25] || []).length) { console.log('няма данни от QNAP22 – без промяна'); process.exit(1) }
  const F = arcCompact(d.L), t = d.t || new Date().toISOString();
  const cnt = {}; F.forEach(f => cnt[f.k] = (cnt[f.k] || 0) + 1);
  const body = JSON.stringify({ t, src: 'Агенция „Пътна инфраструктура“ – traffic.api.bg', n: F.length, f: F });
  const gz = gzipSync(Buffer.from(body), { level: 9 });
  console.log('събития:', F.length, JSON.stringify(cnt), 'JSON', (body.length / 1024).toFixed(0) + ' KB, gzip', (gz.length / 1024).toFixed(0) + ' KB', 'данни от', t);
  if (process.env.PAT_DRY) { (await import('node:fs')).writeFileSync(process.env.PAT_DRY, body); return }
  const tok = await oidc(), H = { authorization: 'Bearer ' + tok };
  const prev = await fetch(SITE + '/api/pat-ix', { headers: { 'user-agent': UA } }).then(r => r.json()).catch(() => ({}));
  const first = !Object.keys(prev).length;
  let r = await fetch(SITE + '/api/pat-in', { method: 'POST', headers: { ...H, 'content-type': 'application/octet-stream', 'x-pat-t': t }, body: gz });
  console.log('pat-in', r.status, await r.text());
  if (!r.ok) process.exit(1);
  const ids = new Set(F.map(f => f.i)), add = F.filter(f => prev[f.i] !== (f.u || '')), gone = Object.keys(prev).filter(i => !ids.has(i));
  console.log('нови/променени:', add.length, 'отпаднали:', gone.length);
  for (let i = 0; i < Math.max(add.length, 1); i += 40) {
    const part = { t, first, add: add.slice(i, i + 40), gone: i === 0 ? gone : [], seen: i === 0 };
    r = await fetch(SITE + '/api/pat-ev', { method: 'POST', headers: { ...H, 'content-type': 'application/json' }, body: JSON.stringify(part) });
    console.log('pat-ev', r.status, (await r.text()).slice(0, 200)) }
  const np = first ? [] : novoPtp(F, prev, new Date());
  if (np.length) { console.log('ново ПТП – пуска се роботът за новините:', np.map(f => f.i + ' ' + f.r).join('; '));
    if (process.env.GITHUB_OUTPUT) (await import('node:fs')).appendFileSync(process.env.GITHUB_OUTPUT, 'novo_ptp=1\n') } }

if (import.meta.url === 'file://' + process.argv[1]) main().catch(e => { console.error(e); process.exit(1) });
