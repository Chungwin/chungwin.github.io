"""Shared helpers: turn a private desk page (a claude.ai artifact) into a public page of chungwin.com.

What publish_html() changes, and nothing else:
  1. Links to other desk pages (https://claude.ai/artifact/<id>) become addresses on this site,
     as listed in tools/site-map.json. A desk page that is not public goes to /not-public/.
  2. Fonts are loaded from this site (/assets/fonts/fonts.css), never from Google.
  3. Links inside the site open in the same tab.
  5. While "pin_bar" is true in tools/site-map.json, the tab bar of the site's current copy is kept (see pin_bar below).
  4. The browser-tab title becomes "<page name> · Chung Huynh" (21 Dec 2026). The page name is the page's
     "tab" in tools/site-map.json if it has one, otherwise the desk page's own title. A page with several
     views in its tab bar (News, Financings, Studies, Entry plans) names the view that is open.
"""
import json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = json.load(open(os.path.join(ROOT, 'tools', 'site-map.json'), encoding='utf-8'))
FONT_LINK = '<link rel="stylesheet" href="/assets/fonts/fonts.css">'


def routes():
    r = {MAP['home_short']: '/'}
    for p in MAP['pages'] + MAP.get('static', []):
        r[p['short']] = '/' + p['path'].strip('/') + '/'
    return r


_ART = re.compile(r'https://claude\.ai/(?:code/)?artifact/([A-Za-z0-9]{12,}|[0-9a-f]{8}-[0-9a-f-]{27})')


SITE_NAME = 'Chung Huynh'
_TITLE = re.compile(r'<title>(.*?)</title>', re.S)
VIEW_TITLE = ('<script id="site-title">(function(){var S=" \\u00b7 %s";function t(){var a=document.querySelector('
              "'nav.dtabs a.dt[data-view][aria-current=page] .dt-w');if(a)document.title=a.textContent+S;}"
              "t();window.addEventListener('hashchange',function(){setTimeout(t,0);});"
              "document.addEventListener('click',function(){setTimeout(t,0);});})();</script>" % SITE_NAME)


def retitle(s, page=None):
    """Browser-tab title for the public page. Safe to run twice."""
    suffix = ' · ' + SITE_NAME
    titles = list(_TITLE.finditer(s[:400000]))
    if not titles:
        return s
    name = (page or {}).get('tab')
    if not name:
        name = re.sub(r'\s+', ' ', titles[-1].group(1)).strip()
        if name.endswith(suffix):
            name = name[:-len(suffix)]
    new = '<title>' + name + suffix + '</title>'
    for m in reversed(titles):
        s = s[:m.start()] + new + s[m.end():]
    if 'a class="dt" data-view=' in s and 'id="site-title"' not in s:
        i = s.rfind('</body>')
        s = s[:i] + VIEW_TITLE + '\n' + s[i:] if i >= 0 else s + VIEW_TITLE
    return s


# 21 Dec 2026 (Chung: "apply it to all pages, tabs and pages that are linked on the tabs. But do not publish it yet on
# chungwin.com"): the private desk pages carry a new two-row tab bar (five groups, a second row for the group's pages).
# The public site keeps its eight-tab bar until Chung says publish. While "pin_bar" is true in tools/site-map.json, a
# copied page whose desk page has the new bar gets the bar of the site's current copy of that page instead.
# To publish the new bar later: set "pin_bar" to false, add the new pages to the map, and delete the rule in check.py.
_BAR = re.compile(r'<style id="desk-tabs-css">.*?</style>\s*(?:<style id="desk-tabs-v3-css">.*?</style>\s*)?'
                  r'<nav class="dtabs".*?</nav>(?:\s*<nav class="dsub".*?</nav>)*', re.S)
NEW_BAR_MARKS = ('desk-tabs-v3-css', 'nav class="dsub"', "The desk's sections")


class BarNotPinned(Exception):
    pass


def has_new_bar(s):
    return any(m in s for m in NEW_BAR_MARKS)


def pin_bar(s, page):
    """Keep the public tab bar. Returns the page with the bar of the site's current copy; raises BarNotPinned when
    the page has the new bar and the current public bar cannot be found (the page must then not be written)."""
    if not MAP.get('pin_bar') or not has_new_bar(s):
        return s
    path = (page or {}).get('path')
    cur = os.path.join(ROOT, path, 'index.html') if path else None
    if not cur or not os.path.exists(cur):
        raise BarNotPinned('no public copy to take the tab bar from')
    old = _BAR.findall(open(cur, encoding='utf-8').read())
    if len(old) != 1 or has_new_bar(old[0]) or len(_BAR.findall(s)) != 1:
        raise BarNotPinned('the tab bar was not found exactly once in the page and in its public copy')
    s = _BAR.sub(lambda m: old[0], s)
    if has_new_bar(s):
        raise BarNotPinned('parts of the new tab bar are left outside the bar')
    return s


def publish_html(s, page=None):
    r = routes()
    by_slug = {p['slug']: '/' + p['path'].strip('/') + '/' for p in MAP['pages'] + MAP.get('static', [])}
    unknown = set()

    def sub(m):
        k = m.group(1)
        if k in r:
            return r[k]
        if k in by_slug:
            return by_slug[k]
        unknown.add(k)
        return '/not-public/'

    s = _ART.sub(sub, s)
    # fonts: drop every Google Fonts tag and @import, add the site's own stylesheet once
    s = re.sub(r'<link[^>]*fonts\.(?:googleapis|gstatic)\.com[^>]*>\s*', '', s)
    s = re.sub(r'@import\s+url\([^)]*fonts\.googleapis\.com[^)]*\)\s*;?', '', s)
    if FONT_LINK not in s:
        s = re.sub(r'(<head[^>]*>)', lambda m: m.group(1) + '\n' + FONT_LINK, s, count=1)

    s = re.sub(r'<meta name="claude:[^>]*>\s*', '', s)  # notes for Claude's own search, not for the public page
    # links inside the site: same tab, no "opens in a new tab" hint
    def a_tag(m):
        t = m.group(0)
        if re.search(r'href="/(?!/)', t):
            t = re.sub(r'\s+target="_blank"', '', t)
            t = re.sub(r'\s+rel="noopener(?: noreferrer)?"', '', t)
            t = re.sub(r'\s+title="(?:Opens in a new tab|Landing page \(opens in a new tab\))"', '', t)
        return t

    s = re.sub(r'<a\b[^>]*>', a_tag, s)
    # the small arrow on a tab meant "opens in a new tab"; on this site tabs open in the same tab
    if 'id="site-fix"' not in s and 'nav class="dtabs"' in s:
        s = s.replace('</head>', '<style id="site-fix">nav.dtabs .dt-x{display:none}</style>\n</head>', 1)
    assert 'fonts.googleapis.com' not in s and 'fonts.gstatic.com' not in s, 'a Google Fonts reference is left'
    s = pin_bar(s, page)
    s = retitle(s, page)
    return s, sorted(unknown)


def write(path, text):
    full = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    old = open(full, encoding='utf-8').read() if os.path.exists(full) else None
    if old != text:
        open(full, 'w', encoding='utf-8').write(text)
        return True
    return False
