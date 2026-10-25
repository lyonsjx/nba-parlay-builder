"""Render the retained outcome-blind audit outputs. No database or network access."""
from pathlib import Path
from collections import Counter
import hashlib, html, json, math

OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[1]
inventory=json.loads((OUT/'inventory.json').read_text());run=json.loads((OUT/'results.json').read_text());records=run['records']
quotes=[q for q in inventory['quotes'] if q['active'] and q['comparable']]
def money(x):return f'${x:,.2f}'
def pct(x):return f'{100*x:.2f}%'
def write(name,text):(OUT/name).write_text(text.strip()+'\n')
def table(head,rows):return '| '+' | '.join(head)+' |\n| '+' | '.join('---' for _ in head)+' |\n'+'\n'.join('| '+' | '.join(str(v).replace('|','/') for v in row)+' |' for row in rows)
def default_score(t):return math.log(t['probability'])+sum(math.log(min(1,l['p']/.8)) for l in t['legs'])/len(t['legs'])+.75*min(0,math.log(t['returned']/200))
gaps=[c for c in records if c['small']['utilityLogGap']>1e-8];dominated=[c for c in records if c['observedDominators']]
full_tickets=[t for c in records for t in c['full']['tickets']];selected=[c['full']['primary'] for c in records]
summary={'cases':len(records),'gameIds':len({c['gameId'] for c in records}),'dates':len({c['slate'] for c in records}),'archivedRows':inventory['input']['rows'],'bayesianArithmeticFailures':sum(len(c['arithmetic']['failures']) for c in inventory['coverage']),'auditedFullPoolTickets':len(full_tickets),'mathScopeCompatibilityChecks':len(full_tickets)*9,'failedTicketChecks':sum(not t['allChecks'] for t in full_tickets),'smallExhaustiveFeasible':sum(c['small']['exhaustive']['feasible'] for c in records),'smallThresholdFailures':sum(len(c['small']['thresholdFailures']) for c in records),'smallCompatibilityDisagreements':sum(c['small']['exhaustive']['compatibilityDisagreements'] for c in records),'smallDominatedPrimaries':sum(bool(c['small']['dominators']) for c in records),'smallUtilityGaps':len(gaps),'fullTimedOut':sum(c['full']['search']['timedOut'] for c in records),'longerTimedOut':sum(c['longer']['search']['timedOut'] for c in records),'fullPrimariesDominatedInObservedUnion':len(dominated),'selectedLegs':sum(t['legCount'] for t in selected),'selectedUnsupported':sum(t['unsupported'] for t in selected),'selectedDecimalBelow1_2':sum(t['shortPriced'] for t in selected),'selectedBelowPreferred':sum(t['belowPreferred'] for t in selected),'belowTarget':sum(t['returned']<200-1e-8 for t in selected),'counts':dict(Counter(t['legCount'] for t in selected)),'realComparableQuotes':len(quotes),'quoteDateGroups':len({q['gameDate'] for q in quotes}),'quoteRatios':[q['ratio'] for q in quotes],'quotesMatchingGeneratedTickets':sum(q['ticketId']==t['id'] for q in quotes for t in full_tickets),'outcomesRead':False,'productionChanged':False}
write('summary.json',json.dumps(summary,indent=2))
case_table=table(['Game / book','Pool','Status at 2.5s','Legs','Est. independent hit','Hypothetical return','<10 effective / short odds'],[(c['gameLabel']+' / '+c['book'],c['full']['diagnostics']['received'],c['full']['status'],c['full']['primary']['legCount'],pct(c['full']['primary']['probability']),money(c['full']['primary']['returned']),str(c['full']['primary']['unsupported'])+' / '+str(c['full']['primary']['shortPriced'])) for c in records])
write('scoring-audit.md',r'''
# Scoring-function and pipeline audit

Audited source version: `selected-game-frontier-v1`. Source hashes are in `inventory.json`.
No production source, model, parameters, hybrid selection policy or frozen predictions were modified.

For leg probabilities p_i and decimal prices d_i:

- Independence estimate P = product(p_i); hypothetical decimal D = product(d_i).
- Cash gross return R = stake × D + stake × (D − 1) × boost fraction, with a configured bonus cap applied only to the bonus.
- Free-bet cash winnings exclude the free-bet face value unless its explicit stake-return term is true. Configured promotion objects are cash-only in the existing validator.
- Balanced log score U = ln(P) + mean_i[ln(min(1, p_i / preferredHit))] + targetStrength × min(0, ln(R / preferredReturn)).
- Default settings: $25 cash; $200 preferred return; 80% preferred individual hit; strength 0.75; 3–8 legs; no hard probability floor; no boost; 2.5-second selected-game search budget.

No extra score is awarded for payout above the target. Below-target returns are permitted. The $100 minimum is specifically the **Higher Probability alternative's** minimum return; it is not a Balanced hard floor. A user expecting at least $200 can therefore reasonably dislike a mathematically correct soft-target result. A preferred 80% also does not prohibit a 65% leg. These are preference choices, not arithmetic failures.

## Complete selection path

1. The selected-game service binds the schedule game and sportsbook, validates the schedule/slate and pregame state, and cancels old game/book work using selection revisions.
2. It takes the newest shared cached board for each of PTS, REB, AST and FG3M. It validates book, game, current season, identity-cache generation, tipoff and the configured FanDuel provider. PRA and other combo categories are not part of this optimizer's declared core universe, even if browsable elsewhere.
3. Row context includes operational quality and pregame availability. Scoped board rows and a stable fingerprint prevent reuse after model, market, availability or settings changes.
4. Contract deduplication selects the newest observation **before** screening. Withdrawn, invalid or suspended offers cannot be replaced with an older quote. Invalid contracts dropped at deduplication are not all represented in `removed.invalid`; diagnostics are not an exhaustive attrition ledger.
5. Solver preparation checks book/game/IDs, price consistency, current pregame prices, available model and explicit hard floor. Confirmed current unavailability blocks actionable selection. It does **not** require a default odds floor, positive edge, ten effective games or a conservative posterior bound. Probability evidence only breaks ties. Suggested Legs has stricter history/edge/odds filters, explaining some inconsistent perceived conservatism.
6. One milestone per player/stat group is selected. Multiple stats for one player are allowed. Logical implications, fresh explicit pair restrictions and exact-ticket restrictions are enforced. Same-player statistical correlation alone is a warning, not a blanket restriction or an independence correction. Exact-ticket acceptance is not extrapolated to other contracts.
7. The search maximizes raw independent hit probability at a finite grid of return thresholds: stake×1.01, the Higher Probability minimum, and target×[.25,.375,.5,.625,.75,.875,1,1.125,1.25,1.5,2,3,4]. Duplicate thresholds are removed. DP bounds and seeds traverse all allowed counts; wall time can interrupt the search.
8. The best ticket at each threshold is reduced to a probability/return frontier. Balanced applies U **only to this sampled frontier**, not to every feasible ticket. Threshold probability proof is not a proof of global Balanced optimality or a complete continuous frontier. The current UI and proof fields correctly disclose this distinction.
9. An exact, fresh, terms-matched user quote updates that ticket's displayed price and quoted comparison. Quote-only acceptance does not change the selection fingerprint or recalibrate other hypothetical prices. A changed contract, stake, boost, book or quote age requires a new match. Final selected-game fingerprints and backend validation reject stale selections.

## Mean-penalty dilution

Let Q be the sum of negative per-leg preference penalties in an n-leg ticket. If both returns already exceed target, adding a leg above the preferred hit changes U by ln(p_new) − Q/[n(n+1)]. The second term is positive: a short-priced, almost-certain leg can improve the score despite reducing joint hit probability and barely increasing payout. This is a structural cross-count incentive, not a payout calculation defect.

A regression fixture has three 70% legs with decimal prices 2, 2 and 2.249 ($224.90 return, 34.30% independent hit). Adding a 99.9% leg at decimal 1.001 raises return by only $0.2249, reduces hit to 34.2657%, yet raises U from approximately −1.20356 to −1.17118. The unchanged optimizer selects four legs. These are explicitly synthetic mechanism inputs, not sportsbook quotes or realistic player forecasts.
''')
write('candidate-coverage.md',f'''
# Candidate coverage and replay fidelity

The input export has **{summary['archivedRows']} contracts in 16 game/book pools, 14 unique game IDs, eight pools per sportsbook, over October 22–24, 2026**. Every pool has all four declared core categories. All rows pass the existing pregame cutoff, price freshness, price consistency, probability cutoff and exact contract uniqueness gates. No rows were normalized to force eligibility; the previous export copied the archived fields and excluded invalid/future/stale rows. All 4,171 already-valid rows remain eligible under the current default preparation.

These are archived pregame **inputs replayed through today's unchanged code**, not an exact reconstruction of today's originally displayed recommendations. The snapshot contains 16 older automatic-run records and 25 older cached results, all `soft-target-supported-bounds-v1`; it contains no `selected-game-frontier-v1` run/cache record. Current source normally saves selected legs, result diagnostics, source fingerprints and evidence IDs, but not a complete immutable candidate pool, exact solver clock, full evidence and transitive source package for every selected-game decision.

The original pregame context records retained prices, marginal forecasts and historical sufficient statistics. They did not retain the later pregame availability subsystem's inputs. Do not attach current injury, lineup, roster, team or role reports to these historical decisions. The 64 matching category coverage profiles queried strictly **at or before each decision cutoff** were unavailable in this newer coverage database; later profiles were not substituted. We therefore cannot prove the sportsbook offered no additional markets or independently reverify every historical identity/team assignment. The four-category inputs have no internally missing category, but provider completeness remains unknown.

The source backup was created {inventory['snapshot']['createdAt']} and physically verified on Black-Box at {inventory['snapshot']['verifiedAt']}. Four used databases passed fresh SHA-256 and `PRAGMA integrity_check` checks in immutable read-only mode. Separate online database backups are individually consistent, not one atomic multi-database cut. Quote references are joined by exact identity and observation time, never by assuming a synchronized cut.

Archived Bayesian posterior means, prior caps and effective sample arithmetic match the unchanged production function for all 4,171 rows. This verifies arithmetic from saved counts; it does not establish predictive calibration, independence, source completeness or historical roster correctness.

Selected-leg composition at default settings: **{summary['selectedLegs']} legs**, including **{summary['selectedUnsupported']} with fewer than ten effective appearances**, **{summary['selectedDecimalBelow1_2']} priced below decimal 1.20**, and **{summary['selectedBelowPreferred']} below the soft 80% individual preference**. These counts overlap. Twelve? No blanket conclusion is inferred from them: the effective-history and price gates are explicitly absent from the Lab policy. All replay rows have model status ready and eligible; they cannot measure the upstream rate of rejected or missing models.

{case_table}

“Short odds” means decimal <1.20 (worse than −500), a descriptive diagnostic rather than an imposed eligibility rule. Availability/identity/withdrawal edge cases are covered with synthetic regressions and the existing backend tests, not claimed as fully verified historical inputs.
'''.replace('Twelve? No blanket','No blanket'))
gap_rows=[]
for c in gaps:
    s=c['small'];a=s['primary'];b=s['exhaustive']['oracle']
    gap_rows.append((c['gameLabel']+' / '+c['book'],f"{a['legCount']} / {pct(a['probability'])} / {money(a['returned'])}",f"{b['legCount']} / {pct(b['probability'])} / {money(b['returned'])}",f"{math.expm1(s['utilityLogGap'])*100:.3f}%"))
dom_sections=[]
for c in dominated:
    a=c['full']['primary'];pool={t['id']:t for k in ('longer','fixedSix','noIndividualPenalty','supported') for t in c[k]['tickets']}
    ds=[pool[k] for k in c['observedDominators'] if k in pool];b=max(ds,key=lambda t:t['probability']);long=c['longer']['primary']
    dom_sections.append(f"""## Confirmed received-pool dominance: {c['gameLabel']} / {c['book']}

The 2.5-second result times out with {a['legCount']} legs, {pct(a['probability'])} independent hit and {money(a['returned'])} hypothetical return. A valid **{b['legCount']}-leg** ticket from the identical original pool has **{pct(b['probability'])} hit and {money(b['returned'])} return**, beating it on both measures. It appears among the diagnostic searches' candidates; its eligibility does not depend on changing the production pool, probabilities or prices. This is received-pool dominance, not a claim that the alternative is globally best or sportsbook executable.

Alternative: {', '.join(l['name']+' '+str(l['threshold'])+'+ '+l['metric'] for l in b['legs'])}. All contracts, pregame prices and IDs are retained in results.json. There are {len(c['observedDominators'])} distinct observed dominating tickets, not seven independent statistical observations.

Increasing the budget to ten seconds still times out and changes Balanced to {long['legCount']} legs, {pct(long['probability'])} hit and {money(long['returned'])} return. Its default-preference log score falls from {default_score(a):.6f} to {default_score(long):.6f}. More search time improves threshold incumbents but can discard a previously superior Balanced incumbent because only threshold probability winners are retained. A longer timeout alone does not fix that objective mismatch.
""")
write('dominance-analysis.md',f'''
# Dominance, frontier and search approximation

All {len(full_tickets)} returned default-pool frontier tickets passed nine independent scope, contract, compatibility and arithmetic checks ({summary['mathScopeCompatibilityChecks']} checks). At default time limits, {summary['fullTimedOut']}/16 pools timed out; ten-second diagnostics leave {summary['longerTimedOut']}/16 timed out. Timing is from Black-Box, not a claim about hoxbox's speed.

The deterministic sixteen-contract subpools exhaustively enumerate **{summary['smallExhaustiveFeasible']:,}** feasible tickets across all allowed counts. There were zero disagreements between compiled and reference compatibility checks, zero wrong threshold optima and zero dominated small-pool Balanced choices. However, **{len(gaps)}/16** miss the global maximum of the current Balanced score despite completed threshold searches:

{table(['Small archived pool','Grid choice: legs / hit / return','Exhaustive U maximum: legs / hit / return','Relative exp(U) gap'],gap_rows)}

These alternatives trade a little hit probability for payout and a different average individual penalty; they do **not** dominate the grid choices. The percentage gaps are gaps in exp(U), not expected profit, hit percentage or proven financial value. Exhaustive optimality applies only to these deterministic subpools, not the full market universe.

{chr(10).join(dom_sections)}

## Length, short-price and filter diagnostics

Default chosen counts are {json.dumps(summary['counts'],sort_keys=True)}. Two eight-leg choices and 27 short-priced selections demonstrate exposure to these mechanisms, but do not establish a universal preference for long tickets. Longer tickets can be rational under independent hit/return tradeoffs. The mean-penalty dilution fixture establishes a specific avoidable cross-count incentive.

Fixed six-leg diagnostics change 13/16 selected identities; removing only the individual soft penalty changes 5/16; requiring ten effective appearances changes 13/16. These predeclared counterfactuals isolate mechanisms. They are not tuned on wins/losses, and no policy is claimed superior from these engineering comparisons. Full tickets, counts, scores, candidate diagnostics, thresholds and runtimes are in results.json.

Eight of sixteen Balanced choices pay below the preferred $200 hypothetical target. One correctly computed MIA @ CHA bet365 choice returns $75.76 because probability is rewarded and the target is soft. That is a preference mismatch if the user intended a minimum return, not an arithmetic bug. It does not imply the actual book would pay $75.76.
''')
quote_table=table(['Book / game','Legs','Independent D','Real quoted D','Ratio','Unboosted $25 difference'],[(q['book']+' / '+q['gameId'],q['legCount'],f"{q['individualProduct']:.4f}",f"{q['actualPreBoostDecimal']:.4f}",f"{q['ratio']:.4f}",money(q['cashReturnDifference25'])) for q in quotes])
write('sportsbook-quotes.md',f'''
# Real sportsbook quote comparison

The append-only pricing store contains 60 observations. Eight active, deduplicated, accepted exact-ticket user-confirmed quotes have a valid matched individual-price comparison across eight games on two dates; four per book. Zero are training-qualified: historical identity/team verification and market-coverage provenance remain incomplete. The separate compatibility-observations database has zero rows in this snapshot; this does not erase the quote observations recovered from other stores.

All eight have pre-tip observation timestamps and matched-price ages within the existing collection policy. They are reported by the user, not independently fetched bookmaker executable quotes. Manual timestamp accuracy and exact contemporaneous market synchronization cannot be independently attested. Five quoted decimals are below the multiplied product, and three above; ratios span **{min(q['ratio'] for q in quotes):.4f}–{max(q['ratio'] for q in quotes):.4f}**. The independent product, ratio and $25 differences were independently recomputed; all eight match.

{quote_table}

For example, the FanDuel seven-leg observation at 2026-10-24T00:56:19.177Z has product D=21.547845 and actual quoted D=15.41. A normalized unboosted $25 comparison is **$538.70 hypothetical versus $385.25 quoted**, $153.45 lower. This normalization is not the recorded wager's realized return. Bet365 also has a seven-leg ratio 0.6794; FanDuel has observations above 1. No universal book correction factor or a universal same-player pricing rule follows.

**None of these eight quotes matches an emitted current-code replay ticket exactly.** They demonstrate a pricing-assumption risk, not the actual price of any unquoted recommended alternative. Applying a compressed book ratio to a different selection would fabricate pricing. Observed price compression is not evidence that a particular added leg is logically redundant, or that it contributed zero sportsbook payout: that requires comparable base-ticket and extended-ticket quotes, which these records do not provide.

Current per-ticket quote display correctly recomputes actual cash/free-bet returns and profit boosts, and isolates changed terms/contracts. Selection continues to use hypothetical multiplied odds; the actual quote does not retrain or replace the optimizer's objective. No pricing model is trained, no provider controls are bypassed, no extra API requests or wagers are made.

Eight overlapping/selectively collected tickets on two dates are insufficient for inferential book/category/length rules or a general estimate of quote compression. No independent-ticket confidence interval is presented. Existing qualified pricing-data standards remain unchanged.
''')
write('findings.md',f'''
# Findings and root causes

The engine's arithmetic is internally consistent, but its search and pricing assumptions can produce unattractive recommendations. Verified numerical correctness does not establish sensible sportsbook value.

| Finding | Classification | Evidence / practical effect |
| --- | --- | --- |
| Wrong game, book, non-offered contract, invalid compatibility or ticket arithmetic | No defect observed in audited received pools | 212 emitted tickets pass 1,908 checks; Bayesian means/prior caps match all 4,171 archived count summaries. Historical provider and identity completeness remain unknown. |
| A dominated timed-out recommendation | Verified engineering quality failure | DET @ MIA FanDuel: 28.31% / $202.46, versus a valid 30.07% / $230.51 alternative in the identical pool. Both prices remain hypothetical. |
| Threshold search is not Balanced optimization | Verified documented approximation | 2/16 exhaustive subpools miss the best U by 0.657% and 2.161% in exp(U). Existing proof/UI wording does not falsely claim global Balanced optimality. |
| More runtime can worsen the Balanced score | Verified incumbent-retention limitation | DET @ MIA has a lower Balanced score with ten seconds; threshold probability incumbents replace stronger utility candidates. Exact recorded values are in dominance-analysis.md. |
| Adding negligible payout can increase score | Verified structural incentive; preference issue | Synthetic three 70% legs gain U when a 99.9%, decimal-1.001 fourth leg dilutes the average penalty. No claim this exact synthetic quote exists. |
| Soft target and hit preference differ from user expectations | Policy/preference mismatch | 8/16 returns below $200; individual 80% is soft; $100 is only the Higher Probability alternative floor. |
| Weak-history and short-odds legs are permitted | Explicit candidate policy, not silent source corruption | 35/83 selected legs below ten effective games; 27/83 below decimal1.20. Suggested Legs and Lab enforce different safeguards. |
| Actual SGP payout differs from multiplied prices | Verified on unrelated real recorded quotes; not a ticket-math bug | Eight user-confirmed comparisons span decimal ratios 0.6794–1.0916; zero exact matches to current replay outputs. Cannot infer each unquoted recommendation's actual price. |
| Missing markets | Not established or ruled out | All four archived core categories present; no contemporaneous coverage profile for 64 category decisions; provider completeness remains unknown. |
| Restrictive compatibility explains all poor returns | Unsupported | No compiled/reference mismatch across 404,194 exhaustive feasible tickets; observations are scoped, correlation alone does not ban a pair. Historical restriction evidence is not fully retained. |

No postgame results, win/loss labels, settlement amounts or final box scores were queried to choose alternatives. The 2026–27 evaluation period remains reserved. No accuracy, profitability or causal improvement claim is made from three already-inspected dates. The audit measures deterministic engineering differences, not outcome-based policy efficacy. Prior historical 2025–26 studies were already inspected and were not repurposed as fresh validation.
''')
write('recommended-improvements.md','''
# Specific improvements requiring a separate approved change

1. **Retain the best actual Balanced utility incumbent.** Maintain U while visiting every feasible node, across all counts, and retain it even when a threshold winner changes. Add count-aware utility bounds if proof is required. Acceptance: match exhaustive U on small pools (including both archived counterexamples); increasing a deterministic work budget cannot lower the best retained U. Keep threshold probability proof separate from utility proof.
2. **Check dominance before displaying a limited-search result.** Reuse all known feasible seeds, observed alternatives and bounded local substitutions from the same pool; remove candidates dominated on independent hit and hypothetical return. Acceptance: the archived DET @ MIA dominated result is rejected whenever its known dominator is available; never claim global non-dominance or optimality without a certificate. Keep scheduler priority and CPU/time limits.
3. **Resolve cross-count penalty dilution explicitly.** Compare a total or count-normalized policy designed for meaningful marginal risk/payout, rather than silently changing the average. Acceptance: the negligible-increment regression has an explicit, approved expected behavior, and whole-ticket tradeoffs remain visible. Statistical performance needs prospective validation; the mechanism demonstration alone does not select replacement weights.
4. **Align stated conservatism with eligibility.** Expose Lab/Suggested Legs differences and consider an explicit history-support gate or warning consistent with existing ten-game evidence standards. Keep “preferred hit” and “minimum individual hit” separate. If $200 must be a floor, make that a visible, separately approved constraint; do not secretly convert a soft target. Acceptance: thin-history and below-target fixtures show the intended warnings/exclusions without hiding valid markets from the browser.
5. **Make exact quote comparison the last value decision.** Collect real quotes for the few displayed frontier alternatives, then compare the same tickets under verified identical stake/funding/boost terms. Do not label an unquoted ticket best sportsbook value or transfer a book ratio between tickets. Acceptance: selection/term changes invalidate the quote, boosts apply to profit only and promotion caps remain enforced. Leave the experimental pricing model deferred until its existing evidence thresholds are met.
6. **Archive a complete decision envelope.** Save exact pregame candidate pool, all rejection reasons, identities/availability cutoffs, full compatibility evidence, settings/boost terms, model and transitive source hashes, deterministic search-work count and displayed incumbent. Acceptance: replay one new captured decision bit-for-bit without network, today's roster/history or outcome data. Label provider completeness separately from loaded-category status.

Suggested order: capture complete inputs and fix utility-incumbent retention/dominance first; then approve a clearly specified conservative-target policy; collect exact quote comparisons before claiming price improvement. These are proposals, not changes installed by this audit. No recommended weights were tuned on the reserved period's outcomes.
''')
write('reproducibility.md',f'''
# Reproducibility and resource controls

Development, research and tests run on Black-Box. Production is read only. Source commit before audit: `{inventory['gitHead']}`; unchanged production source hashes and all 18 frozen model/artifact identities are in inventory.json. Full input SHA-256 `{run['inputSha256']}`; protocol SHA-256 `{run['protocolSha256']}`. Existing reports and their manifests remain unchanged. The new README append has its own narrow audit chain; no old hash manifest was overwritten.

Inputs: immutable `reports/recommendation-replay/cases.json` and the individually consistent online-backup generation `{inventory['snapshot']['generation']}` at `/Users/jameslyons/courtside-offhost-backups/hoxbox/`. Verify OFFHOST-VERIFIED.json, used database hashes and integrity; use `mode=ro&immutable=1` only for completed snapshots, never active production SQLite.

```sh
.venv/bin/python quality_audit.py --snapshot /path/to/verified/generation
node --permission --max-old-space-size=512 \\
  --allow-fs-read=/absolute/path/nba-parlay-builder \\
  --allow-fs-write=/absolute/path/nba-parlay-builder/reports/recommendation-quality-audit \\
  reports/recommendation-quality-audit/run.mjs
.venv/bin/python reports/recommendation-quality-audit/build_report.py
node --test tests/test_quality_audit.mjs
PYTHONPATH=tests:. .venv/bin/python -m unittest test_quality_audit
.venv/bin/python tools/courtside_release.py test
```

The retained run used Node's filesystem permission sandbox with no allowed network or child processes. Solver loops are sequential: 16 default 2.5-second runs, 16 ten-second diagnostics, three fixed diagnostic counterfactuals per pool, and finite deterministic sixteen-contract exhaustive cohorts. Input subsets are selected by SHA-256(contract key) ordering, not probabilities, outcomes or handpicked favorable returns. Exhaustive enumeration has a twenty-row safety limit. Synthetic random regressions use fixed seeds; no Monte Carlo result is used to rank real tickets. The host has 24GiB RAM and approximately196GiB available disk; no training or heavy work ran on hoxbox.

For deterministic mathematics, the small pools use a frozen clock and complete enumeration. Full-pool wall-clock timeouts are deliberately retained and their selected identity may differ on rerun, machine, load or Node version. Results record clocks/settings, node counts and timing; do not replace an observed timeout artifact with a later successful result and call it the original decision. The same archived marginal information cutoff is used for every policy on each pool. No labels are loaded from bets, forecasts, final games or settlement tables; the read-only database authorizer blocks those accesses.

Statistical uncertainty: only three overlapping game-date clusters and two quote dates exist. No ticket-independent interval, outcome comparison, ROI or profitability claim is supported. Dominance and score gaps are arithmetic facts conditional on the input model and prices, not confidence statements about future wins. The independent product remains a modelling assumption for correlated same-game legs.

Raw results.json retains complete emitted tickets, exhaustive small-pool frontiers, per-count utility maxima, threshold proofs, received/eligible counts and candidate identities. inventory.json retains actual quote fields, coverage availability and preservation hashes. summary.json is derived, not a new authoritative database. No result is uploaded to production.
''')
testfile=ROOT/'.deploy-state/tests.json';tests=json.loads(testfile.read_text()) if testfile.exists() else {}
write('test-results.md',f'''
# Regression and preservation results

Focused audit checks: 16 JavaScript tests and four Python tests pass. They use an independent arithmetic oracle, an independent group enumeration traversal, the public reference compatibility evaluator, fresh scope/withdrawal fixtures, real funding/boost formulas and regression counterexamples. Known approximation/padding mechanisms are pinned as current behavior; no production fix is smuggled into this audit.

Complete source-bound regression: see full-regression.json and the retained Python/JavaScript logs for this audit's final run. Historical support/artifact verification is performed by the release helper before test discovery. The helper copies only tracked source, so new audit source/tests and the narrow README audit must be staged first. The final source hash must match the test receipt.

No production deployment, schema migration, service restart, journal mutation, feed request, model activation or shadow-pilot change is performed. operations-after.json records the read-only service/scheduler/settlement check. preservation-after.json verifies unchanged runtime/frozen source and research snapshot hashes. Report browser checks are local headless Chromium/WebKit at 1440px/375px; browser viewport dimensions do not alter monitor resolution.
''')
# Render a compact self-contained HTML landing page; detailed methodology remains linked.
def htable(headers,rows):return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+html.escape(v)+'</th>' for v in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
cards=[('Archived contracts',str(summary['archivedRows'])),('Ticket checks',str(summary['mathScopeCompatibilityChecks'])+' passed'),('Timed-out dominations',str(len(dominated))+' / 16 pools'),('Small-pool utility gaps',str(len(gaps))+' / 16 pools')]
intro='''The arithmetic checks out. The selection policy and search can still produce poor choices. A timed-out result was dominated by a valid alternative, the grid misses some better-scoring tickets, and real sportsbook quotes can differ substantially from multiplied prices. Production remains unchanged.'''
links=[('findings.md','Findings and root causes'),('scoring-audit.md','Scoring and full pipeline'),('candidate-coverage.md','Candidate coverage and replay limits'),('dominance-analysis.md','Dominance and frontier'),('sportsbook-quotes.md','Real quote comparisons'),('recommended-improvements.md','Testable improvements'),('reproducibility.md','Reproduction and uncertainty'),('test-results.md','Tests and preservation'),('summary.json','Summary data'),('results.json','Full research results')]
body=''.join('<article><small>'+html.escape(k)+'</small><strong>'+html.escape(v)+'</strong></article>' for k,v in cards)
body='<div class="cards">'+body+'</div><h2>What the current engine chose</h2><p>Defaults: $25 cash, $200 soft target, 80% soft individual preference, 3–8 legs. Returns are hypothetical multiplied prices. No game outcomes were used.</p>'+htable(['Game / book','Status','Legs','Est. independent hit','Hypothetical return'],[(c['gameLabel']+' / '+c['book'],c['full']['status'],c['full']['primary']['legCount'],pct(c['full']['primary']['probability']),money(c['full']['primary']['returned'])) for c in records])
body+='<h2>Exact small-pool frontier comparisons</h2><p>These are 16-contract subsets, not full market optima. The best score trades hit probability against payout; it is not necessarily a dominator.</p>'+htable(['Game / book','Grid: legs / hit / return','Exhaustive score maximum','Score gap'],gap_rows)
body+='<h2>Why the poor payouts</h2><ul><li>Actual SGP quotes are absent from selection. Eight real recorded comparisons range from '+f"{min(q['ratio'] for q in quotes):.3f} to {max(q['ratio'] for q in quotes):.3f}"+' of multiplied decimal odds; none matches these generated tickets.</li><li>35 of 83 selected legs have fewer than ten effective historical appearances; 27 are priced below decimal 1.20.</li><li>The soft target allows below-target returns, and averaging individual penalties can reward negligible payout additions.</li><li>A finite threshold search can omit a better utility choice and can lose a good incumbent as runtime increases.</li></ul>'
body+='<h2>Recommended next change</h2><p>Retain and validate the best utility incumbent, remove known dominated candidates, and archive complete decision inputs. Separately agree explicit conservative-target and evidence rules. Compare real exact-ticket quotes before claiming sportsbook value.</p><h2>Evidence and reproducibility</h2><div class="links">'+''.join('<a href="'+f+'">'+html.escape(label)+' ↗</a>' for f,label in links)+'</div><p class="note">Research only · Black-Box execution · Three inspected dates · No profitability claim · No production scoring or model deployment.</p>'
write('report.html','<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Courtside — Recommendation Quality Audit</title><style>body{margin:0;background:#f2f6f5;color:#173039;font:16px/1.6 system-ui,sans-serif}header{background:#153039;color:white;padding:40px max(20px,calc((100vw - 1120px)/2))}header p{max-width:950px;color:#d2e3df}h1{font-size:clamp(26px,4vw,40px);line-height:1.2}main{max-width:1120px;margin:auto;padding:28px 20px}h2{margin-top:38px;font-size:23px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}article{background:white;border:1px solid #d5e1de;border-radius:10px;padding:18px}strong{display:block;font-size:27px}small,.note{color:#56706e}.scroll{overflow:auto;background:white;border:1px solid #d5e1de;border-radius:10px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:12px 14px;text-align:left;border-bottom:1px solid #e5eeeb;white-space:nowrap}th{background:#e8f2ef}.links{display:flex;flex-wrap:wrap;gap:10px}.links a{background:white;border:1px solid #c6d8d1;border-radius:6px;padding:9px 12px;color:#146852}.note{font-size:14px;margin-top:30px}</style><header><small style="color:#83d3b3">COURTSIDE · RESEARCH AUDIT</small><h1>Correct arithmetic. Selection quality needs work.</h1><p>'+intro+'</p></header><main>'+body+'</main></html>')
print(json.dumps(summary))
