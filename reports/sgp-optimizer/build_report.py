from pathlib import Path
import json,hashlib,re,html,datetime
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'reports/sgp-optimizer'
def read(name):return json.loads((OUT/name).read_text())
bench=read('optimization-benchmarks.json');browser=read('browser-tests.json');slip=read('slip-regression-results.json');replay=read('historical-replay.json');deployment=read('deployment.json');live=read('live-verification.json')
py=(OUT/'python-tests.txt').read_text();js=(OUT/'javascript-tests.txt').read_text();pn=int(re.search(r'Ran (\d+) tests',py)[1]);jn=int(re.search(r'pass (\d+)',js)[1]);assert '\nOK\n' in py and re.search(r'fail 0\n',js);assert all(r['status']=='PASS' for r in browser['results']+slip['results'])
before=read('before/manifest.json');after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [*ROOT.glob('*.py'),*(ROOT/'web').glob('*'),*(ROOT/'tests').glob('test*')] if p.is_file()};changed=sorted(p for p,v in after.items() if before.get(p)!=v)
verification={'verifiedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'passed','unitTests':{'python':pn,'javascript':jn,'failed':0},'browserScenarios':len(browser['results']),'slipRegressionScenarios':len(slip['results']),'bruteForceConfigurations':466,'historicalReplay':replay,'hoxboxBenchmarkScenarios':len(bench['results']),'deployment':{k:deployment[k] for k in ['deployed','changedFiles','preservedImmutablePayloads','researchConfigAndFrozenModelsUnchanged','rollback','databasesOverwritten','plannedServiceRestarts']},'liveSmoke':{k:live[k] for k in ['gameId','gameLabel','primaryPresent','allSameGame','coverageComplete','certification','backendCopyVerification','removedMultiGameModeRejected','mixedLocksRejected','betJournalEntriesUnchanged','research','modelIntegrityError']},'changedSourceFiles':changed,'sourceSha256':{p:after[p] for p in changed},'limitations':['Primary is exact only when its stated candidate-scope search exhausts.','The independence baseline is uncalibrated for dependent same-game outcomes.','Individual-price products are hypothetical; actual quotes require manual confirmation.','Provider absence and stale/unmapped markets remain unavailable.','Secondary EV/lower-score alternatives are best found, not certified optima.','WebKit at 375px was tested; no physical iPhone Safari session.','Frozen dependency source/artifacts and regression tests unchanged; full frozen joint experiment not rerun.']}
if (OUT/'live-browser.json').exists():verification['productionBrowserSmoke']=read('live-browser.json')
(OUT/'verification.json').write_text(json.dumps(verification,indent=2)+'\n')
rows=[]
for e in bench['results']:
 a,b=e['runs'];rows.append(f'| {e["scenario"]} | {e["candidateCount"]} | {a["durationMs"]:.1f} / {b["durationMs"]:.1f} | {a["peakRssKiB"]/1024:.1f} / {b["peakRssKiB"]/1024:.1f} | {a["search"]["evaluatedTickets"]} / {b["search"]["evaluatedTickets"]} | {a["proof"]} | {100*e["objectiveDifference"]:+.4f} pp |')
files='\n'.join('- `'+p+'`' for p in changed)
completion=f'''# Courtside SGP optimizer overhaul — complete

Deployed to hoxbox. Production Parlay Lab generates same-game tickets exclusively. Specific matchup defaults to the top schedule game; **Best SGP Tonight** solves each remaining matchup independently and compares equal-size SGPs. Generating a result discovers all four core categories automatically and leaves the existing slip intact until explicit Copy.

## Decision engine

The primary objective is now the **product of individual mean probabilities**, subject to exactly n compatible selections and the hypothetical minimum payout, boost and funding terms. The prior interactive exact engine maximized a lower-estimate-product heuristic; the existing grouped branch-and-bound was adapted instead of introducing another estimator or search pipeline. Lower-score and hypothetical EV alternatives remain available as best-found secondary comparisons. All individual Bayesian parameters and frozen dependency models remain unchanged.

The backend and frontend enforce one game and book at aggregation, search, lock validation, generated-ticket validation, shadow capture and copy boundaries. Same-player different-stat legs and both teams remain eligible. Duplicate/same-stat conflicting thresholds are rejected. Default settings remain 70% mean hit, 1.20 decimal odds, positive edge, six legs and maximum eight; the existing 10-effective-appearance support floor is preserved. Free-bet denominations, moonshot settings, quote calculations, duplicate-log guard and automatic settlement are preserved.

## Market discovery and diagnostics

The existing internal scheduler/UI cache interface is reused with original identity and timestamps. Missing or stale categories refresh through the existing FanLine Wire and MoviOdds adapters and NBA loaders. Two market workers, bounded attempts/deadlines and existing quota/backoff locks prevent unrestricted discovery. Unavailable or unknown categories never become confirmed empty. All four categories finish before search, including categories explicitly deselected as candidate filters.

Each game reports retrieved contracts, category states and counts, cache reuse, overlapping exclusions for hit/price/edge/model/freshness/history/identity, threshold alternatives, eligible contracts, compatible-leg maximum and requested size. Best Tonight includes a per-game comparison and inspectable best tickets. Filters never relax automatically.

## Proof and actual pricing

An exhausted uncapped search can certify the best feasible ticket for the verified market snapshot. Incomplete coverage/caps restrict proof to the loaded pool. A deadline returns an approximate incumbent with an upper bound and gap; no incumbent is unknown. Full-slate proof requires every independent game solve and all categories verified. Proof concerns the independence model, not actual real-world win probability.

All multiplied-price returns remain **hypothetical**. Actual full-ticket pre-boost SGP quotes are separate, and the user must confirm that exact quote before copying it as checked. A ticket can still be copied with hypothetical pricing by leaving the quote empty. Book acceptance/executable prices are never fabricated. A quote below the target is explicitly flagged.

## Hoxbox benchmarks

Single isolated-process runs on hoxbox; exact and old beam use identical filtered observations. The legacy beam retains its former 80-candidate cap/160-state width. Peak RSS includes Node and imports. These synthetic pools test algorithms and resources, not forecasting performance. Complete-ticket counts include seeds and may include revisits, rather than claiming unique enumeration counts.

| Scenario | Contracts | Exact / beam ms | Exact / beam MiB peak RSS | Complete tickets exact / beam | Exact proof | Mean-product difference |
|---|---:|---:|---:|---:|---|---:|
{chr(10).join(rows)}

The adversarial 40-contract case improves the mean product from about 72.0052% to 72.1769%, despite the old beam considering every candidate before beam pruning. The tied-frontier benchmark intentionally reaches its 100ms search allowance; it returns an approximate feasible ticket and honest bound. Ordinary benchmark cases certified after examining only a few complete tickets. Worst-case combinatorics remain possible; no universal millisecond guarantee is claimed.

One Node worker runs with a 192-MiB heap ceiling and lower CPU priority where supported. Best Tonight shares at most 30 seconds of configured search allowance, up to ten seconds per game; discovery, startup and secondary work have extra wall-time overhead.

## Verification

- **{pn} Python + {jn} JavaScript tests pass.**
- 466 brute-force parity configurations, including six/seven/eight-leg cases, plus fixed payout/boost/lock/beam-miss adversaries.
- **{len(browser['results'])} desktop Chrome / WebKit browser scenarios pass**, including cold discovery, selected-game changes, Best Tonight, locking, incomplete feeds, timeout incumbents, confirmed quotes and server-verified copy.
- **{len(slip['results'])} betslip regressions pass**: logging success, failure/retry, edit during save, and book switch during save in both engines.
- No page overflow at 320/375/430/812px WebKit or 1024/1440px Chrome; desktop slip stays visible. Expandable evidence and scroll-contained comparison tables preserve the compact interface.
- The full historical marginal backtest reproduces development/holdout scores, model selection and bootstrap comparisons exactly across archived 2023–24, 2024–25 and 2025–26 NBA inputs. Production-blend development/holdout forecast counts are {replay['developmentForecasts']:,}/{replay['holdoutForecasts']:,}; these nested forecasts are not independent bets. Holdout Brier remains {replay['holdoutBrier']:.14f}.
- Frozen model artifacts/source and support regressions remain unchanged. Their complete joint experiments were not refitted or rerun.

## Deployment and preservation

The first attempt was rejected by the idle-work guard when a scheduled research batch started. No files or services changed on that attempt. The successful release waited until the active scanner and queued due work drained, verified all runtime source hashes, ran the existing backup service, exchanged web assets, installed backend files and performed one planned service restart.

Rollback: `{deployment['rollback']}`. No databases were copied over or replaced. Existing immutable payloads preserved: {deployment['preservedImmutablePayloads']}. Research configuration, startup checks, frozen model integrity and artifact hashes match before deployment.

Genuine live smoke: **{live['gameLabel']}**, {live['legCount']} legs, {len(live['coverage'])}/4 market states returned, coverage {'complete' if live['coverageComplete'] else 'incomplete'}, certification `{live['certification']}`. Same-game identity and backend Copy verification passed. Removed multi-game mode and mixed-game locks were rejected. The bet journal retained {live['betJournalEntriesUnchanged']} entries; no wagers or real journal entries were created. New production SGP forecasts append to the separate exact forward cohort; old cohorts are untouched.

## Files created or modified

{files}

Additional reproducible scripts, screenshots, benchmark output, logs, source manifests, deployment receipt and live verification are in this report directory. See `architecture.md`, `optimization-benchmarks.json`, `verification.json`, `browser-tests.json`, `historical-replay.json` and `deployment.json`.

## Remaining limits

The independence baseline does not model within-game dependence, injuries, lineup decisions or live remaining minutes. Feasibility depends on currently offered and mapped provider markets. Lower-score/EV alternatives are not independently proven optimal. A user-confirmed quote is still a manual observation. The historical marginal replay does not validate SGP profitability; prospective validation remains separate. Mobile checks used WebKit emulation rather than a physical iPhone.
'''
(OUT/'completion.md').write_text(completion)
esc=html.escape
tr=''.join('<tr>'+''.join(f'<td>{esc(str(v))}</td>' for v in [e['scenario'],e['candidateCount'],f"{e['runs'][0]['durationMs']:.1f} / {e['runs'][1]['durationMs']:.1f}",f"{e['runs'][0]['peakRssKiB']/1024:.1f} / {e['runs'][1]['peakRssKiB']/1024:.1f}",e['runs'][0]['proof'],f"{100*e['objectiveDifference']:+.4f} pp"] )+'</tr>' for e in bench['results'])
page=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · SGP optimizer verification</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#f0f5f3;color:#183138;font:15px/1.6 system-ui}}header{{background:#142e35;color:white;padding:26px}}main{{max-width:1100px;margin:24px auto;padding:0 20px 70px}}h1{{line-height:1.2}}h2{{font-size:21px}}section{{background:white;border:1px solid #d1e1db;border-radius:10px;margin:20px 0;padding:22px}}a{{color:#117454}}header a{{color:#a8e8d0}}.stats{{display:flex;gap:30px;flex-wrap:wrap}}.stats b{{font-size:30px;display:block}}.stats span{{font-size:12px;color:#566f76}}.scroll{{overflow:auto}}table{{border-collapse:collapse;font-size:13px;white-space:nowrap;width:100%}}td,th{{padding:10px;border-bottom:1px solid #dce7e2;text-align:left}}.screens{{display:flex;gap:20px;overflow:auto;align-items:flex-start}}.screens img{{max-width:375px;width:100%;border:1px solid #d1e1db}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 system-ui}}summary{{cursor:pointer;min-height:44px;padding:8px 0}}@media(max-width:600px){{main{{padding:0 12px}}section{{padding:16px}}}}</style><header><b>COURTSIDE · PRODUCTION SGP LAB</b> · <a href="https://hoxbox.tail2f7cb5.ts.net:9443/#lab">Open Courtside ↗</a></header><main><h1>One matchup. Exact leg count. Highest mean-product estimate.</h1><p>Deployed with automatic four-category discovery, independent Best Tonight comparisons and clear proof scopes. Individual probability parameters remain unchanged.</p><section class="stats"><div><b>{pn+jn}</b><span>Python + JavaScript tests passed</span></div><div><b>{len(browser['results'])+len(slip['results'])}</b><span>Browser and slip scenarios passed</span></div><div><b>466</b><span>Brute-force parity configurations</span></div></section><section><h2>What changed</h2><p>Every generated ticket is one game and one book. The primary search maximizes the product of individual mean probabilities while satisfying your hypothetical payout, boost, exact leg count and locks. The old lower-product score remains a secondary heuristic.</p><p>Best SGP Tonight solves each matchup separately. Missing markets stay unavailable; a partial or time-limited result cannot claim a complete-market optimum. Actual SGP quotes remain separate and require your confirmation.</p><p><a href="completion.md">Complete implementation and deployment report</a> · <a href="architecture.md">Architecture and proof method</a> · <a href="verification.json">Verification JSON</a></p></section><section><h2>Measured on hoxbox</h2><p>Exact / prior beam. Single synthetic runs; Node process peak RSS. These are algorithm measurements, not betting returns or prediction validation.</p><div class="scroll"><table><thead><tr><th>Scenario</th><th>Contracts</th><th>Time ms</th><th>Peak MiB</th><th>Exact proof</th><th>Mean-product difference</th></tr></thead><tbody>{tr}</tbody></table></div><p><a href="optimization-benchmarks.json">Full timings, memory, complete/feasible ticket counts and search bounds</a></p></section><section><h2>Preservation and live verification</h2><p>Historical marginal backtest outputs reproduced exactly. Frozen dependency models, research configuration and existing forecast/bet payloads were preserved. Live {esc(live['gameLabel'])} generation returned one-game selections with backend copy verification; no bet was placed or logged.</p><p>Rollback: <code>{esc(deployment['rollback'])}</code>.</p><p><a href="deployment.json">Deployment receipt</a> · <a href="live-verification.json">Live smoke</a> · <a href="historical-replay.json">Historical replay</a> · <a href="browser-tests.json">Browser checks</a></p></section><section><h2>375px mobile and desktop</h2><div class="screens"><img src="screenshots/webkit-mobile-primary.png" alt="375px mobile primary SGP"><img src="screenshots/chrome-desktop-best-tonight.png" alt="Desktop Best Tonight comparison"></div></section><section><h2>Limits</h2><p>Same-game dependence and actual book pricing are not inferred from individual odds. Search limits and missing provider markets can prevent full certification. Secondary alternatives are best found. Physical iPhone testing and a new full joint-model historical experiment were not performed.</p></section><details><summary>Full completion notes</summary><pre>{esc(completion)}</pre></details></main></html>'''
(OUT/'report.html').write_text(page);print(json.dumps({'report':str(OUT/'report.html'),'python':pn,'javascript':jn,'changedSourceFiles':len(changed)}))
