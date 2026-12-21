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
| `home.tpl.html` | Landing page template. Design changes to the landing page are made here, never in `index.html` (it is rebuilt). |
| `build_home.py` | Builds `index.html` from the copied desk pages and the files above. |
| `build_metals.py`, `metals-page.html`, `metals-store.json` | The full Metal prices page (`/metals/`): the desk dashboard's own page and script (`metals-page.html`), run on a small stand-in for Claude's runtime, drawn at sync time from a price store that is kept private. See "Metal prices page" below. |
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
5. **Build and check.** `python3 tools/build_home.py`, the metals steps below, then `python3 tools/check.py`. Do not push if the check fails.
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

## Metal prices page (`/metals/`, full version since 21 Dec 2026)

The public page shows every chart and figure of the desk's price dashboard (artifact slug in `site-map.json` → `static`).

**What is public and what is not.** The page and its charts are public: the charts are drawings made at sync time, one per
chart and period (`metals/views-d.json` for wide screens, `metals/views-m.json` for phones). The price history is **not**
public: the data providers' terms do not allow handing it on. It is one file, the store, kept as a private file (asset) of the
desk dashboard on claude.ai. `tools/metals-store.json` holds its id. **Never commit a price file; `check.py` refuses it.**

Do this in every full sync, after step 3. Use one new folder for the input files (for example `/tmp/metals-in/`).
A source that fails is left out: its series keeps its last day, and the page shows the date of every price.

1. **Get the store.** `read_asset(slug, id, max_bytes=4194304)` with `slug` and `asset` from `tools/metals-store.json`. The
   result is too long to show and is saved to a file; then `python3 tools/build_metals.py store <that file>`. It unpacks the
   store to `../metals-store/prices.json` (beside the repository, not inside it) and prints how many prices it holds.
   If this step fails, stop the metals part here: the public page stays as it is.
2. **Page.** `db_get(slug, path="files/index.html", as_file=true)`, then `python3 tools/build_metals.py page <saved file>`.
3. **Gold, silver, S&P 500, USD/CNY** (FMP `chart`, from 40 days back to today, save each result to a file):
   `historical-price-eod-full` for `GCUSD` → `gold_fmp.json` and `SIUSD` → `silver_fmp.json` (the volume is needed);
   `historical-price-eod-light` for `^GSPC` → `sp500_fmp.json` and `USDCNY` → `usdcny_fmp.json`.
4. **Miner ETFs and the real yield** (Fiscal.ai `execute_code`, one call, result saved to a file → `etf.json`): for each of
   GDX, GDXJ, SIL, SILJ, COPX, URA, COPJ, NIKL call `fund_prices({ticker, startDate: <30 days back>})` and
   `fund_distributions({ticker})`; log one JSON object `{"GDX": {"prices": [[date, closePrice, volume], ...],
   "dist": [{"amount", "ex": exDate}, ... of the past 13 months]}, ..., "tips": {"rows": [[date, value], ...], "citation",
   "retrieved"}}`. The `tips` rows are `macro_series_observations({areaCode: "US", seriesId: "treasury_real_yield_10_year",
   startDate: <30 days back>})`.
5. **Copper, nickel, uranium and the four minor metals** come from the desk's own small price file: `db_get(slug,
   path="datasets/spot_file")` gives its `source.url` (`/_blob/<id>`), `read_asset(slug, id)` gives the rows. Write only the
   rows that are newer than the store's latest day of that series (`merge` prints "latest day per series") to `spot.json`,
   exactly as they are: `[{"metal", "date", "price", "source"}, ...]`. Copy digits, never round or retype from memory, and
   compare the count that `merge` reports with the rows you wrote. If the desk file has no new copper or nickel row, read the
   Westmetall tables (`...field=LME_Cu_cash`, `...field=LME_Ni_cash`) and write those rows with the source
   `LME cash settlement (Westmetall)`.
   Once a month, when Cameco has published a new month-end (https://www.cameco.com/invest/markets/uranium-price), add it through
   `extra.json`: `{"metal": "uranium", "date": "<last day of the month>", "price": <spot>, "source": "Month-end spot, Cameco
   (UxC/TradeTech avg)"}`. The uranium chart compares month-ends and ends at the latest one.
   `read_asset` of the data set `meta` (same way) → `meta.json` when it changed (long-term uranium price, source-page changes).
6. `python3 tools/build_metals.py merge <folder>` and read its output: it lists every series it changed, every gold or silver
   day it left out as not final, and every distribution it applied.
7. `python3 tools/build_metals.py build` (about a minute; it draws every chart in a headless browser, so python playwright
   with Chromium must be installed). Then `check.py`, commit and push as usual.
8. **Put the store back.** `upload_asset(slug, files=[{"name": "public_page_prices.json", "path": <absolute path of
   ../metals-store/prices.json>}])` (the path must be under the home folder, not `/tmp`). Then
   `python3 tools/build_metals.py pointer <the new opaque_id>`, commit `tools/metals-store.json`, and `delete_asset` the old
   id that the command prints. Never delete any other asset of the dashboard: they are the desk's own price files.
   If the upload fails, do not commit the page either (`git checkout metals tools/metals-store.json`): page and store must
   stay in step.

The rules for what counts as a close are in the header of `build_metals.py`. Two to know:
- **Gold and silver** appear only once FMP shows a traded close (1,000 contracts or more). FMP sometimes shows a bar with
  little or no volume for a day or two; that bar is not stored.
- **COPJ, NIKL and URA** are stored with distributions reinvested. When `merge` reports "history rescaled", update the
  sentence about distributions in `PUBLIC_NOTE` (in `build_metals.py`) so the page names the new distribution.

What the public copy changes against the desk page (list `TEXT` in `build_metals.py`): sentences about live loading and the
owner's FMP allowance, and "Your exposure" becomes "Related companies the desk follows". If `build` prints "wording changed,
not adapted", read the new desk sentence and adapt the list. On the public page a reader can switch periods and views, but
cannot point at a line to read a value or hide a line. Known gap: molybdenum, manganese ore, neodymium and antimony have
no points from 25 Nov to 17 Dec 2026 (their source shows only the current price); the page says so.

## The tab bar is pinned (since 21 Dec 2026)

The private desk pages carry a new two-row tab bar (five groups: Markets, Newsflow, Companies, Experts, Writing).
Chung has **not** released it for chungwin.com. While `"pin_bar": true` stands in `site-map.json`:

- `ingest.py` and `build_metals.py` keep the tab bar of the site's current copy of each page (`sitelib.pin_bar`).
  Everything else on the page is copied as usual.
- If the bar cannot be replaced, the page is **not copied** and `ingest.py` says so ("NOT COPIED"). Report it; do not work around it.
- `check.py` fails if any page of the site carries the new bar. Do not push then.
- Do not add the new desk pages (Companies, Management promises tracker, the Ucore, Denarius and Dakota Gold track
  records, Drill intercepts) to `site-map.json`, and do not set `pin_bar` to false. Only Chung decides that, in a chat.

## Known limits

- The landing page chart still uses its own small file (`prices.json`) and needs all four closes of a day; the Metal prices
  page shows each series up to its own latest day, so the two can differ by a day.
- Landing page chart lines before 17 Dec 2026 were read back from the earlier drawing (about 0.1 percentage point precise).
  Figures shown as numbers are exact closes. From 1 Jan 2027 the chart is built from exact closes only.
