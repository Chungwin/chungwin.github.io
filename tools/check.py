#!/usr/bin/env python3
"""Checks before the site is pushed. Exit code 1 if anything fails.  Usage: python3 tools/check.py"""
import glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sitelib import MAP, ROOT, has_new_bar
os.chdir(ROOT)
bad = []
pages = sorted(glob.glob('**/index.html', recursive=True)) + ['404.html']
local = set()
for f in pages:
    s = open(f, encoding='utf-8').read()
    if re.search(r'claude\.ai/(?:code/)?artifact/', s): bad.append(f + ': a link to a private claude.ai page is left')
    if 'fonts.googleapis.com' in s or 'fonts.gstatic.com' in s: bad.append(f + ': loads fonts from Google')
    if re.search(r'<(?:script|link|img|iframe)[^>]+(?:src|href)="https?://', s): bad.append(f + ': loads a script, style, image or frame from another site')
    if 'not personal financial advice' not in s and f not in ('404.html', 'not-public/index.html'): bad.append(f + ': the line "Educational research, not personal financial advice" is missing')
    if MAP.get('pin_bar') and has_new_bar(s): bad.append(f + ': carries the new two-row tab bar, which is not public yet ("pin_bar" in tools/site-map.json)')
    if re.search(r'Draft · click dummy', s): bad.append(f + ': draft strip still there')
    for h in re.findall(r'href="(/[^"#?]*)', s): local.add(h)
for h in sorted(local):
    p = h.lstrip('/')
    if not (os.path.isfile(p) or os.path.isfile(os.path.join(p, 'index.html'))): bad.append('link to %s, which does not exist on the site' % h)
for p in MAP['pages']:
    if not os.path.isfile(os.path.join(p['path'], 'index.html')): bad.append('page missing: ' + p['path'])
    for d in p.get('data', []):
        if '<' not in d and not os.path.isfile(os.path.join(p['path'], d)): bad.append('data file missing: %s/%s' % (p['path'], d))
for f in glob.glob('**/*.json', recursive=True):
    try: json.load(open(f, encoding='utf-8'))
    except Exception as e: bad.append('%s is not valid JSON (%s)' % (f, e))
try:
    m = open('metals/index.html', encoding='utf-8').read()
    for w in 'dm':
        v = json.load(open('metals/views-%s.json' % w, encoding='utf-8'))
        miss = [g for g in ('cmpall', 'cmp', 'gt', 'cmpag', 'cmpcu', 'cmpni', 'cmpu', 'cards') if not v.get(g, {}).get('states')]
        if miss: bad.append('metals/views-%s.json: no drawings for %s' % (w, ', '.join(miss)))
    if 'views-' not in m or 'cmpall-chart' not in m: bad.append('metals/index.html is not the full price page (run tools/build_metals.py build)')
    if 'Your exposure' in m: bad.append('metals/index.html: owner-only wording is left')
    if 'prices.json' in m or 'dash.calc(' in m: bad.append('metals/index.html loads the price file or the dashboard script; only drawings may be public')
    if not os.path.isfile('tools/metals-store.json'): bad.append('tools/metals-store.json (where the private price store is kept) is missing')
except Exception as e:
    bad.append('metals page could not be checked (%s)' % e)
# the price history is private: no price file may be in the repository
for f in glob.glob('**/*.json', recursive=True):
    if os.path.basename(f) in ('prices-data.json', 'spot_prices.json') or f.replace(os.sep, '/').startswith('metals/data/') or (os.path.getsize(f) > 300000 and '"series"' in open(f, encoding='utf-8').read(400)):
        bad.append('%s looks like a price history file; it must not be public' % f)
s = open('index.html', encoding='utf-8').read()
if '<!--@' in s: bad.append('index.html: an unfilled part is left')
print('%d pages checked' % len(pages))
if bad:
    print('FAILED:'); [print('  -', b) for b in bad]; sys.exit(1)
print('all checks passed')
