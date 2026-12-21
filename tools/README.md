# How chungwin.com is kept up to date

The public site is a plain copy of the private research desk. The desk pages live as private pages on claude.ai
(artifacts) and are updated there by the desk's own scheduled tasks. This folder turns them into the public site.
Nothing here changes a private desk page.

## The pieces

| File | What it does |
|---|---|
| `site-map.json` | Which desk page is published at which address. |
| `ingest.py` | Copies downloaded desk pages into the site: links between desk pages become site addresses, fonts are loaded from this site (never from Google), pages that are not public point to `/not-public/`, the browser-tab title becomes "<page name> · Chung Huynh" (page name = `tab` in `site-map.json`, else the desk page's own title). |
| `prices.json`, `prices.py` | Daily closes for the landing page chart: S&P 500, gold, silver, copper. `prices.py` adds one day. |
| `home-data.json` | The few hand-kept parts of the landing page: the two advice lines per temperature level, and hand-picked headlines. |
| `home.tpl.html`, `metals.tpl.html` | Page templates. Design changes to the landing page are made in `home.tpl.html`, never in `index.html` (it is rebuilt). |
| `build_home.py` | Builds `index.html` and `metals/index.html` from the copied desk pages and the files above. |
| `check.py` | Checks before a push (no private links, no Google fonts, every link exists, disclaimer on every page). |

## One sync run, step by step

1. **Download.** For every page in `site-map.json` → `pages`, read its files with the artifact tool:
   `read_file(slug=<slug>, paths=["index.html", ...the page's "data" files])`. For the news page, the data files are
   `data/deals.json`, `data/entry-plans.json`, `data/meta.json`, `data/studies.json` and `data/news/<YYYY-MM>.json` for every
   month from 2026-01 to the current month (at most 4 MB per call, so split them over several calls).
   Save the tool's result lines (`[Resource from claude-artifacts at artifact://<slug>/<path>] ... saved to <file>`) into one text file.
2. **Copy into the site.** `python3 tools/ingest.py <folder of the saved files> <that text file>`.
   Read its output. "NOT MATCHED" means a file was not recognised: fix the text file and run again.
   "Links to desk pages that are not public" lists pages the public site does not have.
   Add such a page to `site-map.json` (and download it) only if it is a finished reader page of a kind already public:
   an entry plan (`entry-plans/<name>`), an expert or track-record page (`experts/<name>`), a company deep dive (`companies/<name>`).
   Never add working pages (boards, roadmaps, drafts, pilots, price stores, version 1 pages).
3. **Prices.** For every trading day after the last day in `prices.json`, get the four closes and add them:
   `python3 tools/prices.py <date> --sp500 … --gold … --silver … --copper …`.
   Sources: S&P 500 = FMP index close `^GSPC`; gold = FMP `GCUSD` daily close; silver = FMP `SIUSD` daily close
   (skip a bar with volume 0, it is not a real close); copper = LME cash settlement from the Westmetall table
   (https://www.westmetall.com/en/markdaten.php?action=table&field=LME_Cu_cash). Use the dated daily value, never a
   live quote, never an article. If a close is not available yet, leave the day out: a gap is better than a wrong number.
4. **Hand-kept parts** (`home-data.json`). If `build_home.py` stops because the temperature level changed, copy the cash line
   and the miners line for the new level from the Market temperature page. Optional: add up to three `news_manual` lines for
   a takeover or a resource update of the past 7 days that the desk's news page shows (company, one plain line with the key
   number, link to the original release). Studies and financings of US$25M or more appear by themselves.
5. **Build and check.** `python3 tools/build_home.py` then `python3 tools/check.py`. Do not push if the check fails.
6. **Publish.** `git add -A && git commit -m "Site sync <date>: <what changed>" && git push`. After a few minutes open
   https://chungwin.com/ and one changed page and confirm they show the new state.

If one step fails, publish what is correct and report the rest in plain words. Never guess a number to fill a gap.

## Crash watch on the landing page (since 21 Dec 2026)

The landing page shows the S&P 500 and US credit spreads bars of the Market temperature page's Crash watch
(`build_home.py`, function `watch`). The junior-miners line under the dial is not shown on the landing page.

A light run keeps it fresh between the full syncs (scheduled tasks "chungwin.com · crash watch refresh"):

1. Download only the Market temperature page (`index.html` of its slug in `site-map.json`) and copy it in with `ingest.py`.
2. Read the S&P 500 index quote (FMP `quote`, symbol `^GSPC`) and store it: `python3 tools/watch_live.py <price> <timestamp>`.
   Skip this step when the quote's date (New York time) is not today's.
3. `build_home.py`, `check.py`, commit, push.

The quote is shown only while it is newer than the page's last checked close, with its date and time. Credit spreads
change once a day (FRED publishes the ICE BofA index a day late). The crash signal counts checked closes only.

"Latest from the desk" shows ten lines: the lines picked by rule or by hand first, then recent releases from the news
feed whose headline is about a study, a resource, a deal, a financing or drill results. A phone shows six.

## Known limits

- **Metal prices** (`/metals/`) is a short plain page built here. The desk's full price dashboard needs Claude's own
  runtime and cannot be copied as a plain page.
- Chart lines before 17 Dec 2026 were read back from the earlier drawing (about 0.1 percentage point precise).
  Figures shown as numbers are exact closes. From 1 Jan 2027 the chart is built from exact closes only.
