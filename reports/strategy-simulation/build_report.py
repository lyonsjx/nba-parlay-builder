"""Render the simulation's actual coverage and results, including withheld values."""
from pathlib import Path
from collections import Counter
import csv,html,json

OUT=Path(__file__).resolve().parent
a=json.loads((OUT/'eligibility-audit.json').read_text());s=json.loads((OUT/'comparison-results.json').read_text());g=json.loads((OUT/'generation-receipt.json').read_text());cases=json.loads((OUT/'cases.json').read_text())
scored=s['scoredTickets'];reserved=not bool(s['outcomeAuthorization']);cache={v['game_id'] for vs in a['finalCacheInventory'].values() for v in vs};cache_cases=sum(c['gameId'] in cache for c in cases)
fmt=lambda v,kind='': 'Unavailable' if v is None else f'${v:,.2f}' if kind=='cash' else f'{100*v:.1f}%' if kind=='p' else f'{v:.2f}'
def write(name,text):(OUT/name).write_text(text.strip()+'\n')
def table(headers,rows):return '| '+' | '.join(headers)+' |\n| '+' | '.join('---' for _ in headers)+' |\n'+'\n'.join('| '+' | '.join(str(v) for v in row)+' |' for row in rows)
rows=[(p['policyId'],p['selectedTickets'],fmt(p['meanLegs']),fmt(p['meanEstimatedProbability'],'p'),fmt(p['meanHypotheticalReturn'],'cash'),str(p['accuracy']['n']),fmt(p['accuracy'].get('hitFrequency'),'p'),fmt(p['accuracy'].get('brier')),p['matchingQuotes']) for p in s['policies']]
headers=['Strategy','Selected','Mean legs','Mean model joint hit','Mean hypothetical return','Graded','Ticket hit rate','Brier','Exact quotes']
definitions=[('flex-balanced','3–8 legs; current sampled-frontier Balanced preference; $200 soft target'),('fixed-six','Exactly six legs; otherwise identical Balanced settings'),('higher-probability','Highest model probability on the sampled frontier with return >=$100; no fallback below that return'),('higher-payout','Highest model probability on the sampled frontier with return >=$300 and ticket probability >=10%; no relaxed fallback'),('floor-70 / floor-80 / floor-90','Balanced with explicit 70/80/90% per-leg probability floors'),('target-100 / target-400','Balanced with a $100/$400 soft preferred return')]
write('strategy-definitions.md',f'''
# Strategy definitions

{table(['Identifier','Predeclared selection rule'],definitions)}

All strategies use **$25 fixed virtual cash stake, zero boost**, one sportsbook and exactly one game per ticket, PTS/REB/AST/FG3M contracts from the same archived snapshot, 3–8 legs except fixed-six, preferred individual hit80%, targetStrength0.75, and unchanged archived Bayesian marginal estimates. These are paper policies, not proposed wagers. They are not summed as one portfolio and never change actual stake sizes. Historical promotion eligibility/terms cannot be reconstructed, so no boost is invented.

Selections use the **unchanged** `selected-game-frontier-v1` solver and compatibility rules. All policies and constants are fixed before outcome access. Higher Probability / Higher Payout choose their declared objectives on the same sampled frontier; they do not claim a complete frontier or a global best utility. Floors are hard; return targets remain soft. The 90% floor can rationally produce a $42 average return under these settings, rather than meeting the $200 preference.

Computational allowance: 4,096 logical clock checks, one every64 search nodes, approximately262,144 nodes. The 2,500ms sentinel is a deterministic stop signal, **not a wall-time benchmark**. Measured wall time is separately recorded. All policies receive the same work allowance; a smaller filtered pool may finish while a full pool does not. Identical searches are reused for the role alternatives. Per-record solver completion, nodes and proof scope remain visible.

Current search limitations from the prior quality audit remain: some Balanced utility maxima are missed by the threshold grid, and limited-search outputs can be dominated. This research does not patch production scoring or substitute a new optimizer. Comparisons measure these implemented policies under a declared allowance, not unconstrained mathematical strategy optima.
''')
write('data-eligibility-audit.md',f'''
# Data eligibility and limitations

The consistent verified off-host generation `{a['generation']}` was created {a['snapshotCreatedAt']} and verified at {a['offhostVerifiedAt']}. The three used SQLite snapshots passed fresh hashes and integrity checks. They are individually consistent backups, not a simultaneous cross-database transaction. All reads use completed immutable copies on Black-Box; production databases are not modified.

There are **{len(a['contexts'])} archived contexts**, yielding **{a['eligibleCases']} first-valid book/game/date snapshots**, **{a['uniqueGames']} unique games** and **{a['caseRows']:,} valid contracts**. Date counts are `{json.dumps(a['caseDateCounts'],sort_keys=True)}`. Unlike the earlier sixteen-case engineering subset, this simulation uses every eligible first snapshot. Later contexts are not used to cherry-pick improved prices or outcomes. Invalid/stale/future/history-unverified rows are excluded with counted reasons in eligibility-audit.json; incomplete market pools and solver failures remain visible.

Each accepted price/model cutoff precedes tipoff. Prices must be present, consistent and <=15min old, with no provider timestamp after the decision. Current/prior histories must have been completed and fetched before the cutoff. The player IDs, exact offered thresholds and forecast means are reused rather than regenerated from postgame data. No later injury/lineup/availability report is added. Missing historical identity, restriction and provider-completeness evidence remains a limitation rather than assumed complete.

Older 2024–25/2025–26 player-stat and synthetic research datasets lack contemporaneous actual sportsbook market pools. They cannot be used to backfill prices or claim faithful SGP strategy replay. There are **{a['nonReservedCases']} eligible non-reserved real-market cases**. All42 real cases are within the old replay reservation starting2026-07-01. The old replay protocol and all frozen source/hash manifests are preserved.

The existing final-box cache has metadata for {len(cache)} games and overlaps **{cache_cases}/42** cases. This is only potential label coverage: the inventory reads game IDs/timestamps, not outcome payloads, and does not assume every player participated or every final statistic is valid. For an authorized scoring cohort, missing/DNP/conflicting/incomplete results remain ungradable, never losses or inferred bookmaker voids.

The generated choices are fixed counterfactual policies on archived pregame inputs, **not attested original recommendations**. Original complete execution settings/clocks/source graphs and some historical availability/compatibility records are incomplete. Candidate provider completeness remains unknown. All nine policies share each exact input cohort.
''')
status=('The existing reservation remains active. **No real outcome payloads were loaded and no strategy tickets were graded.** The asynchronous scope question has not authorized releasing October22–24 outcomes. This simulator is ready for an explicitly authorized, isolated retrospective evaluation; it does not silently change the old reservation or the frozen pilot.' if reserved else 'A separate explicit user authorization permits evaluation only on the recorded date scope. It does not release those dates for training/tuning or change the frozen pilot. These are retrospective descriptions, not independent validation.')
write('chronological-evaluation.md',f'''
# Chronological evaluation

{status}

Chronological reporting boundaries were declared in protocol.json before generation:

- October22: early input/implementation audit, three cases.
- October23: development-description period,23 cases.
- October24: later-description period,16 cases.

No policies are fitted or tuned in any period. All nine definitions remain fixed across dates. These dates were already inspected during earlier engineering research; the later date is **not a fresh untouched holdout**. At most three game-date clusters exist, so no independent-validation claim or winner selection is justified even if outcomes are released for description.

{table(headers,rows)}

The probability column is the mean of per-ticket products of archived marginal means under independence. The return column uses multiplied individual prices, $25 virtual stake and no boost. It is a pregame trade-off comparison, not a realized result, executable SGP quote or calibrated joint probability. **Do not interpret model probability as observed ticket hit rate.**

Source/input/model hashes, full selections, exact contracts, timing/completion status and paired same-snapshot comparisons are retained. A completed threshold search proves the specific threshold probability objectives only; it does not prove global Balanced optimality.
''')
write('outcome-comparisons.md',f'''
# Outcome comparisons and calibration

{status}

**Real scored tickets: {scored}.** Hit frequency, Brier score, log loss, probability-bin calibration and per-period outcome comparisons are unavailable when no authorized gradable real cohort exists. They are returned as null/empty results, never zeros or a fabricated 0% hit rate. Full machine-readable fields are in comparison-results.json. The end-to-end scorer is tested using explicitly synthetic pre-reservation inputs and final boxes; those fixtures are not mixed into historical results.

The outcome stage runs only after all378 policy/case selections have been locked by SHA-256. The selector child receives only audited pregame input and a transitive pure-JavaScript source package; outcome files, SQLite databases, network and filesystem writes are inaccessible. Selection locks cannot be altered to improve results after seeing labels.

The scorer reuses archived NBA final-box settlement caches, checks exact game IDs, final status, confirmed player participation and finite nonnegative integer counts. Conflicting cache observations are ungradable. DNP or missing final statistics anywhere in a ticket prevent a conditional full-ticket grade; no bookmaker adjustment is fabricated. Original journal/forecast settlements are never rewritten. These grades measure NBA milestone events conditional on participation, not sportsbook-confirmed cash receipts.

**Matching exact pregame quote references: {sum(p['matchingQuotes'] for p in s['policies'])}.** Quote joins require identical book/contracts, individual price signature, funding/stake/boost, observed no later than the decision and before tipoff, and <=15min age. Later quotes, quotes for different selections, unsynchronized or unsupported observations are not substituted. The actual quoted-return column is therefore unavailable in this run. A manual quote reference would still not establish bet execution, void rules or actual cash settlement.

The existing financial audit's actual wagers and confirmed returns are not relabelled as strategy-simulation winnings. No profitability conclusion is drawn from multiplied odds or research-only outcomes.
''')
write('drawdown-analysis.md',f'''
# Drawdown, variability and exposure

Each policy creates a separate paper portfolio: one $25 selection per eligible book/game case. The run has42 selections per strategy, **$1,050 virtual stake per strategy**, and a maximum daily virtual exposure of **$575** across the23-case slate. Two books may cover the same game; those exposures overlap. The nine strategies are alternatives, not a combined $9,450 wagering recommendation. No actual stake is changed or placed.

Without complete authorized outcome labels and matching prices, **whole-horizon net, drawdown and return variability are unavailable**. Unknown/DNP outcomes are not charged as losses or automatically refunded. The code will refuse to compute a complete path with any ungraded selected ticket or missing requested price. It exposes total virtual exposure and unknown counts separately.

For complete research cohorts, scenario net_i = hypothetical gross return_i × I(all milestones hit) − fixed stake. Net is aggregated by **game date before building the cumulative path**. Maximum drawdown is peak cumulative scenario net minus subsequent cumulative net, starting at zero. End-of-date aggregation avoids inventing a within-night settlement order; intraday drawdown, bankroll requirements and a percentage drawdown are not inferred. Daily net standard deviation and conditional binary-outcome variance are descriptive, with date counts exposed.

Quoted-price scenarios require a matching exact quote for every selected ticket; otherwise quoted drawdown is withheld. Even a complete quote scenario would remain a paper replay, not realized money or independently verified execution. Current real-outcome score count is {scored}; hypothetical and quoted drawdown status for each policy is in comparison-results.json. Synthetic fixtures verify a $175 paper gain followed by two $25 losses produces $125 net and $50 end-of-date drawdown, without presenting that fixture as NBA performance.
''')
write('statistical-uncertainty.md','''
# Statistical uncertainty and overlapping tickets

Do not treat378 policy/case rows, the two books on a game, or repeated player outcomes as independent observations. Policies are paired on identical archived market snapshot IDs. Selection/no-selection rates and missing/DNP grades are reported alongside accuracy; unselected/ungradable cases are never imputed as losses. Comparisons report the common selected and common gradable cohorts.

The primary resampling unit is game date: all games, books and overlapping tickets from a date stay together. The stricter sensitivity uses connected components formed by shared date, game and either policy's selected players; players repeated across dates can collapse many rows into one component. Intervals require at least six independent groups. Seed20261025,1,000 grouped bootstrap draws are fixed; no ticket-wise bootstrap or independence-based simulated return distribution is used.

Only three real dates exist. Outcome intervals are unavailable with zero authorized grades, and pregame probability/return difference intervals are also withheld because three dates do not meet the six-group minimum. If descriptive outcomes are authorized, many repeated players still prevent confident inference. Agreement between models, a large model-implied return or a favorable point estimate cannot replace this evidence.

No strategy is tuned, selected as a winner or promoted from these comparisons. The unchanged Bayesian model's historical studies, including previously inspected2025–26 data, are not called fresh validation. A meaningful future study needs a predeclared untouched later window, many more dates/games, stable input/solver versioning and adequately covered exact-ticket quotes before financial conclusions. No sample size is claimed sufficient merely because it passes a numeric minimum.
''')
write('reproducibility.md',f'''
# Reproduction

Use Black-Box, the existing virtual environment and the verified off-host snapshot `{a['generation']}`. No production collector, provider request, credential or production SQLite file is used. One Node child runs at a time with a512MiB V8 old-space cap; all42 cases and nine fixed policies completed in {g['wallSeconds']:.2f}s of measured generation wall time. The machine has24GiB RAM and about196GiB free disk. No simulations run on hoxbox.

The output directory must be fresh for a new generation. Copy the unchanged protocol.json there; existing selections may not be overwritten. Inputs are selected chronologically from completed immutable SQLite backups after receipt/hash/integrity/schema checks. The database authorizer denies cash-wager/settlement-event reads and denies final-box payload reads during inventory/selection. Individually consistent database backups are not assumed atomically synchronized.

```sh
mkdir /absolute/path/to/fresh-run
cp reports/strategy-simulation/protocol.json /absolute/path/to/fresh-run/
.venv/bin/python strategy_simulation.py audit --snapshot /path/to/verified/generation --output /absolute/path/to/fresh-run
.venv/bin/python strategy_simulation.py generate --output /absolute/path/to/fresh-run
.venv/bin/python strategy_simulation.py evaluate --snapshot /path/to/verified/generation --output /absolute/path/to/fresh-run
PYTHONPATH=tests:. .venv/bin/python -m unittest test_strategy_simulation
node --test tests/test_strategy_policies.mjs
.venv/bin/python tools/courtside_release.py test
```

Input SHA-256 `{g['inputSha256']}`; locked selections SHA-256 `{g['lockedSelectionSha256']}`; protocol SHA-256 `{g['protocolSha256']}`. Generation receipts retain Node version and every transitive selector source hash. The actual counterfactual selections are deterministic for the declared logical work budget, unlike wall-time-dependent incumbents. Metrics are derived after selection; labels never enter the worker. Original source/models, historical reports and protected reservations are not modified.

An optional `--outcome-authorization /path/to/reviewed-authorization.json` supports an explicit evaluation-only user-approved date window. Its schema requires scope `strategy-simulation-only`, permission `outcome-evaluation-only`, authority `explicit-user-request`, documentary evidence, and exact from/through dates. This task has not created a release authorization without a user answer. It is not a training/tuning/production-promotion permission. Preserve prior outputs in a separate evaluation directory rather than overwriting an earlier result. The current reviewed implementation limits such an exception to October22–24,2026; extending it requires a separate version/review.

To render these results, run `.venv/bin/python reports/strategy-simulation/build_report.py`. Raw cases, immutable selections, evaluated records, per-date summaries, paired comparisons and source-preservation checks are retained. The report's missing values reflect actual restrictions/coverage, not a failed calculation or a substituted synthetic result.
''')
write('test-results.md','''
# Tests and preservation

Focused checks: **14 Python and six JavaScript tests pass**. They cover the full synthetic snapshot→pregame export→sandboxed policy selection→locked selection→final-box grading workflow, future-data rejection, exact game/book boundaries, fixed stakes, deterministic reproduction, strict floors, explicit objective fallback behavior, quote matching, conditional DNP grading, missing/conflicting finals, source read-only protections, date grouping, drawdown arithmetic and reserved labels never being accessed.

The full source-bound regression receipt and copied Python/JavaScript logs are retained after the final run. Protected model/runtime source and the used snapshot hashes are verified again at completion. README documentation uses a new narrow append audit; old protection manifests are not rewritten.

Development, research, tests and report browser checks run on Black-Box. Production verification is lightweight and read only. No deployment, migration, restart, strategy-setting change, stake change, wager or frozen-pilot change is part of this task. See completion.md and verification.json for final test counts, source digest and service/scheduler/settlement status.
''')
with (OUT/'policy-comparisons.csv').open('w',newline='') as f:
    w=csv.writer(f);w.writerow(headers);w.writerows(rows)
write('summary.json',json.dumps({'cases':a['eligibleCases'],'uniqueGames':a['uniqueGames'],'contracts':a['caseRows'],'dates':a['caseDateCounts'],'strategyCaseSelections':len(cases)*9,'actualScoredTickets':scored,'outcomePayloadsRead':s['outcomePayloadsRead'],'outcomesReserved':reserved,'potentialFinalCacheCases':cache_cases,'exactQuoteMatches':sum(p['matchingQuotes'] for p in s['policies']),'independentValidation':False,'profitabilityEstablished':False},indent=2))
def htable():return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+html.escape(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
links=[('data-eligibility-audit.md','Data eligibility'),('strategy-definitions.md','Strategies'),('chronological-evaluation.md','Chronological comparison'),('outcome-comparisons.md','Outcomes and calibration'),('drawdown-analysis.md','Drawdown and exposure'),('statistical-uncertainty.md','Uncertainty'),('reproducibility.md','Reproduction'),('test-results.md','Tests'),('comparison-results.json','Full results'),('evaluated-records.json','Per-ticket records')]
title='Historical strategies: compare assumptions, preserve evidence'
notice='Outcome results remain reserved. No real ticket hit rates, calibration or drawdown are claimed.' if reserved else 'Retrospective evaluation only. No independent validation, profitability or promotion claim.'
write('report.html','<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside — Historical Strategy Simulation</title><style>body{margin:0;background:#f2f6f4;color:#193237;font:16px/1.6 system-ui,sans-serif}header{background:#173236;color:white;padding:35px max(20px,calc((100vw - 1150px)/2))}h1{font-size:clamp(27px,4vw,40px);line-height:1.2}main{max-width:1150px;padding:25px 20px;margin:auto}.notice{padding:16px;border:1px solid #d9bf8b;background:#fff7e7;border-radius:8px}.scroll{overflow:auto;background:white;border:1px solid #d1dfd7;border-radius:8px}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:12px;white-space:nowrap;border-bottom:1px solid #e4ece8;text-align:left}th{background:#e8f0ec}.links{display:flex;flex-wrap:wrap;gap:10px}.links a{background:white;border:1px solid #c9d9d1;padding:9px 12px;border-radius:6px;color:#14664e}h2{margin-top:32px}.muted{color:#617672;font-size:14px}</style><header><small>COURTSIDE · RESEARCH ONLY</small><h1>'+title+'</h1><p>42 archived game/book cases · 22 games · 10,437 contracts · nine fixed strategies · three dates</p></header><main><div class="notice"><strong>'+notice+'</strong><br>The sample is insufficient to establish a superior strategy, even if retrospective outcome scoring is authorized.</div><h2>Pregame probability / payout trade-offs</h2><p>Means across identical input cases. Probabilities assume independent milestones; payouts multiply individual prices. Neither is observed performance or an executable SGP quote. Fixed virtual stake: $25, no boost.</p>'+htable()+'<h2>What this shows</h2><p>Higher model-probability choices sacrifice hypothetical payout; larger soft targets move the other way. A hard 90% individual floor can produce very small returns because the payout target remains soft. These descriptive differences do not tell us which strategy wins more often or offers better bookmaker value.</p><h2>Coverage and capital</h2><p>The final-box cache potentially covers 37/42 cases. Missing/DNP/conflicting outcomes are never converted into losses or refunds. Each strategy has $1,050 virtual exposure across the sample, with $575 on the busiest slate. The nine alternatives are not combined into one betting portfolio.</p><h2>Chronology and independence</h2><p>October22:3 cases; October23:23; October24:16. Definitions were locked before outcome access. All dates were previously inspected; no fresh holdout or independent strategy validation is claimed. Date/player/game overlap is preserved in uncertainty calculations.</p><h2>Evidence and reproduction</h2><div class="links">'+''.join('<a href="'+f+'">'+html.escape(label)+' ↗</a>' for f,label in links)+'</div><p class="muted">Black-Box computation · Research-only files · No provider requests, wagers, stake changes, deployment or production-model change.</p></main></html>')
print('Rendered',len(rows),'strategies; real scored tickets',scored)
