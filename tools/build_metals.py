#!/usr/bin/env python3
"""The full Metal prices page of chungwin.com (/metals/), built from the desk's price dashboard.

The desk's dashboard is a Claude "dashboard" page: its own HTML and script, fed by Claude's runtime (dash.*).
On this site the same HTML and script run on a small stand-in for that runtime, fed by one data file that is
kept in this repository: metals/data/prices.json. Nothing loads from another website.

Commands
  python3 tools/build_metals.py page <file>     store the dashboard's page (the text of its files/index.html) as
                                                tools/metals-page.html. <file> is either the saved result of
                                                db_get(path="files/index.html", as_file=true) or plain HTML.
  python3 tools/build_metals.py merge <folder>  add new closes from the files in <folder> to metals/data/prices.json
  python3 tools/build_metals.py build           write metals/index.html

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

STORE = os.path.join(ROOT, 'metals', 'data', 'prices.json')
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
    'A gold or silver day appears only once the data provider shows a final close for it.</li>')

WRAP = """<!doctype html>
<html lang="en" class="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Metal prices · Chung Huynh</title>
<meta name="description" content="Daily prices of gold, silver, copper, nickel, uranium and four minor metals, each next to the shares of its miners and the S&amp;P 500.">
<link rel="icon" href="/favicon.ico">
<link rel="stylesheet" href="/assets/fonts/fonts.css">
<style>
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


def build():
    store = json.load(open(STORE, encoding='utf-8'))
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
    json.dump(store, open(STORE, 'w', encoding='utf-8'), separators=(',', ':'), ensure_ascii=False)
    html = (WRAP.replace('__PAGE__', t.strip()).replace('__VERSION__', re.sub(r'\D', '', store.get('updated', '0')))
            .replace('__YEAR__', str(datetime.date.today().year)))
    html, unknown = publish_html(html, {'tab': 'Metal prices'})
    if unknown:
        print('Links to desk pages that are not public: %s' % ', '.join(unknown))
    ch = write('metals/index.html', html)
    latest = {k: v['d'][-1][0] for k, v in store['series'].items() if v['d']}
    print('metals/index.html %s · %d series, %d prices, latest day %s (oldest latest day: %s %s)' % (
        'changed' if ch else 'unchanged', len(latest), sum(len(v['d']) for v in store['series'].values()), max(latest.values()),
        min(latest, key=latest.get), min(latest.values())))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'page' and len(sys.argv) == 3:
        page(sys.argv[2])
    elif cmd == 'merge' and len(sys.argv) == 3:
        merge(sys.argv[2])
    elif cmd == 'build':
        build()
    else:
        sys.exit(__doc__)
