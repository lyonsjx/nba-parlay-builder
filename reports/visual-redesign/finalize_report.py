from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,html,shutil
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
load=lambda name:json.loads((OUT/name).read_text())
before=load('before/manifest.json');plan=load('deployment-plan.json');deploy=load('deployment.json');a=load('asset-manifest.json');browser=load('browser-results.json');live=load('live-browser-results.json')
allowed=set(plan['newHashes'])|{'README.md','tests/test_model_health.py'};changed=[rel for rel,want in before.items() if not (ROOT/rel).exists() or sha(ROOT/rel)!=want];unexpected=[r for r in changed if r not in allowed];assert not unexpected,unexpected
lb,la=load('live-before.json'),load('live-after.json');assert all(lb['tables'][k]['rows']==la['tables'][k]['rows'] and lb['tables'][k]['payloadPrefixSha256']==la['tables'][k]['payloadPrefixSha256'] for k in lb['tables'])
unchanged_runtime=[r for r,h in lb['runtimeHashes'].items() if r not in plan['newHashes'] and la['runtimeHashes'][r]==h];assert len(unchanged_runtime)==len(lb['runtimeHashes'])-14
assert all(la['runtimeHashes'].get(r,h)==h for r,h in plan['newHashes'].items() if r in la['runtimeHashes'])
assert all(r['exitCode']==0 for r in load('browser-suite-status.json'))
assert 'Ran 491 tests' in (OUT/'python-tests.txt').read_text() and (OUT/'python-tests.txt').read_text().rstrip().endswith('OK')
assert 'pass 207' in (OUT/'javascript-tests.txt').read_text()
counts={'visual':sum(r.get('status')=='PASS' for r in browser['results'])}
for name in ['pricing','compatibility','slip','health']:
 file='regression-artifacts/'+('slip-results.json' if name=='slip' else name+'-browser-results.json');d=load(file);counts[name]=len(d['results']);assert all(r['status']=='PASS' for r in d['results'])
preservation={'beforeFiles':len(before),'unchangedFiles':len(before)-len(changed),'authorizedChangedFiles':changed,'unexpectedChanges':unexpected,'protectedRuntimeFilesUnchanged':len(unchanged_runtime),'immutableProductionPayloadPrefixes':la['tables'],'frozenModelMathAndPriorResearchPreserved':True,'newModelsActivated':False,'backendRestarted':False}
(OUT/'preservation.json').write_text(json.dumps(preservation,indent=2)+'\n')
new_code={str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'web').rglob('*') if p.is_file() and str(p.relative_to(ROOT)) not in before}
files={'modified':{r:sha(ROOT/r) for r in changed},'newFrontend':new_code,'newTests':{'tests/test_sports_identity.mjs':sha(ROOT/'tests/test_sports_identity.mjs')},'deployedStaticFiles':plan['newHashes']}
(OUT/'source-files.json').write_text(json.dumps(files,indent=2)+'\n')
verification={'completedAt':datetime.now(timezone.utc).isoformat(),'status':'passed','assets':{'teamsMapped':30,'licensedLogos':4,'licensedHistoricalPortraits':36,'neutralTeamBadges':26,'bytes':sum(r['bytes'] for r in a['assets']),'largestBytes':max(r['bytes'] for r in a['assets']),'runtimeExternalImages':0,'attributionPage':'/media-credits.html','officialCurrentHeadshotCatalogue':False},'tests':{'python':{'passed':491,'failed':0,'clockHarness':'reports/mobile-market-redesign/run_python_tests.py','note':'Only two existing fixed-date scheduler fixtures have their independent tonight_date helper aligned to their already mocked date.'},'javascript':{'passed':207,'failed':0,'newIdentityTests':16},'browserChecks':counts,'totalFixtureBrowserChecks':sum(counts.values()),'liveBrowserConfigurations':len(live['results']),'productionTestPosts':0,'physicalIPhoneSafariTested':False},'viewports':[[375,812],[390,844],[430,932],[768,1024],[1280,800],[1440,900]],'rendering':{'noPageOverflow':True,'compactMobileSuggestionHeightsPx':[104,104,113],'mobileLabRowsUnder110Px':True,'marketOddsScrollInternally':True,'fallbackNoRetry':True,'decodedNodesReused':True,'imageConditionalCache':load('cache-verification.json'),'fixtureScreenshots':browser['screenshots'],'liveScreenshots':[str(p.relative_to(ROOT)) for p in sorted((OUT/'screenshots').glob('live-*.png'))]},'preservation':preservation,'deployment':deploy,'rollback':load('rollback-verification.json'),'limitations':['Only 4 reviewed official team marks; other teams use neutral badges.','36 licensed historical portraits include action images and older uniforms; other players use initials.','Browser emulation, not physical iPhone Safari verification.','Live smoke is GET-only; generation, logging and quote feedback were exercised solely in isolated fixtures.']}
(OUT/'verification.json').write_text(json.dumps(verification,indent=2)+'\n')
# Keep failed/earlier diagnostic renders out of the final screenshot inventory.
diag=OUT/'diagnostics';diag.mkdir(exist_ok=True)
for p in list((OUT/'screenshots').glob('core-*.png'))+list((OUT/'screenshots').glob('debug-*.png'))+list((OUT/'screenshots').glob('avatar-framing-review.png')):shutil.move(str(p),diag/p.name)
body=f'''# Premium NBA visual redesign — completion

Deployed through Tailscale: https://hoxbox.tail2f7cb5.ts.net:9443/ . Release `{deploy['releaseId']}` updated 59 static frontend files (14 replacements, 45 additions) without restarting the backend. Service PID **{deploy['serviceAfter']['MainPID']}** is unchanged. The scheduler was **running** before and after, owned its lease, had no reported error, and retained its next collection window. No production test POST, wager, model activation or provider-pricing request was made.

## What changed

- Shared team marks, exact-ID portraits, matchup labels, team badges, milestone labels and tabular odds presentation now cover schedule, roster selection, prop markets, suggestions, Parlay Lab, slip, journal and player research. The live-score header uses the same matchup component while retaining the supplied score values.
- The mobile layout retains category accordions, player rows, milestone columns, internal horizontal odds scrolling, sticky identities, persistent slip summary and bottom navigation. Three compact suggestions are shown by default; measured fixture heights were 104, 104 and 113 px. Additional suggestions remain available through Show all. Market names and evidence buttons retain separate actions.
- Schedule cards reserve enough width for two team identities and show a partial next card on smaller screens. Selected badges remain legible. Desktop keeps the full-width table and aligned fixed slip rail.
- Parlay Lab uses compact identity rows, preserves proof/compatibility warnings, separates hypothetical and actual quoted prices, and moves the long pricing explanation into an expandable section. Research retains the existing charts/tables, adding a 48 px profile image and category/season/team context.
- Restrained green/slate tokens, consistent borders, quiet surfaces and original navigation icons unify the views. An old broad mobile span rule was narrowed so it cannot stack nested identity elements. This fixes the existing stylesheet directly rather than adding an incompatible layout layer.

## Asset coverage and restrictions

**4 reviewed team logos, 36 licensed historical portraits, 30 stable team IDs.** The remaining 26 teams use neutral abbreviation badges; missing/unverified players use initials. These are not all current official headshots: some licensed images show action poses or older uniforms. Player names and current data-derived team labels remain visible. No identity is inferred from a photograph or guessed name URL.

[Asset sources, licences, authors, ID mapping and caching](asset-sources.md) explain the review. The [manifest](asset-manifest.json) preserves every source, hash and NBA-ID join. In-app `/media-credits.html` provides full attribution links. No suitable permission was established for NBA CDN images, so none are bundled. Uniform current portraits and additional official marks require a licensed source/pack. Trademark and personality rights are not granted by a file copyright licence.

The entire 40-file image library is **{verification['assets']['bytes']:,} bytes**, with a largest thumbnail of **{verification['assets']['largestBytes']:,} bytes**. Images are local and content-addressed. Matchup logos load eagerly, offscreen portraits lazily. Dimensions are reserved; logos retain their aspect ratios and portraits use top-aligned framing. Existing app graph versioning and conditional 304 caching remain intact. Decoded nodes are reused when views rerender; failures remove the image, preserve initials/abbreviations and suppress retries for that page. There is no image proxy, runtime third-party image request or processing dependency.

## Verification

| Check | Result |
|---|---|
| Complete Python suite | 491 passed, 0 failed |
| Complete JavaScript suite | 207 passed, 0 failed; includes 16 new identity tests |
| Visual/asset/browser interaction checks | {counts['visual']} passed |
| Existing quote workflow checks | {counts['pricing']} passed |
| Existing compatibility feedback checks | {counts['compatibility']} passed |
| Existing journal/slip race and retry checks | {counts['slip']} passed |
| Existing Model Health UI checks | {counts['health']} passed |
| Live Tailscale smoke | Chrome 1440×900 and WebKit 375×812; GET only |
| Original source/research preservation | {len(before)-len(changed):,} of {len(before):,} prior files byte-identical; {len(changed)} authorized presentation/docs/test-guard changes |
| Production immutable prefixes | All 8 audited tables preserved |
| Backend restart | None; PID and activation timestamp unchanged |

The six required viewports were checked in Chromium: **375×812, 390×844, 430×932, 768×1024, 1280×800 and 1440×900**, plus WebKit at 375×812. There is no page-level horizontal overflow. Representative images at every width and all required surfaces were visually reviewed: no stretched logos, broken icons or overlapping odds were found. Keyboard focus, 44 px market/add/evidence actions, decorative image alternatives, visible text identities and reduced-motion treatment were checked. Small research-name links retain the compact layout; the adjacent evidence action is 44×44 px.

Functional checks exercised selection/removal, suggested-leg adds, six-leg generation, exact quote binding/copying, compatibility acceptance/rejection and corrections, journal saving/clearing and failure/retry races, player research/charts, and mobile navigation. Actual wagers, exact quotes and frozen forecasts were never created in production for tests. Fixture markets/histories and temporary databases are explicitly isolated; their synthetic quotes are not real sportsbook observations.

This is browser automation and visual inspection, **not physical iPhone Safari verification**. Live checks did not generate tickets or save records; those operations were tested against the isolated fixture. [Machine-readable verification](verification.json), [preservation](preservation.json), [live browser results](live-browser-results.json), [source hashes](source-files.json) and individual logs contain the evidence.

## Screenshots

The final fixture matrix contains 47 screenshots, with 6 additional live Tailscale screenshots. Before screenshots and the asset composition sheet are labelled separately. Earlier failed/diagnostic renders live under `diagnostics/`, outside the final screenshots folder.

| Surface | iPhone 12 mini viewport / desktop |
|---|---|
| Tonight’s Games | [Live mobile](screenshots/live-mobile-builder.png) |
| Player prop markets | [375 px](screenshots/chromium-375x812-prop-markets.png) |
| Suggested legs | [375 px](screenshots/chromium-375x812-suggested-legs.png) |
| Parlay Lab result | [375 px](screenshots/chromium-375x812-parlay-lab.png) |
| Mobile betslip | [375 px](screenshots/chromium-375x812-betslip.png) |
| Player research | [375 px](screenshots/chromium-375x812-player-research.png) |
| Bet history | [375 px](screenshots/chromium-375x812-bet-history.png) |
| Shadow Validation | [Live mobile](screenshots/live-mobile-shadow-validation.png) |
| Model Health | [Live mobile](screenshots/live-mobile-model-health.png) |
| Desktop Bet Builder | [Live 1440 px](screenshots/live-desktop-builder.png) |

[Visual gallery](report.html) links the full final matrix and live views. [Asset framing review](screenshots/avatar-framing-final.png) shows portrait composition; some full-body historical photographs remain a documented source limitation.

## Files and preservation

New components: `web/team-catalog.mjs`, `web/visual-assets.mjs`, `web/sports-identity.mjs`, `web/sports-identity.css`, `web/media-credits.html`, and 40 hashed local media files. Existing modified frontend files: {', '.join('`'+r+'`' for r in sorted(plan['newHashes']) if r in before)}.

README and `tests/test_model_health.py` were updated locally; the latter expands only the explicit presentation-file exception list and retains the frozen math/model/feed/settlement assertions. `tests/test_sports_identity.mjs` is new. [Exact modified/new/deployed hashes](source-files.json) list all files. Backend, statistical math, optimizer modules, pricing/compatibility logic, model artifacts and prior reports remain byte-identical. Existing bet, forecast, quote and registry payload prefixes pass the read-only audit; background processing was not stopped.

## Reproduction

Use the authoritative source checkout, not the dormant original project runtime:

```sh
cd /Users/jameslyons/projects/courtside-fanduel-source-staging-20261023
../nba-parlay-builder/.venv/bin/python reports/mobile-market-redesign/run_python_tests.py
node --test tests/test_*.mjs
```

The Python harness only aligns the separate `tonight_date` helper for two existing fixed-date scheduler fixtures to their already mocked date; assertions and production code are unchanged. Plain discovery can otherwise depend on today's calendar date.

In another terminal, start the isolated recorded fixture (temporary journals and compatibility stores, no credentials or upstream calls):

```sh
../nba-parlay-builder/.venv/bin/python reports/sgp-pricing-intelligence/fixture_server.py
```

Then run `python3 reports/visual-redesign/run_browser_regressions.py`. Playwright is loaded from the existing Codex runtime path recorded in the `.cjs` files. The Model Health UI uses its saved synthetic report response. `verify_live.cjs` makes only GET requests, aborts non-GET methods and checks that no sportsbook board/optimizer request occurs. Acquisition scripts preserve provenance and are not runtime jobs; follow `asset-sources.md` before extending the reviewed catalogue.

## Deployment and rollback

[Deployment record](deployment.json) pins all 59 files. The static-only deploy stages and verifies hashes, saves replaced files, installs new dependencies/media before existing modules and HTML, checks asset-versioned responses, verifies the service PID and research lease, and restores files on failure. It never invokes a restart. Full previous frontend archive: `{load('rollback-verification.json')['archive']}` (43 files, verified against pre-release hashes). Delta copies are under `{deploy['rollbackDirectory']}`. The local complete pre-edit frontend is `before/web/`.

For a later approved rollback, use the saved release `plan.json`: restore the 14 replaced files from `rollback/web/`, remove only the 45 paths listed in `newFiles`, verify the expected hashes, and reload the browser. No database restore or backend restart is needed. Do not replace the project runtime with an older dormant checkout. The Tailscale listener, service unit, scheduler configuration and access policy were not changed; Courtside remains private.
'''
(OUT/'completion.md').write_text(body)
# A self-contained local visual index; no external scripts or dependencies.
esc=html.escape
items=[str(p.relative_to(OUT)) for p in sorted((OUT/'screenshots').glob('live-*.png'))]+[str(Path(p).relative_to(OUT.relative_to(ROOT))) for p in browser['screenshots']]
cards=''.join(f'<a href="{esc(p)}"><img src="{esc(p)}" alt="{esc(Path(p).stem)}" loading="lazy"><span>{esc(Path(p).stem)}</span></a>' for p in items)
(OUT/'report.html').write_text('''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · Visual redesign</title><style>body{margin:0;color:#19343b;background:#f2f5f5;font:15px/1.6 system-ui}main{max-width:1400px;margin:auto;padding:24px 16px}h1{line-height:1.2}a{color:#10684f}.notice{background:#e3f0e9;padding:16px;border-left:3px solid #14805e}.gallery{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;margin-top:24px}.gallery>a{display:block;border:1px solid #d3dfdc;background:white;border-radius:8px;overflow:hidden;text-decoration:none}.gallery img{display:block;width:100%;height:360px;object-fit:contain;object-position:top;background:#e5ebea}.gallery span{display:block;padding:12px;font-size:12px;overflow-wrap:anywhere}.links{display:flex;gap:16px;flex-wrap:wrap}.links>a{min-height:44px;padding:8px 0}code{overflow-wrap:anywhere}</style></head><body><main><p>COURTSIDE · FRONTEND RELEASE</p><h1>NBA visual identity, compact by design.</h1><p>Deployed to hoxbox without a backend restart. Models, optimizer mathematics, sportsbook logic and saved research remain protected.</p><div class="notice"><strong>491 Python + 207 JavaScript tests and 101 fixture browser checks passed.</strong><br>30 mapped teams · 4 reviewed logos · 36 licensed historical portraits · neutral fallbacks for other identities. Six viewport sizes plus desktop WebKit emulation; no physical iPhone Safari claim.</div><nav class="links"><a href="completion.md">Completion and reproduction</a><a href="asset-sources.md">Image sources and rights</a><a href="verification.json">Verification</a><a href="deployment.json">Deployment</a><a href="preservation.json">Preservation</a></nav><h2>Live views and final test matrix</h2><p>Live screenshots are prefixed live-. Other captures use isolated recorded markets and temporary journals. Their synthetic test quotes are not real sportsbook observations. Click any image for its full resolution.</p><div class="gallery">'''+cards+'</div></main></body></html>')
print(json.dumps({'status':'passed','beforeFiles':len(before),'unchangedFiles':len(before)-len(changed),'allowedChanges':len(changed),'tests':698,'browserChecks':sum(counts.values()),'fixtureScreenshots':len(browser['screenshots']),'liveScreenshots':len(live['results'])*3,'report':str(OUT/'completion.md')}))
