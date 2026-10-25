from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,re
P=Path(__file__).resolve().parent
load=lambda n:json.loads((P/n).read_text())
final=load('final-deployment.json');live=load('live-verification.json');before=load('live-before.json');after=load('live-after.json')
assert final['status']=='deployed';assert live['insights']['auditVerified'];assert all(v=='ok' for v in live['databases'].values())
for k,v in before['tables'].items():assert (v['rows'],v['payloadPrefixSha256'])==(after['tables'][k]['rows'],after['tables'][k]['payloadPrefixSha256'])
assert 'Ran 623 tests' in (P/'python-tests.txt').read_text() and (P/'python-tests.txt').read_text().rstrip().endswith('OK')
assert 'pass 301' in (P/'javascript-tests.txt').read_text()
for file,n in [('browser-results.json',23),('preserved-browser-results.json',21),('live-browser-results.json',12)]:
 d=load(file);assert len(d['results'])==n and all(x['status']=='PASS' for x in d['results'])
v={'status':'complete-deployed','completedAt':datetime.now(timezone.utc).isoformat(),'influenceComponents':32,'liveRuntimeHashesVerified':len(live['runtimeHashes']),'databaseQuickChecks':live['databases'],'immutablePrefixTables':after['tables'],'protectedLocalFiles':194,'tests':{'pythonPassed':623,'javascriptPassed':301,'isolatedBrowserChecks':44,'liveTailscaleBrowserChecks':12},'deployment':{'initial':'deployment.json','final':'final-deployment.json','startupTimeoutRollback':'final-deployment-attempt-2.txt','controlledRestartOperations':4,'automaticRestarts':0,'guardDeferrals':'Recorded attempts stopped before mutation while collector, monitoring or Boost was active','backupManifest':final['backupManifest'],'finalRecoverySeconds':final['recoverySeconds'],'research':live['research']},'productionProbabilityModelsChanged':False,'frozenArtifactsChanged':False,'optimizerBehaviorChanged':False,'shadowPilotChanged':False,'automaticTrainingOrPromotion':False,'productionWagersPlacedOrEdited':False,'quotesFabricated':False,'insightApi':'GET /api/insights; private, deterministic, read-only, cached; no inference/provider jobs','reproduction':'insight-methodology.md','remainingLimitations':['Prospective scored forecasts cover only two game dates in the audited evaluation; ticket counts are dependent.','Historical 2025–26 was previously inspected; promising is not established live benefit.','Postgame summaries can lag the bet log until the existing guarded worker publishes; age and missingness are explicit.','Exact quote coverage is sparse and nonrandom; aggregate discrepancy research does not change ranking.','Research CLI sources remain local, with compact source-hashed summaries deployed.','Provider caps/coverage keep the existing research status degraded; execution error is null and lease is owned.']}
(P/'verification.json').write_text(json.dumps(v,indent=2)+'\n')
text='''# Courtside Insights & Explainability — completion

Deployed to the existing private hoxbox app. Open [Intelligence](https://hoxbox.tail2f7cb5.ts.net:9443/model-health.html) and [Results](https://hoxbox.tail2f7cb5.ts.net:9443/postgame-diagnostics.html).

- A 32-component source/consumer/deployment audit distinguishes ACTIVE, SHADOW, RESEARCH, MONITORING, DATA COLLECTION and INACTIVE. It answers all ten requested influence questions in `influence-audit.md`; complete fields and source hashes are in `influence-map.json`.
- Deterministic `insights.py` uses real cached evaluations, registry metadata, saved wager diagnostics and source-hashed historical studies. Every card states the observation, implication, actual action, evidence population, sample, date/overlap support, uncertainty, model version and update time.
- Results leads with last night’s analyzed actual wagers, fully graded milestone outcomes, near misses and supported shared-player exposure. Pending/DNP/missing appearances remain ungraded. Manually confirmed refunds stay separate from NBA grading and hypothetical winnings. Existing ticket reports, calibration, revision history and exposure remain in Detailed Diagnostics.
- Intelligence leads with seven accessible cards; calibration tables, registry, drift, research and technical reports remain expandable. Historical minutes signals for PTS/REB/AST and matchup AST are labeled Promising, never activated. Local historical training tools are explicitly distinguished from installed frozen shadow adapters.
- Current automatic Lab and retained exact Lab explain their actual objective, constraints, proof scope, compatibility and hypothetical versus actual pricing, with active versus experimental inputs. Probability and target alternatives get their own correct objective descriptions. Advisor/Boost algorithms and their existing disclosures are preserved; their consumer paths are covered by the shared influence audit.
- Existing mobile navigation is adapted, not duplicated: Tonight, Parlays, My Slip, Results, Intelligence. Player research, watchlist, bet log, shadow, pricing and original routes remain accessible. Original compact markets, images and mobile slip are preserved.

## Verification

623 Python tests and 301 JavaScript tests pass. Chrome desktop, Chrome 375×812 and WebKit 375×812 pass 44 isolated checks plus 12 live Tailscale checks. Screenshots are in `screenshots/`. Final API, source hashes, database checks and prefix results are recorded in `verification.json`, `live-verification.json` and `live-after.json`.

All ten databases pass SQLite quick_check. Original immutable bet/forecast/quote/registry/observation prefixes match the before snapshot, allowing normal background append/settlement. All 215 final deployed runtime hashes match the reviewed release. Bayesian probabilities, frozen dependency artifacts, support-first hybrid, both optimizer algorithms, Advisor, Boost, provider adapters and the sole research scheduler remain unchanged.

## Deployment history

The first release loaded the new read-only route successfully. Final review added explicit live-collection attribution and a tested financial-refund edge case. Guarded attempts deferred during active collection/monitoring/Boost. One corrective startup exceeded the original short readiness wait and rolled back automatically; service health recovered. The retry allows normal host startup time and completed after idle checks. There were four controlled service restart operations in total (initial, corrective attempt, automatic rollback, successful retry), and zero automatic crash restarts. No active scheduled collection was stopped. See the deployment records and timeout log; final service/lease/integrity checks passed.

## Limits and further use

The prospective evaluation still has only two scored game dates; overlapping ticket volume cannot establish model superiority or health. Historical 2025–26 is reused, not a fresh holdout. Diagnostic exports may lag the journal during busy maintenance windows. Existing provider caps and incomplete coverage continue to produce a degraded collection summary without an execution error; collection owns its lease. Sparse quotes do not justify a discrepancy estimator. No experimental model, training job or shadow promotion was activated.

Reproduction and evidence rules are in `insight-methodology.md`. Use the authoritative staging repository `/Users/jameslyons/projects/courtside-fanduel-source-staging-20261023`; the copy under the older nba-parlay-builder reports directory is a report mirror only.
'''
(P/'completion.md').write_text(text)
print('Verified complete:',len(live['runtimeHashes']),'runtime hashes; 924 regression tests; 56 browser checks')
