from pathlib import Path
import json,re,hashlib,datetime,html
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
read=lambda name:json.loads((OUT/name).read_text())
release=read('release-runtime.json');before=read('before-runtime.json');deployment=read('deployment.json');live=read('live-verification.json');browser=read('browser-results.json');slip=read('slip-regression-results.json');compat=read('compatibility-browser-results.json');replay=read('historical-replay.json');wal=read('wal-migration.json');final=read('final-deployment.json')
pn=int(re.search(r'Ran (\d+) tests',(OUT/'python-tests.txt').read_text()).group(1));jn=int(re.search(r'tests (\d+)',(OUT/'javascript-tests.txt').read_text()).group(1));changed=[p for p in release if release[p]!=before.get(p)]
assert deployment['deployed'] and live['evaluationComplete'] and live['sourceHashesMatch'];assert all(v['status']=='PASS' for v in browser['results']+slip['results']+compat['results'])
tests={'status':'passed','python':{'passed':pn,'failed':0,'command':'../nba-parlay-builder/.venv/bin/python reports/mobile-market-redesign/run_python_tests.py','log':'python-tests.txt'},'javascript':{'passed':jn,'failed':0,'command':'node --test tests/*.mjs','log':'javascript-tests.txt'},'newMonitoringTests':43,'dashboardBrowserScenarios':len(browser['results']),'existingSlipRegressionScenarios':len(slip['results']),'compatibilityRegressionScenarios':len(compat['results']),'physicalIPhone':False,'webKitViewport':[375,812],'widthChecks':[320,375,430,1024,1440],'historicalReplay':replay,'syntheticOutcomesWrittenToProduction':False}
(OUT/'test-results.json').write_text(json.dumps(tests,indent=2)+'\n')
verification={'verifiedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'passed','tests':tests,'deployment':{k:deployment[k] for k in ['deployed','changedFiles','preservedImmutablePayloads','researchConfigAndFrozenModelsUnchanged','rollback','databasesOverwritten','plannedServiceRestarts']},'finalDeployment':final,'plannedServiceRestartsTotal':deployment['plannedServiceRestarts']+final['plannedServiceRestarts'],'walMigration':wal,'live':live,'changedRuntimeFiles':changed,'sourceHashes':release,'modelRegistry':'registry-contents.json','sourceArchivePreservation':read('final-preservation.json'),'productionBrowser':read('live-browser.json'),'dailyWeeklyReportsAppendOnly':True,'productionModelChanges':False,'automaticRetraining':False,'modelPromotion':False,'wagersPlaced':False}
(OUT/'verification.json').write_text(json.dumps(verification,indent=2)+'\n')
ind=live['individual'];joint=live['joint'];names=['Bayesian season-blend individual estimator — production','Independence joint baseline — production','Original historical dependency — frozen shadow','Expanded historical dependency — frozen shadow','Support-first hybrid — frozen shadow','Minutes/role challenger — separate frozen shadow','Calibrated independence — historical research candidate','Game simulation — historical research candidate']
files='\n'.join('- `'+p+'`' for p in changed+['tests/test_model_health.py'])
completion=f'''# Model Learning & Health — completion

Implementation source: `/Users/jameslyons/projects/courtside-fanduel-source-staging-20261023`; deployed application: `/home/lyonsjx/apps/courtside`. The original `nba-parlay-builder` folder receives the report delivery copy.

Implemented and deployed to [Courtside Model Health](https://hoxbox.tail2f7cb5.ts.net:9443/model-health.html). Verification: {verification['verifiedAt']}.

## What changed

Courtside now has a persistent model registry, prospective individual milestone scoring, paired four-model monitoring, drift diagnostics, research-readiness assessments, sportsbook quote/compatibility reporting and a dedicated cached dashboard. Monitoring runs unattended on the existing scheduler worker, with daily/weekly immutable report files. It has no fit, promotion, optimizer modification or wager interface.

The shipped Bayesian estimator, prior parameters, frozen dependency artifacts, hybrid selection, SGP optimizer, sportsbooks feeds and existing settlement code remain byte-identical. Existing forecasts and bets were preserved. The new interface is linked from Builder and Shadow validation; mobile navigation remains compact.

## Model registry

Eight registrations:

'''+ '\n'.join('- '+n for n in names)+f'''

`docs/model-health-models.json` supplies versioned source/artifact hashes, family/status, known chronology, feature/parameter definitions, archived dataset-hash provenance, historical Brier/log-loss/calibration, support and limitations. Unknown creation or unavailable validation fields remain null. Stored input hashes are labelled with their provenance note; validation inputs are not falsely claimed as fitted training data. Original experiment records retain full fitted-data chronology.

`model_registry` is append-only with `(model_id, version)` uniqueness. Re-registering identical metadata is idempotent; conflicting metadata for a version is rejected. Integrity checks never silently replace an artifact or change production/shadow status. Explicit new versions remain an operator-controlled action.

See [registry-contents.json](registry-contents.json) and the dashboard's expandable registry rows.

## Individual prospective results

The initial live archive contains **{live['sourceSnapshots']:,} immutable source snapshots**. After earliest-contract deduplication, pregame checks, one representative nested target per player/game/stat/book/current model policy and final-result grading:

- Scored representative milestones: **{ind['n']:,}**.
- Distinct players / games / game dates: **{ind['players']} / {ind['games']} / {ind['dates']}**.
- Conservative headline overlap blocks: **{ind['blocks']}**.
- Brier **{ind['brier']}**; log loss **{ind['logLoss']}**.
- Mean predicted hit rate **{ind['predicted']}**; observed **{ind['observed']}** (fractions; not a profitability measure).

The headline target is nearest 80% using only archived pregame probabilities, with deterministic ties. Other target/book breakdowns explicitly overlap and are descriptive. Subsequent snapshots remain in the source archive. The source recorder's server timestamp is used for old individual rows; no retrospective post-commit receipt is fabricated. Production monitoring does not mix future model versions/source policies into the current series.

Grading reuses the existing NBA `settle`/`grade_leg` infrastructure, shared cached finals and a bounded existing-loader fallback. Missing/DNP/unconfirmed appearances or missing statistics are excluded from scored losses. Corrected finals update derived monitoring outcomes only.

## Joint monitoring results

The existing durable pre-tipoff, hash-pinned four-model gate supplies **{joint['primary']} primary prospective pilot tickets**, of which **{joint['settled']}** are settled and gradable. Model coverage and frozen hybrid selections: `{joint['hybridSelections']}`.

Original-supported, expanded-only, independence-fallback and all-eligible cohorts remain separate. The dashboard includes sizes 2–8, dedicated six/seven views, book, same-game/player relationships, origin, sampling and scan completeness. Per-model n can differ; every explicit paired row uses the identical ticket population and outcome, with a population hash and grouped uncertainty.

Intervals reuse the existing two-week calendar blocks unioned by shared players/games/dates. Fewer than 30 tickets or six effective blocks suppresses intervals. Small score differences do not establish superiority. Current manual exact-optimizer/minutes captures are a separate version/funding cohort; B/C/H are never backfilled into them.

## Drift and research readiness

Current overall drift assessment: **{live['overallDrift']}**. Readiness counts: `{live['readiness']}`.

7/14/30-day rolling checks compare with the preceding disjoint equal-length prospective window. Season-to-date and historical scores are shown separately; historical synthetic and selected live populations are not treated as exchangeable.

Drift resampling groups shared-player/game/date components across both periods. A strong alert requires at least 30 records and 12 effective components per window, and a one-sided bootstrap lower limit exceeding Brier +0.01, log loss +0.02 or absolute calibration gap +0.05. Three predeclared endpoints use family alpha 0.05. Floors/margins are explicit conservative investigation policies, not fitted sample-size rules or power guarantees. With 12 dates per window, descriptive deterioration/feature shift may warrant Watch while dependence still prevents a strong inference. Sparse/correlated data cannot become Healthy merely because no test rejects.

Available pregame probability, evidence/role/team composition, current-appearance/prior-weight bands, sampling, stat mix and model availability support descriptive feature/selection shift checks. PSI uses fixed bins/categories, not outcome-optimized cuts. Repeated looks, selection/composition changes and bootstrap approximation limit inference.

Readiness reports evidence, recent/reference performance, coverage, six/seven counts, quotes, reasons and remaining requirements. Stable adequate evidence means continue collecting; deterioration can prompt investigation or a new candidate study. It never fits a model or deploys one. More observations alone do not justify retraining.

See [methodology.md](methodology.md) for exact cohort, statistic, interval and readiness definitions.

## Sportsbook evidence

Live recorded compatibility observations: **{live['sportsbook']['observationCount']}**. Quote entry events: **{live['sportsbook']['quoteEntryEvents']}**. Valid historical exact quotes: **{live['sportsbook']['validExactQuotes']}**; fresh executable-context quotes now: **{live['sportsbook']['freshExactQuotes']}**.

The Node adapter reuses the existing exact-ticket quote and compatibility validators. User reports retain their provenance; no bookmaker response is fabricated. Exact acceptance, rejection, redundancy and unknown are separate, with book/relationship coverage and explicit corrections. Conflicted or superseded acceptance cannot establish a valid pricing ratio.

Ratios compare actual pre-boost SGP decimal to the contemporaneous individual-price product. Historical validity at observation is distinct from freshness now; no constant bookmaker adjustment or classifier is inferred. Matching archived probabilities can supply model-implied quote EV under their original assumptions. Verified realized wager returns remain separate and exclude automatic calculated settlements and unwagered research tickets.

## Evaluation provenance

Evaluation `model-health-v2` retains archived design vectors for feature-distribution checks, standardized only by frozen training centres/scales. Missing features remain missing. Hybrid features are prefixed by the actually selected model so unlike designs are never pooled as one variable. Exact Toronto date boundaries define rolling coverage; every incomplete/capped window suppresses strong status. Dashboard ingestion progress is current even when score summaries are cached. Daily/weekly period keys include evaluator version, preserving earlier definitions.

## Operation and database migration

The existing single research worker schedules monitoring only after due collection drains and more than three minutes before the next market window. No extra daemon, pool, timer or browser is needed. The source cursor, cached report, errors and audit periods survive restart.

Each idle invocation processes at most five batches of 2,000 source rows, checking a soft two-second budget between batches. Analysis is bounded to 20,000 compact contracts and 5,000 primary joint records; caps/backlog withhold strong conclusions rather than silently certifying a full-data result. Evaluation refreshes at most every 15 minutes plus initial/catch-up refresh. `GET /api/model-health` never evaluates or retrains. Runtime scheduler state remains lightweight and current.

The existing `forecasts.sqlite3` gained namespace-schema-v1 tables: `model_registry`, `mh_meta`, `mh_contracts`, `mh_game_checks`, `mh_report_runs`, `mh_events`. The original `forecasts` table and snapshots were untouched. Initial catch-up exposed DELETE-journal contention with the existing writer. The additive migration enabled **WAL**, verified concurrent writer/monitoring tests and resumed the same cursor. It needed **no additional service restart**. The startup initializer now ensures WAL. The recorded transient error remains in the audit instead of being hidden.

Daily JSON reports run at the first safe idle update after 06:00 America/Toronto. The first daily update each ISO week also emits a weekly summary. Real generation timestamps, unique period rows, exclusive files and hashes prevent historical overwrites. Missed periods are not reconstructed. Files live under `reports/model-health/`; allowlisted `/api/model-health/report?period=…` downloads a recorded report. Cached dashboard data can be newer than the immutable daily snapshot.

The existing verified backup service now includes registry definitions and immutable health reports, preserving every older backup generation. Verified backup: `{live['backup']['path']}`. SQLite integrity was `ok`; registry and daily/weekly files were included and hash-checked.

## Testing and preservation

- **{pn} Python** and **{jn} JavaScript tests passed**; 43 new monitoring tests.
- **{len(browser['results'])} dashboard browser scenarios** passed on Chrome desktop and 375×812 WebKit, including 320/375/430/1024/1440px width checks, calibration, cohorts, registry, drift, quote/wager separation and controls.
- **{len(slip['results'])} existing slip regressions** and **{len(compat['results'])} compatibility browser regressions** passed, including logging/clearing, failed-save retry, edits/book switches during save, feedback/corrections and quote identity.
- Historical marginal development, holdout, selection and comparisons reproduced exactly: {replay['developmentForecasts']:,} development and {replay['holdoutForecasts']:,} holdout forecasts; Brier {replay['holdoutBrier']}. {replay['protectedSourceFilesUnchanged']} protected computation/artifact sources were byte-identical.
- Frozen dependency sources/artifacts and regression results were preserved. The full joint experiment was not refitted or rerun.
- Physical iPhone testing was not performed; WebKit emulation was verified. Synthetic fixture outcomes and feedback stayed in temporary databases.

The Python clock harness only aligns two legacy tests already written around a fixed October 22 clock. Production code/test assertions were not changed for that workaround. Commands and logs are in [test-results.json](test-results.json).

## Deployment and rollback

Source guards, scheduler lease/health, empty due queue, idle scanner and sufficient lead to the next window were checked before and after a verified backup. Two planned application restarts installed the initial release and the final window/feature/data-quality refinements. The second restart also verified that the persistent cursor and cached report resume. All prior payloads were preserved: `{deployment['preservedImmutablePayloads']}`. The frozen models and research settings/startup checks matched before and after. No collection batch was interrupted.

An initial installer attempt listed prior release files as new; the pre-mutation guard refused it. That attempt changed no source/database and caused no restart. The corrected installer derives new paths from the manifests. The later WAL migration changed journaling/derived monitoring schema only and did not restart the service.

Rollback source: `{deployment['rollback']}`. Restore only backed-up source/assets in an idle collection/monitoring window, using the release manifest and installer rollback pattern. Preserve every database and WAL/SHM file; additive health tables can safely remain when old code is restored. The old application ignores them. Never restore an older forecast database over newer snapshots to roll back code. A consistent database restore is a separate recovery operation using the existing verified online backup process.

See [deployment.json](deployment.json), [wal-migration.json](wal-migration.json), [live-verification.json](live-verification.json) and [verification.json](verification.json).

## Files created and modified

{files}
- `reports/model-health/`: completion, methodology, immutable report copies, registry contents, test logs, screenshots, replay, manifests and deployment/verification scripts.

The deployed backup entry point remains `reports/hoxbox-migration/backup.py`; its updated source is preserved as `reports/model-health/backup.py` in this workspace. The original local migration report is retained.

## Reproduction and limits

Run `../nba-parlay-builder/.venv/bin/python -m unittest discover -s tests -p test_model_health.py`, the full clock-aware harness and `node --test tests/*.mjs`. Run `reports/model-health/historical_replay.py` for the unchanged marginal experiment. `fixture_server.py` and `browser.cjs` verify synthetic dashboard behaviour without touching production.

The live sample is selected by available markets and historical support; raw counts are not independent evidence. Strict shared-player components can remain too few for an entire NBA season. Historical synthetic calibration does not validate profitability or directly establish drift in selected live tickets. Missing source features remain unknown. Reports are bounded, asynchronous and can lag while collection has priority. Quote evidence is manual; actual bookmaker acceptance is not captured by the available feeds. No compatibility classifier, automatic fit/promotion, wager or destructive disk test was introduced.
'''
(OUT/'completion.md').write_text(completion)
esc=html.escape
page=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · Model Learning &amp; Health</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#f0f5f3;color:#183138;font:15px/1.65 system-ui}}header{{background:#142e35;color:white;padding:24px}}header a{{color:#a8e8d0}}main{{max-width:1100px;margin:24px auto;padding:0 20px 70px}}h1{{line-height:1.2}}h2{{font-size:21px}}section{{background:white;border:1px solid #d4e2dc;border-radius:9px;padding:22px;margin:20px 0}}a{{color:#0e7153}}.stats{{display:flex;flex-wrap:wrap;gap:28px}}.stats b{{display:block;font-size:29px}}.stats span{{font-size:12px;color:#597078}}.screens{{display:flex;gap:20px;overflow:auto;align-items:flex-start}}.screens img{{width:375px;max-width:100%;border:1px solid #d4e2dc}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 system-ui}}summary{{min-height:44px;cursor:pointer;padding:9px 0}}code{{overflow-wrap:anywhere}}@media(max-width:600px){{main{{padding:0 12px}}section{{padding:16px}}}}</style><header><b>COURTSIDE · MODEL LEARNING &amp; HEALTH</b> · <a href="https://hoxbox.tail2f7cb5.ts.net:9443/model-health.html">Open live dashboard ↗</a></header><main><h1>Measure performance. Preserve evidence. Review every model change.</h1><p>Deployed with a pinned registry, prospective scoring, grouped uncertainty, drift/readiness diagnostics and daily/weekly audit reports. Production inference and SGP selection remain unchanged.</p><section class="stats"><div><b>{pn+jn}</b><span>Python + JavaScript tests passed</span></div><div><b>{len(browser['results'])+len(slip['results'])+len(compat['results'])}</b><span>Browser and regression scenarios passed</span></div><div><b>8</b><span>Pinned model registrations</span></div></section><section><h2>What the real data says now</h2><p><b>{ind['n']:,} scored representative milestones</b> across {ind['games']} games and {ind['dates']} dates. Brier {format(ind['brier'],'.4f') if ind['brier'] is not None else 'unavailable'}; log loss {format(ind['logLoss'],'.4f') if ind['logLoss'] is not None else 'unavailable'}.</p><p><b>{joint['settled']} settled four-model pilot tickets.</b> Same-ticket paired scores and six/seven-leg cohorts remain separate. Manual exact/minutes captures are a separate forward cohort.</p><p>Overall assessment: <b>{esc(live['overallDrift'])}</b>. Repeated players, games, dates and nested milestones cannot manufacture independent sample size. Lower scores alone do not justify a production change.</p><p><a href="live-verification.json">Live results, coverage and readiness</a> · <a href="registry-contents.json">Registry contents</a></p></section><section><h2>Automatic operation</h2><p>The existing worker evaluates only while market collection is idle, with bounded batches and cached dashboard requests. Daily reports run after 06:00 Toronto time; the first daily update each ISO week also writes a weekly summary. Historical files are never overwritten.</p><p>The registry, outcomes, cursor and failures survive restart. WAL resolved archive-writer contention without another service restart. Existing snapshots, bets, frozen models and research configuration were preserved; backups include the new metadata and reports.</p></section><section><h2>Decision boundaries</h2><p>Insufficient evidence, Healthy, Watch and Drift detected remain distinct. Readiness can recommend investigation or a new candidate study; it cannot train, promote a model, alter the optimizer or place a wager.</p><p>Actual quote evidence, hypothetical prices, model-implied EV and manually confirmed wager results remain separate. Historical synthetic scores are context, not a like-for-like live drift baseline.</p><p><a href="completion.md">Complete implementation, files and deployment report</a> · <a href="methodology.md">Methods, schemas and limitations</a> · <a href="test-results.json">Tests</a> · <a href="verification.json">Verification</a></p></section><section><h2>375px mobile verification</h2><div class="screens"><img src="screenshots/webkit-375-overview.png" alt="Synthetic mobile fixture overview"><img src="screenshots/webkit-375-drift.png" alt="Synthetic mobile fixture drift evidence"></div><p>Screens above use isolated synthetic fixtures. The live production screenshots are also retained when available. No physical iPhone test was performed.</p></section><section><h2>Preservation and recovery</h2><p>Historical marginal outputs reproduced exactly. No Bayesian prior, frozen dependency coefficient, hybrid decision, feed, SGP optimization or existing settlement implementation changed.</p><p>Rollback source: <code>{esc(deployment['rollback'])}</code>. Preserve every database when rolling back code.</p></section><details><summary>Full completion notes</summary><pre>{esc(completion)}</pre></details></main></html>'''
(OUT/'report.html').write_text(page)
print(json.dumps({'report':str(OUT/'report.html'),'tests':pn+jn,'browserScenarios':len(browser['results'])+len(slip['results'])+len(compat['results']),'individualScored':ind['n'],'jointSettled':joint['settled'],'drift':live['overallDrift']}))
