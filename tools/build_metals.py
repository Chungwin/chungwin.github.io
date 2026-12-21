#!/usr/bin/env python3
"""The full Metal prices page of chungwin.com (/metals/), built from the desk's price dashboard.

What is public and what is not
  Public (in this repository): the page, with every figure the desk page shows, and its charts as drawings
  (metals/views-d.json for wide screens, metals/views-m.json for phones: one drawing per chart and period).
  Not public: the price history itself. It is one file, the "store", kept as a private file of the desk's
  dashboard on claude.ai; tools/metals-store.json says which one. No price file may be committed here.

How the page is made
  The desk's dashboard is a Claude "dashboard" page: its own HTML and script, fed by Claude's runtime (dash.*).
  `build` runs that same HTML and script in a headless browser on this machine, on a small stand-in for the
  runtime fed by the store, clicks through every period of every chart and saves what was drawn.
  Needs python playwright with Chromium.

Commands (the store is the local file ../metals-store/prices.json, beside this repository, or $METALS_STORE)
  python3 tools/build_metals.py store <file>    unpack the store from the saved result of read_asset to the local file
  python3 tools/build_metals.py page <file>     store the dashboard's page (the text of its files/index.html) as
                                                tools/metals-page.html. <file> is either the saved result of
                                                db_get(path="files/index.html", as_file=true) or plain HTML.
  python3 tools/build_metals.py merge <folder>  add new closes from the files in <folder> to the local store
  python3 tools/build_metals.py build           write metals/index.html, metals/views-d.json, metals/views-m.json
  python3 tools/build_metals.py pointer <asset id>   after upload_asset of the local store: note the new file in
                                                tools/metals-store.json (prints the old id, to delete)

Files `merge` looks for in <folder> (each is optional; a missing file changes nothing for its series):
  spot.json        the desk's small price file (data set spot_file): [{"metal","date","price","source"?}, ...].
                   Used for copper, nickel, uranium, molybdenum, manganese, rare_earths and antimony only.
  extra.json       same shape, for rows added by hand from a primary source (for example Cameco's month-end
                   uranium price: {"metal":"uranium","date":"2026-11-30","price":89.78,
                   "source":"Month-end spot, Cameco (UxC/TradeTech avg)"}).
  meta.json        the desk's metal list (data set meta).
  gold_fmp.json    FMP chart, historical-price-eod-full, GCUSD (needs "close" and "volume")
  silver_fmp.json  FMP chart, historical-price-eod-full, SIUSD
  sp500_fmp.json   FMP chart, historical-price-eod-light or -full, ^GSPC
  usdcny_fmp.json  FMP chart, historical-price-eod-light, USDCNY
  etf.json         Fiscal.ai: {"GDX": {"prices": [[date, close, volume], ...], "dist": [{"amount", "ex"}, ...]}, ...}
                   for GDX, GDXJ, SIL, SILJ, COPX, URA, COPJ, NIKL (fund_prices and fund_distributions).
                   May also hold "tips": {"rows": [[date, value], ...], "citation", "retrieved"}.
  tips.json        {"rows": [[date, value], ...]} or [{"date","real_yield_10y"}, ...], the 10-year real yield.

Rules (the same as on the desk, stricter where a value could be wrong)
  * Only finished days: a row dated today or later (New York date) is left out.
  * Gold and silver: an FMP bar with fewer than 1,000 contracts traded is not a final close (FMP shows such a bar
    until the settlement arrives) and is left out. A gap is better than a wrong number.
  * FMP revises some closes for a few days. A value fetched now replaces the stored one for the same day.
  * URA, COPJ and NIKL are stored with distributions reinvested: when a new distribution appears, every close
    before its ex-date is multiplied by (1 - amount / close of the day before the ex-date). Each distribution
    is applied once and listed under "dist_applied".
  * Miner ETF closes with volume 0 or 1 are placeholders and are left out.
"""
import datetime, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sitelib import ROOT, publish_html, write

STORE = os.environ.get('METALS_STORE') or os.path.join(os.path.dirname(ROOT), 'metals-store', 'prices.json')  # beside the repository, never inside it
POINTER = os.path.join(ROOT, 'tools', 'metals-store.json')
PAGE = os.path.join(ROOT, 'tools', 'metals-page.html')
DESK_KEYS = ('copper', 'nickel', 'uranium', 'molybdenum', 'manganese', 'rare_earths', 'antimony')
ETFS = {'GDX': False, 'GDXJ': False, 'SIL': False, 'SILJ': False, 'COPX': False, 'URA': True, 'COPJ': True, 'NIKL': True}  # True = distributions reinvested
MIN_FUTURES_VOLUME = 1000


def ny_today():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    except Exception:
        return (datetime.datetime.utcnow() - datetime.timedelta(hours=5)).date().isoformat()


def weekday(d):
    return datetime.date.fromisoformat(d).weekday() < 5


def load(folder, name):
    p = os.path.join(folder, name)
    if not os.path.exists(p):
        return None
    return json.load(open(p, encoding='utf-8'))


class Series:
    """One stored series: source labels and rows [date, price, source index]."""

    def __init__(self, store, key):
        self.s = store['series'].setdefault(key, {'src': [], 'd': []})
        self.rows = {r[0]: r for r in self.s['d']}
        self.changed = 0

    def src(self, label):
        if label not in self.s['src']:
            self.s['src'].append(label)
        return self.s['src'].index(label)

    def put(self, date, price, label):
        i = self.src(label)
        new = [date, price] if i == 0 else [date, price, i]
        if self.rows.get(date) != new:
            self.rows[date] = new
            self.changed += 1

    def save(self):
        self.s['d'] = [self.rows[d] for d in sorted(self.rows)]
        return self.changed


def merge(folder):
    store = json.load(open(STORE, encoding='utf-8'))
    today = os.environ.get('SITE_TODAY_NY') or ny_today()
    log = []

    meta = load(folder, 'meta.json')
    if meta:
        store['meta'] = meta
        log.append('meta: %d metals' % len(meta))

    for name in ('spot.json', 'extra.json'):
        rows = load(folder, name)
        if rows is None:
            continue
        rows = rows.get('rows', rows) if isinstance(rows, dict) else rows
        n = {}
        for r in rows:
            k, d = r['metal'], str(r['date'])[:10]
            if name == 'spot.json' and k not in DESK_KEYS:
                continue
            s = Series(store, k)
            s.put(d, float(r['price']), r.get('source') or (s.s['src'][-1] if s.s['src'] else 'Stored price'))
            if s.save():
                n[k] = n.get(k, 0) + 1
        log.append('%s: %s' % (name, ', '.join('%s +%d' % kv for kv in sorted(n.items())) or 'nothing new'))

    for key, fname, label, need_volume in (('gold', 'gold_fmp.json', 'COMEX front-month future (FMP)', True),
                                           ('silver', 'silver_fmp.json', 'COMEX front-month future (FMP)', True),
                                           ('sp500', 'sp500_fmp.json', 'S&P 500 index close (FMP)', False)):
        rows = load(folder, fname)
        if rows is None:
            continue
        s, skipped = Series(store, key), []
        for r in rows:
            d = str(r['date'])[:10]
            if d >= today or not weekday(d):
                continue
            if need_volume and (r.get('volume') or 0) < MIN_FUTURES_VOLUME:
                skipped.append(d)
                continue
            s.put(d, float(r['close'] if 'close' in r else r['price']), label)
        log.append('%s: %d rows new or revised%s' % (key, s.save(), ('; not final, left out: ' + ', '.join(sorted(skipped))) if skipped else ''))

    fx = load(folder, 'usdcny_fmp.json')
    if fx:
        m = {r[0]: r[1] for r in store.get('fx', [])}
        for r in fx:
            m[str(r['date'])[:10]] = float(r['price'])
        store['fx'] = [[d, m[d]] for d in sorted(m)][-60:]
        log.append('usdcny: latest %s' % store['fx'][-1][0])

    etf = load(folder, 'etf.json') or {}
    for t, adjusted in ETFS.items():
        x = etf.get(t)
        if not x or 'prices' not in x:
            continue
        key = t.lower()
        s = Series(store, key)
        label = ('%s close adjusted for distributions (Fiscal.ai fund prices and distributions)' if adjusted else '%s closing price (Fiscal.ai fund prices)') % t
        raw = {str(p[0])[:10]: float(p[1]) for p in x['prices'] if str(p[0])[:10] < today and (len(p) < 3 or (p[2] or 0) > 1)}
        applied = s.s.setdefault('dist_applied', []) if adjusted else []
        dists = sorted((d for d in (x.get('dist') or []) if isinstance(d, dict) and d.get('ex') and d['ex'] < today), key=lambda d: d['ex'])
        last_stored = max(s.rows) if s.rows else ''
        todo = [d for d in dists if adjusted and d['ex'] > '2026-11-24' and d['ex'] not in [a['ex'] for a in applied]]
        # new closes first, as traded; a row before a not-yet-applied ex-date is on the old basis like the stored rows
        for d in sorted(raw):
            if d > last_stored:
                s.put(d, raw[d], label)
        for dist in todo:
            before = [d for d in sorted(s.rows) if d < dist['ex']]
            if not before or before[-1] not in raw:
                log.append('%s: distribution of %s (ex %s) NOT applied, the close before the ex-date is missing' % (t, dist['amount'], dist['ex']))
                continue
            prev = raw[before[-1]]
            f = 1 - float(dist['amount']) / prev
            for d in before:
                r = s.rows[d]
                r[1] = round(r[1] * f, 4)
            s.changed += 1
            applied.append({'ex': dist['ex'], 'amount': dist['amount'], 'close_before': prev, 'factor': round(f, 6)})
            log.append('%s: history before %s rescaled by %.6f (distribution %s, close before %s)' % (t, dist['ex'], f, dist['amount'], prev))
        log.append('%s: %d new rows, latest %s' % (t, s.save(), max(s.rows)))

    tips = load(folder, 'tips.json') or etf.get('tips')
    if tips:
        rows = tips.get('rows', tips) if isinstance(tips, dict) else tips
        t = store.setdefault('tips', {'d': []})
        m = {r[0]: r[1] for r in t['d']}
        for r in rows:
            d, v = (r['date'], r.get('real_yield_10y', r.get('value'))) if isinstance(r, dict) else (r[0], r[1])
            if v is not None and str(d)[:10] < today:
                m[str(d)[:10]] = float(v)
        t['d'] = [[d, m[d]] for d in sorted(m)]
        if isinstance(tips, dict):
            for k in ('citation', 'retrieved'):
                if tips.get(k):
                    t[k] = tips[k]
        log.append('tips: latest %s' % t['d'][-1][0])

    store['updated'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    json.dump(store, open(STORE, 'w', encoding='utf-8'), separators=(',', ':'), ensure_ascii=False)
    print('\n'.join(log))
    latest = {k: v['d'][-1][0] for k, v in sorted(store['series'].items()) if v['d']}
    print('latest day per series: ' + ', '.join('%s %s' % kv for kv in latest.items()))


def page(src):
    t = open(src, encoding='utf-8').read()
    if not t.lstrip().startswith('<'):
        i = t.index('{"')
        doc = json.loads(t[i:].splitlines()[0])
        t = doc['data']['text']
    assert 'dash.calc(' in t and 'id="compare-all"' in t, 'this does not look like the Metal prices dashboard page'
    print('tools/metals-page.html %s (%d characters)' % ('changed' if write('tools/metals-page.html', t) else 'unchanged', len(t)))


# Wording of the dashboard that only holds inside Claude (live data, written for its owner): (old, new)
TEXT = [
    ("Only the last 40 days load live from FMP when you open it, so the price is never older than the last trading session and each visit uses only a few kilobytes of your FMP allowance.",
     "On this site new closes are added with each site update."),
    ("FMP (live, opens with the page)", "FMP (daily close)"),
    ('<p class="sp-exp">Your exposure: ', '<p class="sp-exp">Related companies the desk follows: '),
    ("Neodymium is a proxy. Your rare-earth names sell", "Neodymium is a proxy. The rare-earth companies the desk follows sell"),
    ("converted with the live USD/CNY rate from FMP", "converted with the latest stored USD/CNY rate from FMP"),
    ("History since 2 Jan 2003 is stored with the page; days from 1 Dec 2026 load live from Fiscal.ai when you open it.",
     "History since 2 Jan 2003 is stored with the page; later days are added with each site update."),
    ("history since 2003 stored with the page, days since 1 Dec 2026 loaded live.", "history since 2003 stored with the page, later days added with each site update."),
]
META = {'source_name': {'FMP (live, opens with the page)': 'FMP (daily close)'}, 'cadence': {'Live daily': 'Daily'}}

# Notes that hold for the public copy only (first item of "Sources and reliability")
PUBLIC_NOTE = (
    '<li><b>About this public copy.</b> It shows the same charts as the private research desk, from a price file '
    'kept with this site. Miner ETF closes (GDX, GDXJ, SIL, SILJ, COPX, URA, COPJ, NIKL) since 25 Nov 2026 come from '
    "Fiscal.ai's fund price series; on the five days checked against the earlier Nasdaq closes (18 to 24 Nov 2026) they agree to the cent. "
    'COPJ and NIKL went ex-distribution on 17 Dec 2026 (US$3.13 and US$0.16 per share), so their earlier closes are scaled down '
    'by 10.6% and 1.7% to show the distribution as reinvested. Molybdenum, manganese ore, neodymium and antimony have no points '
    'from 25 Nov to 17 Dec 2026: their source shows only the current price, and those days were not captured for this copy. '
    'A gold or silver day appears only once the data provider shows a final close for it. The charts on this page are drawings made at each site update, '
    'with up to 320 points per line (170 on a phone), so pointing at a line shows no value and lines cannot be hidden; the figures in the text are calculated from every daily close.</li>')

RENDER_WRAP = """<!doctype html>
<html lang="en" class="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Metal prices · Chung Huynh</title>
<meta name="description" content="Daily prices of gold, silver, copper, nickel, uranium and four minor metals, each next to the shares of its miners and the S&amp;P 500.">
<link rel="icon" href="/favicon.ico">
<link rel="stylesheet" href="/assets/fonts/fonts.css">
<style>
/*base*/
:root { color-scheme:dark;
  --color-fg:#E8EBEC; --color-fg-muted:#8D999E; --color-bg:#111517; --color-panel:#181D20; --color-border-line:#262E32;
  --color-ok:#5FB596; --color-warn:#E2B04A; --color-bad:#E0674B;
  --cds-border:#323B40; --cds-chart-axis:#323B40; --cds-chart-grid:#262E32; --cds-chart-reference:#8D999E;
  --cds-surface-popover:#1E2427; --cds-shadow-popover:none; --cds-text-secondary:#8D999E;
  --cds-font-size-caption:12px; --cds-font-size-body:14px; --cds-font-size-heading:16px; --cds-font-size-title:28px; --cds-font-weight-medium:500;
  --cds-gap-xs:4px; --cds-gap-sm:8px; --cds-gap-md:12px; --cds-gap-lg:16px; --cds-gap-xl:28px;
  --cds-pad-xs:4px; --cds-pad-sm:8px; --cds-pad-md:12px; --cds-pad-lg:16px; --cds-radius:8px; --cds-dur-slow:.3s;
  --font-anthropic-sans:"IBM Plex Sans",-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  --font-anthropic-serif:"IBM Plex Sans",-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
html, body { margin:0; background:var(--color-bg); color:var(--color-fg); font-family:var(--font-anthropic-sans); font-size:14px; line-height:1.45; -webkit-text-size-adjust:100%; }
#dash-root { padding:20px var(--dash-gutter, 24px) 0; }
#dash-root a { color:inherit; }
.cw-loading { max-width:1280px; margin:40px auto; padding:0 var(--dash-gutter, 24px); color:var(--color-fg-muted); font-size:13px; }
.cw-foot { max-width:1280px; margin:56px auto 0; padding:22px clamp(16px, 3vw, 32px) 40px; border-top:1px solid #262E32; display:flex; flex-wrap:wrap; justify-content:space-between; gap:12px; font-size:13px; color:#8D999E; }
.cw-foot a { color:inherit; }
</style>
<script src="/assets/js/d3-7.9.0.min.js"></script>
<script>
// Stand-in for the Claude dashboard runtime (only what this page uses). Every data set comes from
// data/prices.json, which the site update writes; calculations run in the browser; settings live in memory.
window.dash = (function(){
  var DS = { gold_fmp:[], silver_fmp:[], sp500_fmp:[], usdcny_fmp:[], spot_history:null, spot_file:[], meta:null, tips_file:[], tips_live:[] };
  var calcs = {}, cache = {}, subs = [], P = {}, state = 'loading', msg = '';
  function wrap(d, st){ var rows = Array.isArray(d) ? d : [];
    return { status:st, data: st === 'ok' ? d : [], rows: st === 'ok' ? rows : [], value: st === 'ok' ? d : null,
             columns: rows.length && typeof rows[0] === 'object' ? Object.keys(rows[0]) : [], message:msg, refreshing:false, meta:[] }; }
  function rowsOf(id){ return id in calcs ? get(id).data : (DS[id] || []); }
  function get(id){
    if(state !== 'ok') return wrap(null, state);
    if(id in calcs){
      if(!(id in cache)){ var c = calcs[id]; try { cache[id] = c.fn.apply(null, c.inputs.map(rowsOf)); } catch(e){ console.error('calc ' + id, e); cache[id] = undefined; } }
      return cache[id] === undefined ? wrap(null, 'error') : wrap(cache[id], 'ok');
    }
    return id in DS ? wrap(DS[id], 'ok') : wrap(null, 'missing');
  }
  function run(){ subs.forEach(function(fn){ try { fn(); } catch(e){ console.error(e); } }); }
  var w = 0, t = null;
  window.addEventListener('resize', function(){ clearTimeout(t); t = setTimeout(function(){ if(document.documentElement.clientWidth !== w){ w = document.documentElement.clientWidth; run(); } }, 120); });
  fetch('data/prices.json?v=__VERSION__').then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); }).then(function(j){
    var spot = [];
    Object.keys(j.series).forEach(function(m){ var s = j.series[m];
      s.d.forEach(function(r){ spot.push({ metal:m, date:r[0], price:r[1], source:s.src[r[2] || 0] }); }); });
    DS.spot_history = spot; DS.meta = j.meta;
    DS.usdcny_fmp = (j.fx || []).map(function(r){ return { date:r[0], price:r[1] }; });
    DS.tips_file = ((j.tips || {}).d || []).map(function(r){ return { date:r[0], real_yield_10y:r[1] }; });
    state = 'ok'; cache = {}; w = document.documentElement.clientWidth;
    var l = document.getElementById('cw-loading'); if(l) l.remove(); run();
  }).catch(function(e){ state = 'error'; msg = 'Prices could not be loaded.'; var l = document.getElementById('cw-loading'); if(l) l.textContent = msg; run(); });
  return {
    data: get,
    calc: function(id, o){ calcs[id] = o; },
    loader: function(){}, refresh: function(){}, setLink: function(){},
    onData: function(fn){ subs.push(fn); try { fn(); } catch(e){ console.error(e); } },
    params: function(){ return Object.assign({}, P); },
    setParams: function(o){ Object.assign(P, o); run(); },
    resetParams: function(){ P = {}; run(); },
    colors: ['#CFA451','#4FB3A3','#A99BF0','#E07A5F','#6FA8DC','#B5C46A','#D98BB5','#9AA5AB']
  };
})();
</script>
</head>
<body>
<div id="dash-root">
__PAGE__
</div>
<p class="cw-loading" id="cw-loading">Loading prices…</p>
<footer class="cw-foot"><span>© __YEAR__ Chung Huynh · <a href="https://github.com/Chungwin">GitHub</a></span><span>Educational research, not personal financial advice. Prices as of the dates shown; sources are listed under “Sources and reliability”.</span></footer>
</body>
</html>
"""




PUBLIC_CSS = """
.cmp-legend button { pointer-events:none; }
.cmp-hint, .sp-fresh { display:none !important; }
.cmp-chart svg, .sp-chart svg { display:block; max-width:100%; height:auto; }
.cw-wait { color:#8D999E; font-size:13px; padding:28px 0; }
"""

# Runs in the headless browser: click through every period of every chart and save what was drawn.
CAPTURE_JS = r"""
() => {
  const NUM = ['cx','cy','x','y','x1','y1','x2','y2','width','height'];
  const r1 = (t) => t.replace(/-?\d+\.\d{2,}/g, (n) => String(Math.round(Number(n) * 10) / 10));
  const tidy = (e) => {
    e.querySelectorAll('svg').forEach((s) => {
      if (!s.getAttribute('viewBox')) { const w = s.getAttribute('width'), h = s.getAttribute('height');
        if (Number(w) && Number(h)) { s.setAttribute('viewBox', '0 0 ' + w + ' ' + h); s.setAttribute('width', '100%'); s.removeAttribute('height'); } }
      s.querySelectorAll('*').forEach((n) => {
        if (n.hasAttribute('d')) n.setAttribute('d', r1(n.getAttribute('d')));
        if (n.hasAttribute('transform')) n.setAttribute('transform', r1(n.getAttribute('transform')));
        NUM.forEach((a) => { const v = n.getAttribute(a); if (v && /^-?\d+\.\d{2,}$/.test(v)) n.setAttribute(a, r1(v)); });
      });
    });
    e.querySelectorAll('.sp-tip').forEach((t) => t.remove());
  };
  const snap = (ids) => { const o = {}; ids.forEach((id) => { const e = document.getElementById(id); if (!e) return; tidy(e); o[id] = [e.innerHTML, e.hidden ? 1 : 0]; }); return o; };
  const pressed = (sel, attr) => { const b = document.querySelector(sel + ' button[aria-pressed="true"]'); return b ? b.dataset[attr] : null; };
  const click = (sel, attr, val) => { const b = [...document.querySelectorAll(sel + ' button')].find((x) => x.dataset[attr] === val); if (b) b.click(); };
  const vals = (sel, attr) => [...document.querySelectorAll(sel + ' button')].map((b) => b.dataset[attr]);
  const out = { groups: {}, fails: document.querySelectorAll('.sp-fail').length };
  document.querySelectorAll('[data-chart]').forEach((e) => { e.id = 'mc-' + e.dataset.chart; });
  // comparison panels: period x view
  [...document.querySelectorAll('.cmp-win[id$="-win"]')].map((e) => e.id.slice(0, -4)).filter((p) => p !== 'gt').forEach((pre) => {
    const ids = ['intro', 'take', 'legend', 'ptake', 'price', 'chart', 'sync'].map((x) => pre + '-' + x);
    const w0 = pressed('#' + pre + '-win', 'w'), views = vals('#' + pre + '-view', 'v'), v0 = views.length ? (pressed('#' + pre + '-view', 'v') || 'pct') : 'pct';
    const g = { def: w0 + '|' + v0, a: ['#' + pre + '-win', 'w'], b: views.length ? ['#' + pre + '-view', 'v'] : null, states: {} };
    (views.length ? views : ['pct']).forEach((v) => { if (views.length) click('#' + pre + '-view', 'v', v);
      vals('#' + pre + '-win', 'w').forEach((w) => { click('#' + pre + '-win', 'w', w); g.states[w + '|' + v] = snap(ids); }); });
    if (views.length) click('#' + pre + '-view', 'v', v0); click('#' + pre + '-win', 'w', w0);
    out.groups[pre] = g;
  });
  // gold against the real yield: period x axis direction
  if (document.getElementById('gt-win')) {
    const w0 = pressed('#gt-win', 'w'), i0 = pressed('#gt-inv', 'i') || '0';
    const g = { def: w0 + '|' + i0, a: ['#gt-win', 'w'], b: ['#gt-inv', 'i'], states: {} };
    vals('#gt-inv', 'i').forEach((i) => { click('#gt-inv', 'i', i); vals('#gt-win', 'w').forEach((w) => { click('#gt-win', 'w', w); g.states[w + '|' + i] = snap(['gt-take', 'gt-legend', 'gt-chart']); }); });
    click('#gt-inv', 'i', i0); click('#gt-win', 'w', w0);
    out.groups.gt = g;
  }
  // the small cards share one period control
  { const r0 = pressed('.sp-range', 'r'), ids = [...document.querySelectorAll('[data-chart]')].map((e) => e.id);
    const g = { def: r0 + '|', a: ['.sp-range', 'r'], b: null, states: {} };
    vals('.sp-range', 'r').forEach((r) => { click('.sp-range', 'r', r); g.states[r + '|'] = snap(ids); });
    click('.sp-range', 'r', r0); out.groups.cards = g; }
  // the page itself, in its opening state, without the script and without the drawings
  const take = document.getElementById('takeaway');
  if (take) take.textContent = take.textContent.replace(/^.*?prices are current[^.]*\.\s*/, '') + ' Every price shows its own date.';
  const root = document.getElementById('dash-root').cloneNode(true);
  root.querySelectorAll('script').forEach((s) => s.remove());
  root.querySelectorAll('.cmp-chart, .sp-chart').forEach((e) => { e.innerHTML = '<p class="cw-wait">Loading chart…</p>'; });
  root.querySelectorAll('.dash-skeleton').forEach((e) => e.classList.remove('dash-skeleton'));
  out.shell = root.innerHTML;
  return out;
}
"""

SWITCH_JS = r"""
(function(){
  var V = null, W = null, cur = {}, mq = window.matchMedia('(max-width: 559px)');
  function q(sel, attr, val){ var bs = document.querySelectorAll(sel + ' button'); for (var i = 0; i < bs.length; i++) bs[i].setAttribute('aria-pressed', String(bs[i].dataset[attr] === val)); }
  function show(name){ var g = V[name], key = cur[name] || g.def, st = g.states[key]; if (!st) return; cur[name] = key;
    Object.keys(st).forEach(function(id){ var e = document.getElementById(id); if (!e) return; e.innerHTML = st[id][0]; e.hidden = !!st[id][1]; });
    var p = key.split('|'); q(g.a[0], g.a[1], p[0]); if (g.b) q(g.b[0], g.b[1], p[1]); }
  function wire(name){ var g = V[name];
    [[g.a, 0], [g.b, 1]].forEach(function(x){ if (!x[0]) return;
      document.querySelectorAll(x[0][0] + ' button').forEach(function(b){ b.addEventListener('click', function(){
        var p = (cur[name] || g.def).split('|'); p[x[1]] = b.dataset[x[0][1]]; cur[name] = p.join('|'); show(name); }); }); }); }
  var wired = false;
  function load(){ var w = mq.matches ? 'm' : 'd'; if (w === W) return; W = w;
    fetch('views-' + w + '.json?v=__VERSION__').then(function(r){ if (!r.ok) throw new Error(r.status); return r.json(); }).then(function(j){
      V = j; if (!wired) { Object.keys(V).forEach(wire); wired = true; } Object.keys(V).forEach(show);
    }).catch(function(){ document.querySelectorAll('.cw-wait').forEach(function(e){ e.textContent = 'The chart could not be loaded.'; }); }); }
  document.querySelectorAll('[data-chart]').forEach(function(e){ e.id = 'mc-' + e.dataset.chart; });
  load(); (mq.addEventListener ? mq.addEventListener('change', load) : mq.addListener(load));
})();
"""

PUBLIC_WRAP = """<!doctype html>
<html lang="en" class="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Metal prices · Chung Huynh</title>
<meta name="description" content="Daily prices of gold, silver, copper, nickel, uranium and four minor metals, each next to the shares of its miners and the S&amp;P 500.">
<link rel="icon" href="/favicon.ico">
<link rel="stylesheet" href="/assets/fonts/fonts.css">
<style>
__CSS__
</style>
</head>
<body>
<div id="dash-root">
__PAGE__
</div>
<footer class="cw-foot"><span>© __YEAR__ Chung Huynh · <a href="https://github.com/Chungwin">GitHub</a></span><span>Educational research, not personal financial advice. Prices as of the dates shown; sources are listed under “Sources and reliability”.</span></footer>
<script>__JS__</script>
</body>
</html>
"""

VIEWPORTS = {'d': (1000, 900, 320), 'm': (390, 844, 170)}   # width, height, most points drawn per line


def adapted_page(store):
    t = open(PAGE, encoding='utf-8').read()
    for old, new in TEXT:
        if old in t:
            t = t.replace(old, new)
        else:
            print('NOTE: dashboard wording changed, not adapted: %s…' % old[:70])
    assert 'Your exposure' not in t and 'your FMP' not in t, 'owner-only wording is left on the page'
    assert '<ul class="sp-notes">' in t, 'the notes list was not found'
    t = t.replace('<ul class="sp-notes">', '<ul class="sp-notes">\n      ' + PUBLIC_NOTE, 1)
    for m in store['meta']:
        for field, swap in META.items():
            if m.get(field) in swap:
                m[field] = swap[m[field]]
    return t.strip()


def build():
    import functools, http.server, shutil, tempfile, threading
    from playwright.sync_api import sync_playwright
    store = json.load(open(STORE, encoding='utf-8'))
    t = adapted_page(store)
    assert t.count('/ 700)') == 3, 'the point-thinning rule of the dashboard script changed; check VIEWPORTS'
    version = re.sub(r'\D', '', store.get('updated', '0'))
    css = RENDER_WRAP[RENDER_WRAP.index('/*base*/'):RENDER_WRAP.index('</style>')] + PUBLIC_CSS
    tmp = tempfile.mkdtemp(prefix='metals-render-')
    try:
        os.makedirs(os.path.join(tmp, 'metals', 'data'))
        shutil.copytree(os.path.join(ROOT, 'assets'), os.path.join(tmp, 'assets'))
        json.dump(store, open(os.path.join(tmp, 'metals', 'data', 'prices.json'), 'w', encoding='utf-8'), separators=(',', ':'))
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        handler = functools.partial(Quiet, directory=tmp)
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        shell, sizes = None, {}
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            for name, (w, h, pts) in VIEWPORTS.items():
                html = (RENDER_WRAP.replace('__PAGE__', t.replace('/ 700)', '/ %d)' % pts)).replace('__VERSION__', version)
                        .replace('__YEAR__', '').replace('<style id="desk-tabs-css">@import', '<style id="desk-tabs-css">/*@import'))
                html, _ = publish_html(html, {'tab': 'Metal prices'})
                open(os.path.join(tmp, 'metals', 'index.html'), 'w', encoding='utf-8').write(html)
                pg = b.new_page(viewport={'width': w, 'height': h})
                errs = []
                pg.on('pageerror', lambda e: errs.append(str(e)[:300]))
                pg.on('console', lambda m: m.type == 'error' and errs.append(m.text[:300]))
                pg.goto('http://127.0.0.1:%d/metals/' % srv.server_address[1])
                pg.wait_for_function("() => !document.getElementById('cw-loading') && document.querySelectorAll('svg').length > 5", timeout=30000)
                pg.wait_for_timeout(400)
                out = pg.evaluate(CAPTURE_JS)
                pg.close()
                assert not errs, 'the page reported errors while drawing: %s' % errs[:3]
                assert not out['fails'], 'a chart failed to load'
                empty = [g + ' ' + k for g, v in out['groups'].items() for k, st in v['states'].items()
                         if not any('<svg' in x[0] for x in st.values()) and not any('sp-empty' in x[0] for x in st.values())]
                # a period a series does not reach back to has no drawing; that is the desk page's own behaviour
                views = json.dumps(out['groups'], separators=(',', ':'), ensure_ascii=False)
                write('metals/views-%s.json' % name, views)
                sizes[name] = (len(views), sum(len(v['states']) for v in out['groups'].values()), len(empty))
                if name == 'd':
                    shell = out['shell']
            b.close()
        srv.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    html = (PUBLIC_WRAP.replace('__CSS__', css).replace('__PAGE__', shell).replace('__JS__', SWITCH_JS.replace('__VERSION__', version))
            .replace('__YEAR__', str(datetime.date.today().year)))
    html, unknown = publish_html(html, {'tab': 'Metal prices', 'path': 'metals'})   # path: so the public tab bar is kept (sitelib.pin_bar)
    if unknown:
        print('Links to desk pages that are not public: %s' % ', '.join(unknown))
    assert 'prices.json' not in html and 'dash.calc(' not in html, 'the public page must not load the price file'
    ch = write('metals/index.html', html)
    latest = {k: v['d'][-1][0] for k, v in store['series'].items() if v['d']}
    print('metals/index.html %s · latest day %s (oldest latest day: %s %s)' % ('changed' if ch else 'unchanged', max(latest.values()), min(latest, key=latest.get), min(latest.values())))
    for name, (n, states, empty) in sizes.items():
        print('views-%s.json: %d drawings sets, %.0f KB, %d without a chart' % (name, states, n / 1024, empty))


def unpack_store(src):
    """The saved result of read_asset is a JSON list of text blocks; the store is the block wrapped in <untrusted-document-…>."""
    raw = open(src, encoding='utf-8').read()
    try:
        blocks = json.loads(raw)
        texts = [b['text'] for b in blocks if isinstance(b, dict) and 'text' in b] if isinstance(blocks, list) else [raw]
    except Exception:
        texts = [raw]
    for t in texts:
        m = re.search(r'<untrusted-document-[0-9a-f]+>(.*)</untrusted-document-[0-9a-f]+>', t, re.S)
        body = (m.group(1) if m else t).strip()
        if body.startswith('{"') and '"series"' in body[:200000]:
            store = json.loads(body)
            assert len(store['series']) >= 18 and sum(len(v['d']) for v in store['series'].values()) > 60000, 'the store looks incomplete'
            os.makedirs(os.path.dirname(STORE), exist_ok=True)
            json.dump(store, open(STORE, 'w', encoding='utf-8'), separators=(',', ':'), ensure_ascii=False)
            print('store unpacked to %s: %d series, %d prices, updated %s' % (STORE, len(store['series']), sum(len(v['d']) for v in store['series'].values()), store.get('updated')))
            return
    sys.exit('no price store found in %s' % src)


def pointer(asset_id):
    import hashlib
    assert re.fullmatch(r'[0-9a-f]{32}', asset_id), 'the asset id is the 32 characters upload_asset returned as opaque_id'
    old = json.load(open(POINTER, encoding='utf-8')) if os.path.exists(POINTER) else {}
    store = json.load(open(STORE, encoding='utf-8'))
    new = {'note': 'Where the private price store of the Metal prices page is kept: an asset of the desk dashboard on claude.ai (not readable without the owner\'s account). Read it with read_asset(slug, asset, max_bytes=4194304).',
           'slug': 'dd689256-2f48-4076-9098-022dcf904e4c', 'asset': asset_id, 'updated': store.get('updated'),
           'sha256': hashlib.sha256(open(STORE, 'rb').read()).hexdigest(), 'bytes': os.path.getsize(STORE)}
    json.dump(new, open(POINTER, 'w', encoding='utf-8'), indent=1)
    print('tools/metals-store.json now points to %s' % asset_id)
    if old.get('asset') and old['asset'] != asset_id:
        print('old store asset, delete it now with delete_asset: %s' % old['asset'])


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'page' and len(sys.argv) == 3:
        page(sys.argv[2])
    elif cmd == 'merge' and len(sys.argv) == 3:
        merge(sys.argv[2])
    elif cmd == 'store' and len(sys.argv) == 3:
        unpack_store(sys.argv[2])
    elif cmd == 'pointer' and len(sys.argv) == 3:
        pointer(sys.argv[2])
    elif cmd == 'build':
        build()
    else:
        sys.exit(__doc__)
