#!/usr/bin/env python3
"""Store the newest S&P 500 quote for the landing page's Crash watch (tools/watch-live.json).

Usage:  python3 tools/watch_live.py <price> <unix timestamp of the quote> [source]
        e.g. python3 tools/watch_live.py 7301.33 1797630032 FMP

Both values are copied from the quote exactly as the data provider returned them, never typed from memory.
The script refuses a quote that is older than 4 days, lies in the future, or is more than 15% away from the
last stored S&P 500 close in tools/prices.json (a likely reading error). build_home.py shows the quote on the
S&P 500 bar only while it is newer than the last checked close on the Market temperature page, always with
its date and time. It never sets off the crash signal: the signal counts checked closes only.
"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sitelib import ROOT

price, ts = float(sys.argv[1]), int(float(sys.argv[2]))
src = sys.argv[3] if len(sys.argv) > 3 else 'FMP'
now = time.time()
if ts > now + 300 or ts < now - 4 * 86400:
    raise SystemExit('quote time %d is in the future or older than 4 days: nothing stored' % ts)
days = [d for d in json.load(open(os.path.join(ROOT, 'tools', 'prices.json'), encoding='utf-8'))['days'] if 'sp500' in d]
if days and abs(price / days[-1]['sp500'] - 1) > 0.15:
    raise SystemExit('price %s is more than 15%% away from the last stored close %s (%s): nothing stored'
                     % (price, days[-1]['sp500'], days[-1]['d']))
p = os.path.join(ROOT, 'tools', 'watch-live.json')
new = {'sp500': {'price': price, 'ts': ts, 'source': src}}
old = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None
if old == new:
    print('unchanged')
else:
    json.dump(new, open(p, 'w', encoding='utf-8'))
    print('stored S&P 500 %s at %d (%s)' % (price, ts, src))
