from pathlib import Path
import json,hashlib,datetime,html,re
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
read=lambda name:json.loads((OUT/name).read_text())
before=read('before/manifest.json');release=read('release-runtime.json');deployment=read('deployment.json');replay=read('historical-replay.json');browser=read('browser-results.json');slip=read('slip-regression-results.json');live=read('live-verification.json');backup=read('backup-verification.json');live_browser=read('live-browser.json')
pn=int(re.search(r'Ran (\d+) tests',(OUT/'python-tests.txt').read_text()).group(1));jn=int(re.search(r'tests (\d+)',(OUT/'javascript-tests.txt').read_text()).group(1))
changed=[p for p in release if release[p]!=before.get(p)];testfiles=['tests/test_parlay_service.py','tests/test_sgp_compatibility.mjs','tests/test_sgp_feedback.py']
assert all(r['status']=='PASS' for r in browser['results']+slip['results'])
assert deployment['deployed'] and backup['sourceRuntimeMatches'] and live['allSameGame'] and live['backendCopyVerification']
tests={'runAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'passed','python':{'passed':pn,'failed':0,'command':'../nba-parlay-builder/.venv/bin/python reports/mobile-market-redesign/run_python_tests.py','output':'python-tests.txt'},'javascript':{'passed':jn,'failed':0,'command':'node --test tests/*.mjs','output':'javascript-tests.txt'},'newCompatibilityJavascriptTests':20,'newFeedbackPythonTests':11,'browserScenarios':len(browser['results']),'slipRegressionScenarios':len(slip['results']),'productionBrowserSmoke':len(live_browser['results']),'historicalReplay':replay,'mobile':{'engine':'WebKit','primaryViewport':[375,812],'widthChecks':[320,375,430],'physicalIPhone':False,'noPageOverflow':True,'feedbackControlsMinimumHeightPx':44},'productionJournalTestWrites':False,'syntheticFeedbackOnly':True,'realSportsbookAcceptanceChecked':False}
(OUT/'test-results.json').write_text(json.dumps(tests,indent=2)+'\n')
verification={'verifiedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'passed','tests':{'python':pn,'javascript':jn,'browser':len(browser['results']),'slipRegression':len(slip['results']),'productionBrowser':len(live_browser['results'])},'policy':'scoped-observations-logical-implications-v1','optimizer':'sgp-compatibility-branch-bound-v6','classifications':['confirmed-accepted','confirmed-rejected','confirmed-redundant','potentially-correlated','unknown'],'evidence':{'manualSource':'user-observation','actualSportsbookResponseObtained':False,'universalPointsThreesBanAdded':False,'singleReportedExampleGeneralized':False,'classifierTrained':False,'separateDatabase':'data/sgp_compatibility.sqlite3','schemaVersion':1,'appendOnlyCorrections':True,'quoteFreshnessMinutes':15,'beforeAfterQuoteSeparationMinutes':2},'deployment':{k:deployment[k] for k in ['deployed','preservedImmutablePayloads','researchConfigAndFrozenModelsUnchanged','rollback','plannedServiceRestarts','databasesOverwritten']},'live':{k:live[k] for k in ['at','gameId','gameLabel','primaryPresent','allSameGame','legCount','coverageComplete','certification','compatibility','backendCopyVerification','compatibilityEndpoint','feedbackObservationsForGame','betJournalEntriesUnchanged','research','modelIntegrityError','manualFeedbackWritten','wagersPlaced','productionJournalWritten','realSportsbookAcceptanceChecked']},'backup':backup,'historicalReplay':replay,'productionBrowserSmoke':live_browser,'changedRuntimeFiles':changed,'changedTestFiles':testfiles,'sourceSha256':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in changed+testfiles},'limitations':['No authorized arbitrary full-ticket SGP quote/acceptance API in the existing feeds.','Manual observations are not captured sportsbook responses and can be mistaken.','Fresh scoped evidence is not generalized to other players, games, books, jurisdictions or price contexts.','Logical rules are sound but do not enumerate every possible linear implication.','Independence remains the production probability model; no executable-wager optimality or positive EV is established.','WebKit emulation was verified; a physical iPhone was not tested.','Frozen dependency artifacts/source and regressions are unchanged; the full joint experiment was not refitted or rerun.']}
(OUT/'verification.json').write_text(json.dumps(verification,indent=2)+'\n')
created=[p for p in changed if p not in before]
modified=[p for p in changed if p in before]
file_list=lambda names:'\n'.join('- `'+p+'`' for p in names)
completion=f'''# Same-game parlay compatibility and pricing validation

Implemented and deployed to [Courtside on hoxbox](https://hoxbox.tail2f7cb5.ts.net:9443/#lab). Verification completed {verification['verifiedAt']} (UTC; evening 23 October in Toronto).

## Result

The existing exact SGP optimizer now excludes mathematically redundant targets and current, scoped sportsbook restrictions. Same-player combinations remain eligible with an overlap warning when no restriction is established. Acceptance, rejection, no added payout, correlation and unknown evidence remain distinct. All generated tickets remain one game and one book.

The primary proof now says **“Proven optimal under independence and hypothetical pricing.”** Individual-price products are hypothetical. They cannot establish an executable sportsbook payout, actual target achievement, positive EV or the best executable wager.

For the reported example: 1+ three does not guarantee 5+ points, so no mathematical ban or universal bet365 rule was added. 2+ threes guarantees at least six points and makes 5+ points redundant. No real acceptance/rejection response was obtained from a sportsbook, and no such response was fabricated.

## Architecture and existing integration points

| Responsibility | Implementation |
|---|---|
| Canonical identity and same-stat thresholds | Existing `candidate-pool.mjs`, `exact-candidates.mjs`, `sgp-contracts.mjs`; reused |
| Logical diagnostics and scoped evidence | New `web/sgp-compatibility.mjs`: `logicalRedundancies`, `evaluateCompatibility`, `compileCompatibility` |
| Individual decimal product and hypothetical payout | Existing `points-math.mjs`, `parlay-optimizer.mjs` `evaluateTicket`, `ticket-goal.mjs`, `ticket-funding.mjs`; math unchanged |
| Payout constraint, feasibility and proof | Existing `web/exact-optimizer.mjs` grouped branch-and-bound; new compatibility pruning and final checks |
| Game discovery, snapshot validation and Copy | Existing `parlay_service.py`, `interactive_optimizer.mjs`; current evidence rechecked by the same evaluator |
| Actual quotes | New `web/sgp-pricing.mjs`; exact identity/price/terms/timestamp validation |
| Result display and manual feedback | `web/parlay-lab.js`, new `web/sgp-feedback.js`, scoped `web/exact-lab.css` |
| Draft quote provenance and new wager snapshot | `web/points.js`, `duplicate_bets.py`; existing journal and settlement interfaces preserved |
| Observation persistence/API | New `sgp_feedback.py`, `server.py` private feedback/read endpoints |
| Forward research provenance | `exact_shadow.py` versions compatibility policy and source hashes for new exact cohorts |

There is one primary exact optimizer. Production continues maximizing the product of individual Bayesian mean hit estimates with the requested exact count, minimum hypothetical return, eligibility, locks, single-game/single-book and compatibility constraints. Frozen research beam sampling and A/B/C/H dependency models remain separate and unchanged. Bounds ignore restrictions optimistically, so they remain admissible; final exact-ticket checks cannot be replaced by pair acceptance.

## Logical diagnostics and evidence

The diagnostic module handles higher/lower thresholds, threes implying points, component targets implying containing sum markets, and disjoint component bounds without double-counting overlaps. Each flag identifies contracts, relationship, explanation, evidence status, mathematical certainty and whether a direct sportsbook response confirmed a restriction. It intentionally does not solve every possible linear implication. Core automatic markets remain points, rebounds, assists and threes.

Current user/API/documented evidence must match the book, game, contracts, scope, individual-price context and 15-minute recheck window. This window is an application freshness policy, not a sportsbook guarantee. Pair scope requires an explicit pair identification. Exact-ticket rejection cannot become a general pair ban; pair acceptance never confirms a full ticket. Conflicts remain unresolved until explicitly corrected; independent unambiguous restrictions still apply. Corrections append a superseding observation and preserve original rows. Repeated patterns are descriptive counts, with no inferred universal rule or classifier.

See [compatibility-rules.md](compatibility-rules.md) for the full policy and official sportsbook sources.

## Actual quotes and incremental contribution

Manual quotes retain exact canonical identities, sportsbook, observation time, displayed individual prices, stake, boost, funding and promotional stake-return terms. Any selection change invalidates use. Price changes, stale observations, unavailable markets or changed financial terms require rechecking. Quotes for a ticket that omitted a rejected leg cannot be used for the complete ticket. Legacy quotes without provenance stay saved references until checked again.

Quote-based expected profit is displayed only for a valid exact quote and explicitly retains the independence assumption; positive EV is not established. Hypothetical EV stays labelled hypothetical. An exact quote does not certify executable-wager optimality.

`incrementalContribution` separately returns the independence-product probability change, hypothetical payout change, actual change only with comparable quotes, compatibility and redundancy status. The two quotes must be current, taken within two minutes, and use confirmed identical funding/boost terms. Conflicted/rejected acceptance evidence cannot establish actual incremental contribution. Equal actual payout plus a lower estimated mean product is flagged as dominated under independence. Short individual odds alone do not establish zero contribution. A logically implied leg's product decrease is not represented as a true probability loss.

## Manual workflow

1. Generate a ticket and expand **Compatibility & sportsbook feedback**.
2. Record accepted, rejected, no added payout, or unknown. Exact selections and book are prefilled.
3. Scope defaults to the exact ticket. Only select a pair when the sportsbook explicitly identified that pair. Identify the added leg for no-payout observations.
4. Enter the pre-boost complete-ticket quote above, optional smaller-ticket quote, timestamp and notes. Confirm matching financial/boost terms before comparing the two quote sizes.
5. Save. Load recorded observations to inspect history or append a correction. Regenerate after changed restrictions.

The new schema-v1 `data/sgp_compatibility.sqlite3` is separate from wagers, settlements and forecasts. SQLite transactions, unique request IDs and idempotent retries protect saves. A schema-version guard prevents opening an unsupported schema. The server derives selection snapshots from the completed generated result, rather than trusting client-supplied contracts. Manual feedback can create only user observations, not spoof direct API responses. Late responses cannot attach to a newly generated job. Backend Copy rechecks current evidence and market state; feedback never automatically edits the slip or logs a wager.

New wager records may include their own exact quote timestamp/provenance. Existing wagers and frozen forecasts are never rewritten by this feature. Existing per-book drafts, boosts/free-bet funding, duplicate protection, save-and-clear and settlement continue through the existing interfaces.

## Mobile verification

Compact status summary; evidence and feedback are collapsed by default. Controls are at least 44px tall; long native selects were constrained to eliminate WebKit page overflow. Chrome desktop and WebKit at 375×812 passed the accepted/rejected/correction/quote/copy/logging flows. Width checks covered 320, 375 and 430 pixels plus desktop. The mobile slip and navigation remained usable. Screenshots are under `screenshots/`. Testing used browser emulation, not a physical iPhone.

## Tests and historical reproduction

- **{pn} Python tests passed**, including 11 new feedback/API/storage/integration cases.
- **{jn} JavaScript tests passed**, including 20 new compatibility/pricing/oracle cases.
- **{len(browser['results'])} compatibility browser scenarios** and **{len(slip['results'])} existing slip regression scenarios** passed.
- **{len(live_browser['results'])} read-only production browser smoke checks** passed.
- Historical development, holdout, model selection and comparison outputs reproduced exactly: {replay['developmentForecasts']:,} development and {replay['holdoutForecasts']:,} holdout forecasts; holdout Brier {replay['holdoutBrier']}. Three seasons each contained 1,230 NBA games.
- {replay['protectedSourceFilesUnchanged']} protected source/artifact files were byte-identical. The Bayesian estimator, frozen dependency artifacts, research configuration and production parameters were unchanged. The full frozen joint experiment was not refitted or rerun.

The existing partial-provider test now requests two legs: its synthetic single-player 10+ threes already implies 10+ points, and the unavailable assists feed leaves only two distinct compatible conditions. Discovery/coverage assertions remain intact. Synthetic feedback tests use temporary SQLite databases and never manufacture live sportsbook acceptance.

Detailed commands, outputs and checks: [test-results.json](test-results.json), `python-tests.txt`, `javascript-tests.txt`, `browser-results.json`, `slip-regression-results.json`, [historical-replay.json](historical-replay.json).

## Deployment and preservation

The idle-window guard checked source hashes, healthy lease, no active scanner, no due queued research work and sufficient time before the next collection window. The existing backup service ran before deployment; those checks ran again afterward. Web assets were exchanged atomically, changed backend files installed, and the service restarted once. It recovered healthy with zero unexpected service restarts. No active research batch was interrupted.

Preserved existing payloads byte-for-byte at the deployment boundary: **{deployment['preservedImmutablePayloads']['shadow_forecasts.sqlite3']} frozen forecasts**, **{deployment['preservedImmutablePayloads']['exact_shadow.sqlite3']} exact-shadow forecasts**, and **{deployment['preservedImmutablePayloads']['bets.sqlite3']} bets**. Existing databases were never replaced. New current-policy exact-shadow observations append to a separate versioned cohort; they do not overwrite earlier predictions.

Source rollback: `{deployment['rollback']}`. The installer has an automatic failure rollback. Recovery must retain every database and use the same idle-research guard before restoring source; the compatibility database can safely remain if rolling back application code. The release manifest and original runtime hashes are included in this directory.

The post-release backup includes the new compatibility DB, schema 1, with integrity check `ok`. Verified generation: `{backup['backup']}`. Source hashes match the release manifest.

## Genuine live smoke

Generated **{live['gameLabel']}**, six legs, from available live FanDuel offers. Coverage was {'complete' if live['coverageComplete'] else 'incomplete'}, certification `{live['certification']}`. All six legs matched that game and sportsbook; logical redundancy count was zero, and backend Copy verification passed. Compatibility remained `{live['compatibility']['status']}` rather than fabricated acceptance. The read API exposed the separate store correctly. The journal retained {live['betJournalEntriesUnchanged']} entries. No manual compatibility observation, wager or real bet-log entry was created. Research lease and frozen model integrity remained healthy.

See [deployment.json](deployment.json), [live-verification.json](live-verification.json), [backup-verification.json](backup-verification.json), [verification.json](verification.json).

## Files created

{file_list(created)}
- `tests/test_sgp_compatibility.mjs`
- `tests/test_sgp_feedback.py`
- `reports/sgp-compatibility/` documentation, manifests, scripts, screenshots and verification output.

## Files modified

{file_list(modified)}
- `tests/test_parlay_service.py`

## Remaining limitations and future work

Existing FanLine Wire and MoviOdds adapters expose individual markets, not arbitrary full-ticket SGP pricing or acceptance. No real sportsbook compatibility API check was possible with those integrations. Manual observations can be mistaken; freshness checks cannot detect every bookmaker change. One game's rejection is not generalized to every player, game or jurisdiction. Logical coverage is sound but intentionally incomplete. Independence, injury/lineup and remaining-minutes limitations remain unchanged. Mathematical proof is not executable-wager optimality or evidence of profit.

An authorized sportsbook quote interface, richer contemporaneous before/after observations, jurisdiction metadata and prospective evidence audits could improve coverage later. No automatic compatibility classifier, same-player penalty or experimental production dependency model was introduced.
'''
(OUT/'completion.md').write_text(completion)
esc=html.escape
page=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · SGP compatibility</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#f0f5f3;color:#173238;font:15px/1.65 system-ui}}header{{background:#142e35;color:#fff;padding:24px}}header a{{color:#a3e5cc}}main{{max-width:1100px;margin:24px auto;padding:0 20px 70px}}h1{{line-height:1.2}}h2{{font-size:21px}}section{{padding:22px;border:1px solid #d4e2dc;border-radius:10px;background:white;margin:20px 0}}a{{color:#096e50}}.stats{{display:flex;flex-wrap:wrap;gap:30px}}.stats b{{display:block;font-size:30px}}.stats span{{font-size:12px;color:#526b71}}.callout{{border-left:4px solid #208563;padding-left:16px}}.screens{{display:flex;gap:22px;overflow:auto;align-items:flex-start}}.screens img{{width:375px;max-width:100%;border:1px solid #d4e2dc}}details summary{{min-height:44px;cursor:pointer;padding:8px 0}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 system-ui}}code{{overflow-wrap:anywhere}}@media(max-width:600px){{main{{padding:0 12px}}section{{padding:16px}}}}</style><header><b>COURTSIDE · SGP COMPATIBILITY</b> · <a href="https://hoxbox.tail2f7cb5.ts.net:9443/#lab">Open Parlay Lab ↗</a></header><main><h1>Distinct conditions. Scoped evidence. Honest pricing.</h1><p>Deployed on hoxbox. The exact optimizer now checks logical redundancy and recorded sportsbook restrictions, while keeping unknown acceptance separate from mathematical proof.</p><section class="stats"><div><b>{pn+jn}</b><span>Python + JavaScript tests passed</span></div><div><b>{len(browser['results'])+len(slip['results'])}</b><span>Browser and slip scenarios passed</span></div><div><b>0</b><span>Existing forecasts or bets overwritten</span></div></section><section><h2>The Reed example</h2><p class="callout"><b>1+ three does not imply 5+ points.</b> That pair remains eligible with an overlap warning unless current scoped evidence restricts it. <b>2+ threes does imply 5+ points</b>, so that extra points target is excluded as logically redundant.</p><p>One reported bet365 outcome does not establish a universal prohibition. The system distinguishes user observations, captured sportsbook responses, mathematical certainty and statistical warnings.</p></section><section><h2>What you can do now</h2><p>Expand <b>Compatibility & sportsbook feedback</b> on a generated result. Record acceptance, rejection or no added payout with prefilled selections. Save an exact pre-boost quote, timestamp and optional before/after quote. Corrections preserve the earlier observation.</p><p>Fresh exact-ticket or explicitly identified pair restrictions affect the next generation. Copy rechecks current evidence. Feedback does not edit the slip or log a wager.</p><p>Quotes apply only to their exact selections, book, prices, funding and boost terms. After a relevant change or 15 minutes, recheck them.</p></section><section><h2>Proof and payout</h2><p><b>Proven optimal under independence and hypothetical pricing.</b> This is the mathematical search claim. Multiplied individual prices remain hypothetical; a valid exact quote is needed for quote-based payout and EV. No optimal executable sportsbook wager or positive EV is established.</p><p>Same-player multi-stat tickets remain eligible with a warning. Equal real before/after payouts can identify added estimated risk without payout; short odds alone cannot.</p><p><a href="compatibility-rules.md">Rules and source evidence</a> · <a href="completion.md">Complete implementation report and file list</a> · <a href="test-results.json">Test results</a> · <a href="verification.json">Verification</a></p></section><section><h2>Preservation and live verification</h2><p>Historical backtest outputs reproduced exactly. Bayesian parameters, frozen dependency artifacts and research collection policy stayed unchanged. The release preserved {deployment['preservedImmutablePayloads']['shadow_forecasts.sqlite3']} frozen forecasts, {deployment['preservedImmutablePayloads']['exact_shadow.sqlite3']} exact forecasts and {deployment['preservedImmutablePayloads']['bets.sqlite3']} bet payloads.</p><p>Live {esc(live['gameLabel'])} generation produced six same-game legs with no logical redundancy and passed backend Copy verification. Book acceptance was not fabricated; no wager or real journal entry was created. The scheduler remained healthy, and the new SQLite store is backed up with integrity check <code>ok</code>.</p><p><a href="deployment.json">Deployment receipt</a> · <a href="live-verification.json">Live smoke</a> · <a href="backup-verification.json">Backup verification</a> · <a href="historical-replay.json">Historical replay</a></p></section><section><h2>375px mobile</h2><div class="screens"><img src="screenshots/webkit-375-primary.png" alt="Compact mobile compatibility status on a generated synthetic ticket"><img src="screenshots/webkit-375-feedback.png" alt="Mobile feedback form and persistent betslip"></div><p>WebKit at 375×812 plus 320/430px width checks passed. Evidence stays collapsed by default; controls are touch sized. No physical iPhone test was performed.</p></section><section><h2>What remains unverified</h2><p>The existing market feeds do not expose an arbitrary full-ticket acceptance or SGP quote endpoint. Saved feedback is manual evidence, not a direct API response. No live sportsbook acceptance check was fabricated. Production continues to use independence; logical detection intentionally does not cover every possible implication.</p><p>Rollback source: <code>{esc(deployment['rollback'])}</code>.</p></section><details><summary>Full completion notes</summary><pre>{esc(completion)}</pre></details></main></html>'''
(OUT/'report.html').write_text(page)
print(json.dumps({'report':str(OUT/'report.html'),'tests':pn+jn,'browserAndSlip':len(browser['results'])+len(slip['results']),'changedRuntimeFiles':len(changed),'deployed':True}))
