from pathlib import Path
import json,html
r=Path(__file__).resolve().parent
def read(n):return json.loads((r/n).read_text())
d=read('density-results.json');deploy=read('deployment.json');private=read('private-verification.json');desktop=read('desktop-regression.json');mobile=read('mobile-test-results.json');supp=read('supplemental-tests.json')
mobile['supplementalResults']=supp['results'];mobile['totalBrowserScenarios']=len(mobile['results'])+len(supp['results']);mobile['supplementalExceptions']=supp['errors'];mobile['legacyBrowserException']={'file':'tests/mobile-ui.browser.cjs:21','reason':'Requires permanent per-cell .mobile-estimate visibility from the superseded player tiles. The brief explicitly moves that evidence into a separate panel. Existing test retained unchanged; compact-grid evidence and selection are covered by the new suite.','resultFile':'legacy-browser-test-results.json'}
(r/'mobile-test-results.json').write_text(json.dumps(mobile,indent=2))
summary={'javascript':{'passed':93,'failed':0,'command':'node --test tests/*.mjs'},'pythonRealClock':{'total':248,'passed':246,'failures':1,'errors':1,'reason':'Two unchanged Oct 22 scheduler fixtures call tonight_date() against Oct 23. Same failures reproduced on the pre-change source.','log':'python-tests-real-clock.log'},'pythonFixtureClock':{'total':248,'passed':248,'failures':0,'command':'/Users/jameslyons/projects/nba-parlay-builder/.venv/bin/python reports/mobile-market-redesign/run_python_tests.py','scope':'Only tonight_date() in the two already clock-mocked scheduler cases; no assertions/test files/backend source modified.'},'browser':{'newScenarios':29,'passed':29,'failed':0,'engines':['Chrome','Playwright desktop WebKit'],'physicalIOSSafari':False,'legacyCardVisibilityAssertion':'Intentional layout conflict; unchanged legacy test fails at .mobile-estimate visibility. See legacy-browser-test-results.json.'},'desktop':{'widths':[1280,1440],'geometry':'Identical for the selected controls, recommendations, sidebar and grid','pixelDiffs':[{'width':c['width'],**c['pixels']} for c in desktop['comparisons']]},'privateHTTPS':{'status':private['status'],'revision':private['revision'],'productionAPIWrites':False}}
(r/'test-summary.json').write_text(json.dumps(summary,indent=2))
(r/'completion.md').write_text(f'''# Courtside mobile market redesign — completed

Deployed October 23, 2026 at 1:34 p.m. ET to https://hoxbox.tail2f7cb5.ts.net:9443/. Asset revision: `{private['revision']}`. The supplied FanDuel screenshots guided interaction and density; Courtside keeps its own visual style.

## Result

- Core Points, Rebounds, Assists and Threes markets are compact accordions. Additional categories remain under Additional markets. Initially collapsed, or restored from explicit URL/history state; one market open at a time.
- Five players preview in each market. See all expands the same grid, without a separate data request or duplicate table. Show fewer restores the preview. Fresh cached boards reopen without fetching; existing refresh/freshness rules remain in force.
- One player per row; a sticky player column stays visible while 80px threshold columns scroll internally. Odds buttons are 72 × 44px. Player rows are typically 56px, with tested long names fitting in two lines and 58px rows. Missing contracts remain empty cells; no replacement price is supplied.
- One odds tap adds/removes; another threshold for the same player/stat replaces it. Different statistics remain selectable. Each player's separate ⓘ panel exposes estimates, break-even, edge, uncertainty, samples, season weighting, warnings and research. Letter markers supplement colour; full marker definitions are in market controls.
- Recommendations show player, milestone, odds, estimated hit, estimated edge and compact evidence status in 104px rows. Add and Details remain separate. The top two show initially; Show all reveals the remaining ranked candidates. No ranking algorithm changed. The filter summary expands to all-four/individual-stat, hit and price controls; defaults remain 70% and −500.
- Compact matchup rail, sportsbook/actions toolbar and data-status details free vertical space. Game roster/status, source and refresh controls remain available. Targets and odds format move into each expanded market's filter details.
- The bottom summary/navigation uses 101px in the 375px fixture (plus a real device's safe-area inset), versus 125px previously. The existing slip is still the only slip/state store: boosts, goals, actual quote override, logging and separate sportsbook drafts are retained. Its modal focus trap, background lock, short-height input reachability, eight-leg scrolling and close control pass.
- Research, touch chart, CSV export, journal, shadow dashboard and real Parlay Lab worker/copy flow remain functional. The 900px breakpoint follows the existing mobile shell and covers small tablets/landscape. Desktop restores the original controls, tabs, table and sidebar.

## Changed files

Production frontend files under `/home/lyonsjx/apps/courtside/web/`:

| File | Purpose |
|---|---|
| `mobile-markets.js` (new) | Accordions, cached presentation, compact evidence, preview/show-all and responsive DOM restoration |
| `mobile-betting.css` (new) | Compact mobile grid, rows, controls and bottom shell |
| `points.js` | Mobile rendering hooks, scope control and cache-aware category switching |
| `app.js` | Preserve history state and pass the UI cache preference |
| `mobile-shell.js` | Preserve market history through navigation and journal close |
| `index.html` | Load the additional stylesheet |

New isolated test: `tests/mobile-market.browser.cjs`. Test/report support scripts are included here. `modified-file-manifest.json` records every before/after hash. All 46 backend Python files and the remaining 21 frontend files checked against the production baseline are byte-identical, including all calculation, model, candidate-pool, optimizer, worker, book, scheduler and settlement modules.

Source workspace: `/Users/jameslyons/projects/courtside-mobile-market-staging-20261023`. The earlier Mac checkout's web source remains a rollback/reference copy. This report is also copied into `/Users/jameslyons/projects/nba-parlay-builder/reports/mobile-market-redesign/`.

## Validation

- 93 existing JavaScript tests pass. A same-input before/after comparison also preserves the full ordered set of five suggested contract IDs and ticket-goal inputs (`ranking-parity.json`).
- 248 Python tests pass with two existing fixture-clock calls aligned to their explicit October 22 fixture. An ordinary real-clock run has 246 passes, one failure and one error: both scheduler fixtures compare their October 22 schedule to October 23. Both also fail on the unchanged pre-redesign source. Logs and the narrowly scoped runner are retained; no existing assertion/test file or production code was changed to hide a failure.
- 29 new browser scenarios pass: 23 main scenarios plus six supplemental checks. Chrome and desktop WebKit cover rendering, selection, cache counts, refresh/failure/loading/empty states, independent drafts, quotes, boost/goal math, local receipt logging, navigation/history/reload, research/chart/export, eight-leg modal accessibility, Lab worker generation/copy and responsive restoration. No JavaScript exceptions.
- The unchanged prior `mobile-ui.browser.cjs` was also run. It stops at its obsolete requirement that every cell permanently show `.mobile-estimate`; the requested compact grid deliberately moves that evidence behind ⓘ. That conflict is recorded in `legacy-browser-test-results.json`; the new tests verify the evidence is accessible in its new location.
- No horizontal document overflow at 320×568, 375×667, 375×812, 390×844, 430×932, 768×1024, 812×375, 1280×800 or 1440×900. A 375×480 short viewport checks keyboard/browser-chrome geometry.
- At 1280 and 1440 widths, measured desktop geometry is identical to the preserved frontend. Screenshots differ by only 46/41 pixels out of 1,152,000/1,296,000, around threshold text shaping after adding the mobile header span. Visual inspection found the same desktop layout. Existing desktop Lab generation, copy-to-slip and category/sidebar interactions pass.
- Screenshots were inspected for collapsed/expanded markets, horizontal scroll, selection, compact/expanded recommendations, player evidence, slip, long names, smallest viewport, tablet, desktop and Lab. FanDuel's five-player market preview and internal threshold scrolling are reproduced as browsing patterns.

## Deployment and protection

The release was uploaded to a separate directory, hashes verified against the staged assets, then atomically exchanged with `web/`. The full previous frontend remains at `{deploy['rollback']}`. No restart was needed: PID 993965 and NRestarts 0 were unchanged. Research remains running, lease owned, no model errors, same configuration version and enabled status; real bet-log count remained 9. The normal background collection process continued.

Private HTTPS checks load the actual deployed assets and execute the real worker while intercepting **all UI API requests into the isolated replay server**. This avoids creating production forecasts while testing. Actual production health was separately read over private HTTPS. All HTML/CSS/JS assets use `Cache-Control: no-store`; the complete module graph shares `{private['revision']}`, including worker imports. Tailscale's existing private 9443→8766 proxy and other listeners were retained. No wagers, production test receipts, public exposure or direct database edits were made.

## Limits

No physical iPhone/Safari session was available. Desktop WebKit plus mobile Chrome emulation and viewport changes cover the tested geometry, but cannot certify real iOS keyboard, dynamic toolbar, safe-area or touch physics. Browser odds/history are recorded fixtures with a frozen pregame clock; they verify UI contracts rather than current market availability or prediction quality. The explicit live-feed outage in the fixture is intentional. The production data/model pipeline is unchanged.

See `before-after.md`, `test-summary.json`, `desktop-regression.json`, `mobile-test-results.json`, `private-verification.json` and `rollback.md` for evidence and recovery.
''')
(r/'before-after.md').write_text(f'''# Density and interaction comparison

Measured with the same recorded FanDuel PTS game at 375×812, fonts loaded, empty draft. These are CSS pixels, not dimensions estimated from the uploaded screenshots.

| Component | Previous | New |
|---|---:|---:|
| First suggested-leg row | {d['before']['suggestionHeight']:.1f}px | {d['after']['suggestionHeight']:.0f}px |
| First player's milestone presentation | {d['before']['playerHeight']:.0f}px | {d['after']['playerHeight']:.0f}px |
| An odds control's height | {d['before']['oddsHeight']:.0f}px | {d['after']['oddsHeight']:.0f}px |
| Combined bottom summary/navigation | {d['before']['bottomShellHeight']:.0f}px | {d['after']['bottomShellHeight']:.0f}px |
| Document width | 375px | 375px |
| Rendered odds tables | 1 | 1 |

The first player presentation is about 90% shorter; a collapsed recommendation is about 63% shorter. This compares the first player's complete old tile group against its new grid row; additional thresholds now require an internal horizontal swipe. The new row exposes multiple players together and keeps the name column fixed. Long names tested at 58px rows with two-line names.

The FanDuel references show five players followed by See all. Courtside now does the same, preserving every offered contract in one table. At 375px, the sticky player column leaves two complete 72px odds buttons and a partial following column as a swipe cue. At 320px, two columns still fit. The whole document remains within the viewport.

The old screenshot's probability text in every large tile is now behind a separate player info button and milestone selector. Suggested legs retain hit chance and edge in the collapsed row; full model evidence is under Details. The filter/ranking explanation is collapsed. This density change does not introduce alternate prices, probability estimates or ranking rules.

Open `report.html` for side-by-side images. Core captures include `comparison-mobile-before.png`, `comparison-mobile-after.png`, `collapsed-markets.png`, `expanded-points.png`, `expanded-rebounds.png`, `horizontal-later-thresholds.png`, `suggested-legs.png`, `expanded-recommendation-evidence.png`, `expanded-player-evidence.png`, `long-player-names.png`, `selected-milestone.png`, `collapsed-betslip.png`, `expanded-betslip.png` and `mobile-lab-results.png` under `screenshots/`.

Desktop geometry compares 13 key regions against the preserved frontend. The two tiny pixel deltas are documented in `desktop-regression.json`; controls, cards, sidebar and table sizes/positions are unchanged.
''')
(r/'rollback.md').write_text('''# Frontend rollback

Previous production assets: `/home/lyonsjx/apps/courtside/.web-rollback-market-20261023/`.

Local baseline: `before-web/` in this report directory. Current full frontend hashes: `release-hashes.json`; changed-file before/after hashes: `modified-file-manifest.json`.

The rollback script checks both directories against their expected hashes, refuses to overwrite a later release, atomically swaps directories, and preserves this new frontend at `/home/lyonsjx/apps/courtside/.web-reverted-market-20261023/`. It changes no backend files or databases and does not restart the service.

Run from the Mac, when rollback is desired:

```sh
ssh hoxbox python3 < /Users/jameslyons/projects/nba-parlay-builder/reports/mobile-market-redesign/rollback_frontend.py
```

Then open https://hoxbox.tail2f7cb5.ts.net:9443/ and reload. The previous frontend receives its original content-derived asset revision and the existing no-store response policy. Read-only health check:

```sh
ssh hoxbox 'systemctl --user show courtside.service -p MainPID -p NRestarts -p ActiveState'
```

Rollback has been prepared and source/hashes checked, but was not executed against the live service.
''')
shots=[('Collapsed markets','collapsed-markets'),('Expanded points · five-player preview','expanded-points'),('Expanded rebounds','expanded-rebounds'),('Later thresholds · sticky names','horizontal-later-thresholds'),('Suggested legs','suggested-legs'),('Full recommendation evidence','expanded-recommendation-evidence'),('Player evidence panel','expanded-player-evidence'),('Long names · all players','long-player-names'),('Selected milestone','selected-milestone'),('Collapsed slip','collapsed-betslip'),('Expanded slip','expanded-betslip'),('Parlay Lab results','mobile-lab-results'),('Smallest viewport','viewport-320x568'),('Tablet','viewport-768x1024'),('WebKit','webkit-evidence'),('Private HTTPS assets','private-live-assets-mobile')]
figures=''.join(f'<figure><a href="screenshots/{s}.png"><img loading="lazy" src="screenshots/{s}.png" alt="{html.escape(c)}"></a><figcaption>{html.escape(c)}</figcaption></figure>' for c,s in shots)
(r/'report.html').write_text(f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · Compact mobile markets</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#f0f5f3;color:#183538;font:15px/1.6 system-ui,sans-serif}}header{{background:#142b32;color:white;padding:28px clamp(20px,5vw,72px)}}main{{max-width:1200px;margin:auto;padding:24px}}h1{{margin:5px 0;font-size:30px;line-height:1.2}}h2{{font-size:21px}}a{{color:#126d57}}header a{{color:#8be2bd}}.tag{{font-size:12px;letter-spacing:1px;color:#9bcdc0}}.stats{{display:flex;gap:12px;flex-wrap:wrap}}.stat{{padding:16px 22px;background:white;border:1px solid #d6e4de;border-radius:9px}}.stat b{{display:block;font-size:25px;color:#126d57}}.compare{{display:grid;grid-template-columns:1fr 1fr;gap:20px;max-width:820px;margin:auto}}figure{{margin:0;min-width:0}}figure img{{display:block;width:100%;height:auto;border:1px solid #d6e4de;border-radius:8px;background:white}}figcaption{{font-size:13px;padding:8px 0 16px}}.gallery{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:20px}}.desktop img{{width:100%;border:1px solid #d6e4de}}.note{{padding:14px 18px;border-left:3px solid #daa76a;background:#fffaf2}}nav{{display:flex;gap:18px;flex-wrap:wrap;margin:20px 0}}@media(max-width:500px){{main{{padding:16px}}.compare{{gap:10px}}h1{{font-size:26px}}}}</style><header><span class="tag">COURTSIDE · MOBILE MARKET REDESIGN · OCT 23, 2026</span><h1>More players. Less scrolling.</h1><p>Compact milestone grids and expandable evidence, guided by your FanDuel references.</p><a href="https://hoxbox.tail2f7cb5.ts.net:9443/">Open Courtside ↗</a></header><main><div class="stats"><div class="stat"><b>536 → 56px</b>player presentation</div><div class="stat"><b>280 → 104px</b>suggested leg</div><div class="stat"><b>29 passed</b>new browser scenarios</div><div class="stat"><b>0 restarts</b>backend uninterrupted</div></div><nav><a href="completion.md">Completion details</a><a href="before-after.md">Before and after</a><a href="test-summary.json">Test results</a><a href="desktop-regression.json">Desktop regression</a><a href="modified-file-manifest.json">Changed files</a><a href="rollback.md">Rollback</a></nav><h2>Same game, same data, same 375px screen</h2><div class="compare"><figure><a href="screenshots/comparison-mobile-before.png"><img src="screenshots/comparison-mobile-before.png" alt="Previous oversized recommendation"></a><figcaption>Before: one suggestion dominates the screen.</figcaption></figure><figure><a href="screenshots/comparison-mobile-after.png"><img src="screenshots/comparison-mobile-after.png" alt="New compact suggestions and player odds grid"></a><figcaption>After: compact suggestions and multiple player rows.</figcaption></figure></div><p>Five-player market previews, horizontal threshold swiping and sticky player names follow the reference interaction. Courtside's estimates stay accessible through a separate info control and Details. Selection, sportsbook drafts, boosts and the optimizer share the existing state and calculation modules.</p><h2>Inspected screens</h2><div class="gallery">{figures}</div><h2>Desktop retained</h2><p>1280px and 1440px comparisons have identical measured layout geometry; tiny threshold-text pixel differences are documented. Existing worker generation, sidebar and copy-to-slip interactions pass.</p><figure class="desktop"><a href="screenshots/desktop-market.png"><img loading="lazy" src="screenshots/desktop-market.png" alt="Desktop controls, suggestions and sidebar"></a><figcaption>Existing desktop layout with six selected legs.</figcaption></figure><h2>Testing and deployment</h2><p>93 JavaScript tests pass. 248 Python tests pass with two existing October 22 fixture-clock calls aligned; the ordinary October 23 run reproduces those two failures on unchanged source. The prior browser script's assertion that every cell permanently displays an estimate conflicts with this redesign and remains unchanged; the new suite verifies the contextual evidence instead.</p><p>29 new browser scenarios pass across Chrome and desktop WebKit. All nine requested phone, tablet, desktop and landscape sizes contain document width. Private HTTPS serves revision <code>{private['revision']}</code> with no-store assets. Backend PID 993965, zero restarts and research configuration remain unchanged.</p><div class="note">No physical iPhone Safari session was available. Viewport/keyboard geometry and WebKit checks cannot certify real iOS toolbar, safe-area or touch behaviour. UI tests use recorded data; all private-site UI API calls were intercepted into isolated replay, with no production test receipts or forecasts.</div></main></html>''')
print('Report generated; 29 new browser checks, 6 changed frontend files')
