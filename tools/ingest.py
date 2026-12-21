#!/usr/bin/env python3
"""Copy downloaded desk pages into the site.

Usage:  python3 tools/ingest.py <folder with the downloaded files> [log.txt]

The files are the ones the artifact tool saves when a page is read with read_file(paths=[...]).
Each file is matched to its page in one of two ways:
  a) log.txt (best): the tool's own result lines, pasted as they came, e.g.
       [Resource from claude-artifacts at artifact://<slug>/<path>] ... saved to /tmp/.../blob-xyz.html
  b) by content: an HTML page by its <title>, a data file by its shape.
     An entry plan's data/extra.json has no name inside, so it is matched to the data/live.json
     that was saved in the same call (same number in the file name).
Nothing is published here; this only writes files into the repository.
"""
import glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sitelib import MAP, ROOT, publish_html, write, BarNotPinned

PAGES = MAP['pages']
BY_SLUG = {p['slug']: p for p in PAGES}


def page_for_title(t):
    t = re.sub(r'\s+', ' ', t).strip()
    best = None
    for p in PAGES:
        if t == p['title'] or t.startswith(p['title']):
            if best is None or len(p['title']) > len(best['title']):
                best = p
    return best


def main():
    src = sys.argv[1]
    log = sys.argv[2] if len(sys.argv) > 2 else None
    plan = {}  # file -> (page, relative path)
    if log:
        for m in re.finditer(r'artifact://([0-9a-f-]{36})/(\S+?)\]\s.*?saved to (\S+)', open(log, encoding='utf-8').read()):
            slug, rel, f = m.groups()
            if slug in BY_SLUG and os.path.exists(f):
                plan[f] = (BY_SLUG[slug], rel)
    files = sorted(glob.glob(os.path.join(src, '*.html')) + glob.glob(os.path.join(src, '*.json')))
    live_by_call = {}
    pending_extra = []
    for f in files:
        if f in plan:
            continue
        if f.endswith('.html'):
            head = open(f, encoding='utf-8').read(400000)
            m = re.search(r'<title>(.*?)</title>', head, re.S)
            p = page_for_title(m.group(1)) if m else None
            if p:
                plan[f] = (p, 'index.html')
            continue
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        news = next(p for p in PAGES if p['path'] == 'news')
        call = re.search(r'blob-(\d+)-', os.path.basename(f))
        call = call.group(1) if call else None
        if isinstance(d, list) and d and isinstance(d[0], dict) and 'issuer' in d[0]:
            plan[f] = (news, 'data/deals.json')
        elif isinstance(d, dict) and 'm' in d and 'items' in d:
            plan[f] = (news, 'data/news/%s.json' % d['m'])
        elif isinstance(d, dict) and 'plans' in d:
            plan[f] = (news, 'data/entry-plans.json')
        elif isinstance(d, dict) and 'studies' in d:
            plan[f] = (news, 'data/studies.json')
        elif isinstance(d, dict) and 'as_of' in d and 'scope' in d:
            plan[f] = (news, 'data/meta.json')
        elif isinstance(d, dict) and 'events' in d and 'meta' in d:
            plan[f] = (next(p for p in PAGES if p['path'] == 'gold-calendar'), 'data/events.json')
        elif isinstance(d, dict) and 'live' in d and 'id' in d:
            p = next((p for p in PAGES if p['path'] == 'entry-plans/' + d['id']), None)
            if p:
                plan[f] = (p, 'data/live.json')
                live_by_call[call] = p
        elif isinstance(d, dict) and 'stage' in d and 'claims' in d:
            pending_extra.append((f, call))
    for f, call in pending_extra:
        # the two files of one call differ by at most a few milliseconds in their name
        near = [c for c in live_by_call if c and call and abs(int(c) - int(call)) <= 5]
        if len(near) == 1:
            plan[f] = (live_by_call[near[0]], 'data/extra.json')

    changed, seen, unknown_links, not_copied = [], set(), {}, []
    for f, (p, rel) in sorted(plan.items(), key=lambda kv: kv[0]):
        # if a page was downloaded twice, the later file (sorted last) wins
        dest = os.path.join(p['path'], rel)
        text = open(f, encoding='utf-8').read()
        if rel.endswith('.html'):
            try:
                text, unk = publish_html(text, p)
            except BarNotPinned as e:
                # the desk page has the new tab bar, which is not public yet: keep the site's copy as it is
                not_copied.append('%s (%s)' % (dest, e))
                continue
            if unk:
                unknown_links[p['path']] = unk
        else:
            json.loads(text)
            if 'claude.ai/artifact' in text:
                text, unk = publish_json(text)
        if write(dest, text):
            changed.append(dest)
        seen.add(dest)
    unmatched = [os.path.basename(f) for f in files if f not in plan]
    print('files read: %d · pages and data files written: %d · changed: %d' % (len(files), len(seen), len(changed)))
    for c in changed:
        print('  changed', c)
    if not_copied:
        print('NOT COPIED, the public copy stays as it was (the new tab bar is not public yet and could not be replaced):')
        for n in not_copied:
            print('  ', n)
    if unmatched:
        print('NOT MATCHED (nothing written for these):', unmatched)
    if unknown_links:
        print('Links to desk pages that are not public (now point to /not-public/):')
        for k, v in unknown_links.items():
            print('  ', k, v)
    missing = [p['path'] for p in PAGES if os.path.join(p['path'], 'index.html') not in seen]
    if missing:
        print('Pages in the map with no new download in this run (the copy in the site stays as it was):', missing)


def publish_json(text):
    from sitelib import routes, _ART
    r = routes()
    unk = set()

    def sub(m):
        if m.group(1) in r:
            return r[m.group(1)]
        unk.add(m.group(1))
        return '/not-public/'
    return _ART.sub(sub, text), sorted(unk)


if __name__ == '__main__':
    main()
