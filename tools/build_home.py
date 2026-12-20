#!/usr/bin/env python3
"""Build the landing page (index.html) and the plain Metal prices page (metals/index.html).

Usage:  python3 tools/build_home.py            (writes both pages, prints what it used)

Where each part of the landing page comes from:
  Market temperature   temperature/index.html (level, word, reading date) + tools/home-data.json (the two advice lines per level)
  Metal prices, chart  tools/prices.json (daily closes; add a day with tools/prices.py)
  Coming up for gold   gold-calendar/data/events.json (the next three key dates)
  Latest from the desk news/data/studies.json and news/data/deals.json (past 7 days), plus hand-picked lines in tools/home-data.json
  Entry plans now      news/data/entry-plans.json (price lines) + entry-plans/<id>/data/live.json (last close)
  Who's been right     experts/index.html (the counts on each forecaster's card)
The script never invents a value: a part whose source cannot be read stops the build with an error.
"""
import datetime, html, json, math, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sitelib import ROOT, write

J = lambda p: json.load(open(os.path.join(ROOT, p), encoding='utf-8'))
R = lambda p: open(os.path.join(ROOT, p), encoding='utf-8').read()
E = lambda s: html.escape(str(s), quote=False)
MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
MINUS = '\u2212'


def dm(iso, year=False):
    y, m, d = (int(x) for x in iso[:10].split('-'))
    return '%d %s%s' % (d, MON[m - 1], ' %d' % y if year else '')


def pct(v):
    return ('+' if v >= 0 else MINUS) + '%.1f%%' % abs(v)


def money(v, dec=2):
    return '{:,.{d}f}'.format(v, d=dec)


# ---------- market temperature ----------
def temperature(data):
    t = R('temperature/index.html')
    m = re.search(r'US market dial at ([A-Za-z ]+?) \((\d) of 5\)', t)
    r = re.search(r'Reading of (\d{1,2} [A-Z][a-z]{2}) (\d{4})', t)
    if not m or not r:
        raise SystemExit('temperature: level or reading date not found on temperature/index.html')
    word, lvl = m.group(1), int(m.group(2))
    cols = ['#4FB3A3', '#93BE86', '#CFA451', '#DB8D58', '#E07A5F']
    paths = ['M18.0 130.0A112 112 0 0 1 38.1 65.9L61.1 81.9A84 84 0 0 0 46.0 130.0Z',
             'M40.7 62.4A112 112 0 0 1 93.4 24.2L102.5 50.6A84 84 0 0 0 63.0 79.3Z',
             'M97.4 22.8A112 112 0 0 1 162.6 22.8L154.4 49.6A84 84 0 0 0 105.6 49.6Z',
             'M166.6 24.2A112 112 0 0 1 219.3 62.4L197.0 79.3A84 84 0 0 0 157.5 50.6Z',
             'M221.9 65.9A112 112 0 0 1 242.0 130.0L214.0 130.0A84 84 0 0 0 198.9 81.9Z']
    ang = math.radians(180 - (lvl - 0.5) * 36)
    x2, y2 = 130 + 70 * math.cos(ang), 130 - 70 * math.sin(ang)
    svg = '<svg viewBox="0 0 260 150" class="gauge" role="img" aria-label="Market temperature: level %d of 5, %s">' % (lvl, E(word))
    for i in range(5):
        svg += '<path d="%s" fill="%s" opacity="%s"/>' % (paths[i], cols[i], '1' if i == lvl - 1 else '0.22')
    svg += '<line x1="130" y1="130" x2="%.1f" y2="%.1f" stroke="#ECEEEF" stroke-width="2.5" stroke-linecap="round"/><circle cx="130" cy="130" r="6" fill="#ECEEEF"/></svg>' % (x2, y2)
    adv = data.get('temperature_advice', {}).get(str(lvl))
    if not adv:
        raise SystemExit('temperature: level is now %d (%s) and tools/home-data.json has no advice lines for it. '
                         'Copy the cash line and the miners line for this level from the Market temperature page into "temperature_advice".' % (lvl, word))
    dl = '<dl class="act">' + ''.join('<div><dt>%s</dt><dd>%s</dd></div>' % (E(k), E(v)) for k, v in adv) + '</dl>'
    body = ('<div class="temp">\n<div class="gwrap">%s<div class="gscale"><span>Fear · buy</span><span>Overheated</span></div></div>\n'
            '<div><p class="lvl" style="color:%s">%s<small>%d OF 5</small></p><p class="what">A reading of the US stock market, from 1 (fear: buy) to 5 (overheated: raise cash).</p>\n%s</div>\n</div>'
            % (svg, cols[lvl - 1], E(word), lvl, dl))
    return {'TEMP': body, 'TEMP_DATE': 'Reading of ' + r.group(1)}, 'level %d %s, reading of %s %s' % (lvl, word, r.group(1), r.group(2))


# ---------- prices and the year-to-date chart ----------
SER = [('sp500', 'S&P 500', '#ECEEEF', ' stroke-dasharray="5 4"'), ('copper', 'Copper', '#4FB3A3', ''),
       ('silver', 'Silver', '#9FB3BD', ''), ('gold', 'Gold', '#CFA451', '')]


def series(P):
    """Percent change since the first close of the year, one list per series, plus tick labels."""
    base = P['base']
    days = [d for d in P['days'] if all(k in d for k in ('sp500', 'gold', 'silver', 'copper'))]
    if not days:
        raise SystemExit('prices: tools/prices.json has no day with all four closes')
    out = {k: list(P.get('hist_pct', {}).get(k, [])) for k, *_ in SER}
    ticks = [tuple(t) for t in P.get('hist_ticks', [])]
    n0 = len(out['gold'])
    last_m = P.get('hist_last_month')
    for i, d in enumerate(days):
        for k, *_ in SER:
            out[k].append((d[k] / base[k] - 1) * 100)
        mo = int(d['d'][5:7])
        if last_m is not None and mo != last_m and mo in (1, 4, 7, 10):
            ticks.append((n0 + i, MON[mo - 1]))
        last_m = mo
    return out, ticks, days[-1]


def chart(P, big=False):
    out, ticks, last = series(P)
    n = len(out['gold'])
    lo = min(min(v) for v in out.values()); hi = max(max(v) for v in out.values())
    lo = min(-20, math.floor(lo / 20) * 20); hi = max(20, math.ceil(hi / 20) * 20)
    X0, X1, Y0, Y1 = 36, 420, 10, 180
    fx = lambda i: X0 + (X1 - X0) * (i / (n - 1) if n > 1 else 1)
    fy = lambda v: Y1 - (v - lo) / (hi - lo) * (Y1 - Y0)
    ends = {k: out[k][-1] for k in out}
    label = 'Percent change in %d, from %s to %s: ' % (P['year'], dm(P['base']['d']).replace(' Jan', ' January'), dm(last['d'])) + \
            ', '.join('%s %s' % (nm, pct(ends[k]).replace(MINUS, '-')) for k, nm, *_ in SER)
    s = '<svg viewBox="0 0 520 200" class="ovl" role="img" aria-label="%s">' % html.escape(label)
    step = 20 if hi - lo <= 160 else 40
    v = lo
    while v <= hi + 1e-9:
        y = fy(v)
        s += '<line x1="36" x2="420" y1="%.1f" y2="%.1f" stroke="%s"/><text x="30" y="%.1f" text-anchor="end">%s</text>' % (
            y, y, '#4A5761' if v == 0 else '#222A30', y + 3.5, '0%' if v == 0 else ('+' if v > 0 else MINUS) + '%d%%' % abs(v))
        v += step
    s += '<text x="36.0" y="196" text-anchor="start">Jan</text>'
    for i, t in ticks:
        if 0 < i < n - 12:
            s += '<text x="%.1f" y="196" text-anchor="middle">%s</text>' % (fx(i), t)
    s += '<text x="420.0" y="196" text-anchor="end">%s</text>' % dm(last['d'])
    for k, nm, col, dash in SER:
        pts = ' '.join('%.1f,%.1f' % (fx(i), fy(v)) for i, v in enumerate(out[k]))
        s += '<polyline points="%s" fill="none" stroke="%s" stroke-width="1.6" stroke-linejoin="round"%s/><circle cx="420.0" cy="%.1f" r="3" fill="%s"/>' % (pts, col, dash, fy(ends[k]), col)
    # end labels, pushed apart so they never overlap
    lab = sorted(((fy(ends[k]) + 4, k, nm, col) for k, nm, col, _ in SER))
    ys = [l[0] for l in lab]
    for i in range(1, len(ys)):
        ys[i] = max(ys[i], ys[i - 1] + 13)
    over = ys[-1] - 186
    if over > 0:
        ys = [y - over for y in ys]
        for i in range(len(ys) - 2, -1, -1):
            ys[i] = min(ys[i], ys[i + 1] - 13)
    for y, (_, k, nm, col) in zip(ys, lab):
        s += '<text class="el" x="429" y="%.1f" fill="%s">%s %s</text>' % (y, col, E(nm), pct(ends[k]))
    s += '</svg>'
    key = '<p class="ovk">' + ''.join('<span><i style="background:%s"></i>%s <b>%s</b></span>' % (col, E(nm), pct(ends[k]))
                                      for _, k, nm, col in sorted(lab, key=lambda l: -ends[l[1]])) + '</p>'
    return s, key, last, ends


def metals(P):
    svg, key, last, ends = chart(P)
    px = lambda v, d: '{:,.{d}f}'.format(v, d=d)
    prow = ('<div class="prow"><span><em><i style="background:#CFA451"></i>Gold</em><b>US$%s</b><small>/oz</small></span>'
            '<span><em><i style="background:#9FB3BD"></i>Silver</em><b>US$%s</b><small>/oz</small></span>'
            '<span><em><i style="background:#4FB3A3"></i>Copper</em><b>US$%s</b><small>/t</small></span></div>'
            % (px(last['gold'], 2), px(last['silver'], 2), px(last['copper'], 2)))
    head = ('<p class="ovh">Metals against the S&amp;P 500, year to date <span>%% change in %d, all starting at 0%% on the first close of the year (%s)</span></p>'
            % (P['year'], dm(P['base']['d'])))
    return {'PROW': prow, 'CHART': head + svg + key, 'CLOSE_DATE': 'Closes of ' + dm(last['d']),
            'CLOSE_DATE_Y': 'Closes of ' + dm(last['d'], True)}, last, ends


# ---------- gold calendar ----------
def calendar(today):
    ev = J('gold-calendar/data/events.json')['events']
    up = sorted((e for e in ev if e.get('key') and (e.get('end') or e['start']) >= today), key=lambda e: e['start'])[:3]
    if not up:
        raise SystemExit('calendar: no upcoming key date in gold-calendar/data/events.json')
    li = ''
    for e in up:
        s, en = e['start'], e.get('end')
        y, m, d = (int(x) for x in s.split('-'))
        day, small, cls = str(d), '', ''
        if en and en != s:
            y2, m2, d2 = (int(x) for x in en.split('-'))
            if (y2, m2) == (y, m) and d2 - d <= 3:
                day, cls = '%d\u2013%d' % (d, d2), ' class="rg"'
            else:
                small = '<small>to %d %s</small>' % (d2, MON[m2 - 1])
        li += ('<li class="ge"><div class="gd"><b%s>%s</b><span>%s</span>%s</div><div class="gb"><div class="gt"><span>%s</span><em class="gf">%s</em></div>\n'
               '<p><i class="up" aria-hidden="true">▲</i><span><b>Good for gold:</b> %s</span></p><p><i class="dn" aria-hidden="true">▼</i><span><b>Bad:</b> %s</span></p></div></li>'
               % (cls, day, MON[m - 1], small, E(e['title']), E(str(e.get('firm', '')).capitalize()), E(e['good']), E(e['bad'])))
    return {'GCAL': '<ul class="gcal">' + li + '</ul>'}, [e['title'] for e in up]


# ---------- latest from the desk ----------
CCY = {'USD': 'US$', 'CAD': 'C$', 'AUD': 'A$', 'GBP': '£', 'EUR': '€'}
KIND = {'study': ('st', 'Study'), 'financing': ('fi', 'Financing'), 'deal': ('de', 'Deal'), 'resource': ('re', 'Resource')}


def first_url(x):
    if isinstance(x, str):
        return x if x.startswith('http') else None
    if isinstance(x, dict):
        for k in ('url', 'u', 'link', 'href'):
            if isinstance(x.get(k), str) and x[k].startswith('http'):
                return x[k]
        for v in x.values():
            u = first_url(v) if isinstance(v, (dict, list)) else None
            if u:
                return u
    if isinstance(x, list):
        for v in x:
            u = first_url(v)
            if u:
                return u
    return None


def news(data, today):
    t = datetime.date.fromisoformat(today)
    since = (t - datetime.timedelta(days=7)).isoformat()
    rows = []
    for m in data.get('news_manual', []):
        if m['d'] >= since:
            rows.append((m['d'], 0, m['kind'], m['company'], m['text'], m['url']))
    for s in J('news/data/studies.json')['studies']:
        if since <= s['date'] <= today and s.get('npv_at') is not None:
            u = first_url(s.get('src'))
            if not u:
                continue
            txt = '%s %s: after-tax NPV %s%s%s at %s%%' % (re.sub(r'\s*\(.*?\)', '', s['project']), re.sub(r'\s*\(.*?\)', '', s['study']),
                                                         s['npv_ccy'], money(s['npv_at'], 1).rstrip('0').rstrip('.'), s.get('npv_unit') or '', ('%g' % s['npv_rate']))
            rows.append((s['date'], 1, 'study', s['company'], txt, u))
    for d in J('news/data/deals.json'):
        usd = d.get('amount_usd') or (d['amount'] if d.get('currency') == 'USD' else None)
        if not (since <= d['first_date'] <= today) or not usd or usd < 25e6 or d.get('in_totals') is False:
            continue
        u = first_url(d.get('events')) or first_url(d.get('checked'))
        if not u or '(' in d['issuer']:
            continue
        amt = '%s%sM' % (CCY.get(d['currency'], d['currency'] + ' '), money(d['amount'] / 1e6, 1).rstrip('0').rstrip('.'))
        g = d.get('instrument_group', '')
        txt = {'Equity placement': 'raises %s in a share placement', 'Debt': 'agrees a %s debt facility',
               'Stream / royalty': 'agrees a %s stream or royalty deal', 'Strategic investment': 'agrees a %s strategic investment'}.get(g, 'agrees a %s financing') % amt
        rows.append((d['first_date'], 2, 'financing', d['issuer'], txt, u))
    rows.sort(key=lambda r: (r[0], -r[1]), reverse=True)
    seen, out = set(), []
    for r in rows:
        if r[3] in seen:
            continue
        seen.add(r[3]); out.append(r)
        if len(out) == 6:
            break
    if not out:
        return {'NEWS': '<p class="nw" style="display:block">No study, larger financing or deal in the past seven days.</p>'}, 0
    h = ''
    for d, _, kind, co, txt, u in out:
        cls, lab = KIND[kind]
        h += ('<a class="nw" href="%s" target="_blank" rel="noopener"><time>%s</time><span class="nt %s">%s</span><span class="nx"><b>%s</b> %s</span><span class="na" aria-hidden="true">↗</span></a>'
              % (html.escape(u), dm(d), cls, lab, E(co), E(txt)))
    return {'NEWS': h}, len(out)


# ---------- entry plans ----------
def plans():
    h, used = '', []
    for p in J('news/data/entry-plans.json')['plans']:
        z = re.search(r'Cheap below ([A-Z]{0,2}[$€£])([\d.]+).*?fair to start up to [A-Z]{0,2}[$€£]([\d.]+)', p['zones'])
        if not z:
            raise SystemExit('plans: price lines not readable for ' + p['id'])
        cur, l1, l2 = z.group(1), float(z.group(2)), float(z.group(3))
        dec = max(len(z.group(2).split('.')[-1]), 2)
        price, pdate = float(re.sub(r'[^\d.]', '', p['price'])), p['price_date']
        lp = os.path.join(ROOT, 'entry-plans', p['id'], 'data', 'live.json')
        tick = p['ticker']
        if os.path.exists(lp):
            lv = json.load(open(lp, encoding='utf-8'))['live']
            if lv.get('price') and lv.get('price_date', '') >= pdate:
                price, pdate = float(lv['price']), lv['price_date']
        pd_ = len(('%r' % price).split('.')[-1])
        ptxt = cur + '{:.{d}f}'.format(price, d=max(2, min(3, pd_)))
        a, b = 0.6 * l1, 1.4 * l2
        pos = lambda v: max(0.0, min(100.0, (v - a) / (b - a) * 100))
        if price < l1:
            zc, zl, zlong = 'z-c', 'Cheap', 'Cheap'
        elif price <= l2:
            zc, zl, zlong = 'z-f', 'Fair to start', 'Fair to start'
        else:
            zc, zl, zlong = 'z-w', 'Above the line · wait for an event', 'Above the line, wait for an event'
        f = lambda v: cur + '{:.{d}f}'.format(v, d=dec)
        h += ('<a class="plan row" href="/entry-plans/%s/"><div class="plan-h"><div><span class="plan-n">%s</span><span class="plan-t">%s · %s</span></div><div class="plan-p"><b>%s</b><span>close %s</span></div></div>\n'
              '<div class="zbar" role="img" aria-label="%s: %s, %s. Cheap below %s, fair to start up to %s"><span class="zc" style="width:%.1f%%"></span><span class="zf" style="width:%.1f%%"></span><span class="zw" style="flex:1"></span><i style="left:%.1f%%"></i></div>\n'
              '<div class="zlab"><span style="left:%.1f%%">%s</span><span style="left:%.1f%%">%s</span></div>\n'
              '<div class="plan-z"><span class="pill %s">%s</span></div></a>'
              % (p['id'], E(p['company']), E(tick), E(p['metal']), ptxt, dm(pdate), E(p['company']), ptxt, zlong, f(l1), f(l2),
                 pos(l1), pos(l2) - pos(l1), pos(price), pos(l1), f(l1), pos(l2), f(l2), zc, zl))
        used.append('%s %s (%s)' % (p['company'], ptxt, dm(pdate)))
    return {'PLANS': h}, used


# ---------- experts ----------
EXP = [('el-erian', 'Mohamed El-Erian', '/experts/el-erian/'), ('niles', 'Dan Niles', '/experts/dan-niles/'),
       ('lee', 'Tom Lee', '/experts/tom-lee/'), ('rule-track', 'Rick Rule', '/experts/rick-rule/')]


def experts():
    t = R('experts/index.html')
    h, used, dates = '', [], []
    for cid, name, href in EXP:
        m = re.search(r'<article class="card" id="%s">(.*?)</article>' % re.escape(cid), t, re.S)
        if not m:
            raise SystemExit('experts: card "%s" not found on experts/index.html' % cid)
        c = m.group(1)
        n = [int(x) for x in re.findall(r'<b>(\d+)</b>\s*(?:right|partly|wrong|open)', c)]
        if len(n) != 4:
            raise SystemExit('experts: the four counts were not readable for ' + name)
        r, p, w, o = n
        sc, tot = r + p + w, r + p + w + o
        d = re.search(r'scored (\d{1,2} [A-Z][a-z]{2} \d{4})', c)
        if d:
            dates.append(d.group(1))
        h += ('<a class="ex row" href="%s"><div class="ex-h"><div><span class="ex-n">%s</span><span class="ex-w">%d calls scored · %d still open</span></div><div class="ex-r"><b>%d%%</b><span>right</span></div></div>\n'
              '<div class="exbar" role="img" aria-label="%d right, %d partly, %d wrong, %d open"><span style="width:%.1f%%;background:#4FB3A3"></span><span style="width:%.1f%%;background:#CFA451"></span><span style="width:%.1f%%;background:#E07A5F"></span></div>\n'
              '<div class="ex-c"><span><i style="background:#4FB3A3"></i>%d right</span><span><i style="background:#CFA451"></i>%d partly</span><span><i style="background:#E07A5F"></i>%d wrong</span><span><i style="background:#334049"></i>%d open</span></div></a>'
              % (href, E(name), sc, o, round(r / sc * 100) if sc else 0, r, p, w, o, r / tot * 100, p / tot * 100, w / tot * 100, r, p, w, o))
        used.append('%s %d/%d/%d/%d' % (name, r, p, w, o))
    ds = sorted(set(dates), key=lambda s: datetime.datetime.strptime(s, '%d %b %Y'))
    when = ds[0] if len(ds) == 1 else '%s to %s' % (ds[0], ds[-1]) if ds else 'the dates on the Experts page'
    note = 'Scored on %s. "%% right" = fully right calls as a share of scored calls; partly right counts as not right.' % when
    return {'EXPERTS': h, 'EXPERTS_NOTE': note}, used


def main():
    data = J('tools/home-data.json')
    P = J('tools/prices.json')
    today = os.environ.get('SITE_TODAY') or datetime.date.today().isoformat()
    parts, log = {}, []
    for fn, args in ((temperature, (data,)), (metals, (P,)), (calendar, (today,)), (news, (data, today)), (plans, ()), (experts, ())):
        res = fn(*args)
        parts.update(res[0]); log.append('%s: %s' % (fn.__name__, res[1] if fn is not metals else 'closes of %s' % res[1]['d']))
    tpl = R('tools/home.tpl.html')
    missing = [k for k in re.findall(r'<!--@(\w+)-->', tpl) if k not in parts]
    if missing:
        raise SystemExit('template asks for parts the build does not make: %s' % missing)
    page = re.sub(r'<!--@(\w+)-->', lambda m: parts[m.group(1)], tpl)
    assert page.count('<div') == page.count('</div>'), 'unbalanced <div> in the built page'
    ch = write('index.html', page)
    mt = R('tools/metals.tpl.html')
    mpage = re.sub(r'<!--@(\w+)-->', lambda m: parts[m.group(1)], mt)
    ch2 = write('metals/index.html', mpage)
    print('\n'.join(log))
    print('index.html %s · metals/index.html %s' % ('changed' if ch else 'unchanged', 'changed' if ch2 else 'unchanged'))


if __name__ == '__main__':
    main()
