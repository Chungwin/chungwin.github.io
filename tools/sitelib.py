"""Shared helpers: turn a private desk page (a claude.ai artifact) into a public page of chungwin.com.

What publish_html() changes, and nothing else:
  1. Links to other desk pages (https://claude.ai/artifact/<id>) become addresses on this site,
     as listed in tools/site-map.json. A desk page that is not public goes to /not-public/.
  2. Fonts are loaded from this site (/assets/fonts/fonts.css), never from Google.
  3. Links inside the site open in the same tab.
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
