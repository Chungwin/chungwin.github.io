#!/usr/bin/env python3
"""Add or correct one day of closes in tools/prices.json.

Usage:  python3 tools/prices.py 2026-12-18 --sp500 7201.10 --gold 3741.20 --silver 43.905 --copper 11901.50

  sp500   S&P 500 index close (FMP, symbol ^GSPC)
  gold    COMEX gold front-month close, US$/oz (FMP, GCUSD). Skip a bar with volume 0: it is not a real close.
  silver  COMEX silver front-month close, US$/oz (FMP, SIUSD). Same volume rule.
  copper  LME copper cash settlement, US$/t (Westmetall table)
A day is only drawn once all four closes are in. The first day of a new year starts a new chart:
the old file is kept as tools/prices-<year>.json.
"""
import argparse, json, os, shutil
F = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prices.json')
ap = argparse.ArgumentParser(); ap.add_argument('date')
for k in ('sp500', 'gold', 'silver', 'copper'):
    ap.add_argument('--' + k, type=float)
a = ap.parse_args()
P = json.load(open(F))
y = int(a.date[:4])
vals = {k: getattr(a, k) for k in ('sp500', 'gold', 'silver', 'copper') if getattr(a, k) is not None}
if y != P['year']:
    assert len(vals) == 4, 'the first day of a new year needs all four closes'
    shutil.copy(F, F.replace('.json', '-%d.json' % P['year']))
    P = {'year': y, 'base': dict(d=a.date, **vals), 'hist_pct': {}, 'hist_ticks': [], 'hist_last_month': None, 'days': []}
day = next((d for d in P['days'] if d['d'] == a.date), None)
if day is None:
    last = P['days'][-1]['d'] if P['days'] else P['base']['d']
    assert a.date >= last, 'days must be added in order (last day in the file: %s)' % last
    day = {'d': a.date}; P['days'].append(day); P['days'].sort(key=lambda d: d['d'])
day.update(vals)
json.dump(P, open(F, 'w'), indent=0)
print('saved', day, '· complete' if len(day) == 5 else '· still missing: %s' % [k for k in ('sp500', 'gold', 'silver', 'copper') if k not in day])
