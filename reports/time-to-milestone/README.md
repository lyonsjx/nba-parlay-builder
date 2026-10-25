# Time-to-Milestone research pilot

**Research only. No production probability, optimizer, wager, registry entry or
frozen prospective forecast was changed.** Develop, collect, reconstruct, fit and
evaluate on Black-Box. Only lightweight descriptive collection and visualization are eligible for hoxbox deployment. Training and model inference remain off. See verification.json for actual release status.

## Scope

The complete brief was received on October 25 after the attachment truncated at
section 10. The research covers timing reconstruction, constrained multitask models,
threshold/ticket descriptions, and lightweight collection/visualization. No model
activation is authorized. Missing or unsupported estimates remain unavailable.

## What the evidence says

There is no consistent improvement sufficient to change production predictions.
A chronological development grid selected timing loss lambda=0 for PTS and FG3M.
REB selected lambda=1 but was worse than the unchanged Bayesian baseline in the
main evaluation: Brier 0.09183 vs 0.08482, paired difference +0.00702 with a
95% game-date grouped interval [0.00298, 0.01129]. Its 70–90% baseline-probability
band was also worse. The positive/negative results do not replicate consistently
in the already-inspected 2025–26 secondary period.

The fixed exploratory ablation separates timing-history features from ordinary
calibration and earlier-minute covariates. It shows no main-period PTS benefit,
worse REB results, and uncertain FG3M results. Its PTS secondary improvement is
retrospective, post-inspection evidence and not prospective validation. AST retained
49 rather than the required 50 independently supported training games after identity/
event-quality filtering. It was deferred despite thousands of threshold rows;
correlated rows do not replace game-level evidence.

Timing can still describe how outcomes happened. The recorded Tre Jones 10+ PTS
contract in CHI @ MIL on October 23 reached its final-confirmed milestone at
Q4 0:04.6, elapsed 47.9233 game-clock minutes, with final margin +1. This remains
a successful final milestone. It is not declared mispriced or a bad decision.
Three recorded tickets completed all NBA milestones; thirty did not. These are
descriptive NBA outcomes, not bookmaker cash confirmations or independent model
validation observations.

## Infrastructure audit

`infrastructure-audit.json` inventories the real implementation and source hashes:
Bayesian baseline, NBA histories, Replay, Live Tracker, Game Lab, Player Explorer,
heatmaps, matchup/minutes research, original/expanded dependency models, hybrid
policy, model registry, challenger pipeline, recommendation replay and diagnostics.
The new timing code reuses `courtside_replay.event_frames`, `quarter_frames` and
NBA identity normalization, which are already reconciled against final boxes.
It does not create a replacement milestone or settlement engine.

## Historical coverage and integrity

Five feasibility probes cover both historical seasons, opening/midseason games
and double overtime. They are quality probes, not an outcome-selected validation
cohort. The model pilot is separately prespecified in `pilot-v1/plan.json`: seeded
hash selection of one game on each evenly spaced date, using no scores, outcomes,
model errors or completion times. It collects 120 games, not complete NBA seasons:

- Train: 50 game dates, 2024-10-22 through 2024-12-31.
- Select lambda: 20 dates, 2025-01-01 through 2025-02-14.
- Evaluate: 30 dates, 2025-02-15 through 2025-04-13.
- Secondary: 20 dates, 2025-10-21 through 2026-04-12.

All 120 have game-level event coverage; six include overtime. Individual player/
category gaps remain. The outcome audit contains 183,860 correlated threshold
records: 145,886 healthy event records, 33,640 DNP records, 4,060 records with
missing/unreconcilable timing, 174 with unverified participation and 100 needing
statistic-revision review. Counts are threshold records, not independent players
or games. Missing NBA games outside the sampled collection are uncollected/unknown,
never interpreted as misses. Source clocks, raw game/player/team IDs, action IDs,
retrieval times and raw hashes remain available in each NBA response.

Duplicate shared actionNumbers are legitimate; actionId orders events. Conflicting
duplicate action IDs, clock/order conflicts, missing period boundaries and final
score discrepancies fail validation. Player/stat totals are reconciled independently.
Assists need a unique same-team alias because this Stats schema lacks assist-player
IDs. Ambiguous credits are withheld. Team rebounds do not count as player rebounds.
Made shots/free throws determine points, avoiding description counters that can
already include a later same-clock and-one free throw. Corrections are retained and
uncertain completion times are withheld. Raw source vintages are not overwritten.

The data are current NBA revisions retrieved retrospectively, not proof of the
exact pregame/live data vintage available historically. All historical evaluation
periods, including 2025–26, were inspected during prior work. They are reused
retrospective benchmarks, not untouched holdouts.

## Timing estimands and missingness

`ttm.py` records game/player/team, category, threshold, final statistic/outcome,
first verified event period/raw clock/sequence, actual elapsed game-clock minutes,
regulation-clock elapsed, regulation-equivalent elapsed, fraction of the completed
game, time remaining, OT, quality, threshold margin and provenance. Game-clock
elapsed excludes real-world stoppages; the endpoint does not establish wall time.

Actual game duration is 48 + 5 per overtime. Regulation-equivalent elapsed is
48 × elapsed / completed-game duration. This normalization, completed-game fraction,
actual remaining time, OT and target-game minutes are **postgame descriptive fields**.
None is a pregame feature. Regulation remaining is max(0,48−elapsed), separate from
actual completed-game remaining. OT events keep their actual >48 elapsed time.

Final-confirmed hits have observed completion events. Played appearances that
never reach the threshold retain finalHit=0 and no invented completion time. They
have an explicit observed endpoint/censor record. Missing events are not misses;
DNPs and unverified participation are separate. Fixed-horizon final outcomes remain
available where verified even if timing is missing. Quarter-only sources retain
intervals and no precise completion clock. Counter reversals/revisions need review.

Empirical curves use **all exact-timing eligible appearances**, including misses.
They estimate P(final-confirmed threshold completed by t); terminal misses retain
mass at never-completed. Medians are labelled conditional on hitting. We do not
apply Kaplan–Meier as though game-end termination were independent random censoring.
Checkpoint rates use 12,24,36,43,46,47,48 elapsed regulation minutes. Late regulation
hits are 43–48; OT hits are separate. A completed-game last-five definition is
available from actual remaining time but never substituted for a pregame horizon.
Raw margins remain category-specific; points and assists margins are not pooled.

## Models and chronology

`run.py` joins frozen historical Bayesian predictions by exact game/player/category/
threshold, verifies the original contextual dataset logical hashes, checks that
contextThrough < prediction date, and verifies frozen models and raw NBA archives
before and after execution. Changed historical outcome vintages are excluded from
paired comparisons, not used to rewrite original backtests.

New covariates use only completed **earlier dates**: earlier TTM appearances, hit/
halftime/late rates, hit-conditional median timing, earlier mean/SD minutes, recent
minutes change and earlier current-season sample count. Missing timing history has
an explicit flag. No actual target-game minutes, final OT duration, future lineup
or inferred injury status enters the predictor. The model is conditional on verified
appearance, not an availability or DNP prediction system.

The constrained regularized model has a final-hit head with the frozen Bayesian
logit as an offset and an eight-bin conditional completion distribution. F(t) is
final-hit probability × cumulative softmax bin mass, enforcing nondecreasing curves
and F(t) ≤ final-hit probability. The equivalent discrete hazard is each bin mass
divided by the remaining probability mass; residual terminal-miss mass is preserved.
Bins end at the seven fixed checkpoints plus a final OT-hit bin. Unknown future OT
duration is never used to define pregame features.

The proper research objective is final Bernoulli log loss plus lambda times mean
Bernoulli log loss across the fixed checkpoint outcomes, with L2 regularization.
The final label for an early and late hit is identical. Lambda is selected only
on chronological development from {0,.1,.5,1}; lambda=0 is the binary-only ablation.
The reported timing Brier is checkpoint-averaged, not a claimed continuous-time
integrated score. Empirical checkpoint baselines and Bayesian × pooled conditional
timing baselines are also evaluated. Existing minutes/contextual/dependency models
are audited, not activated or retrained; their incompatible historical fit periods
are not silently treated as comparable prospective predictions.

Final Brier, log loss, calibration, fixed baseline 70–90% ranges, timing Brier and
paired uncertainty use identical supported cohorts. Bootstrap resamples complete
NBA game dates, preserving every overlapping player/threshold/checkpoint in a date.
There are 30 main and 20 secondary evaluation date clusters. Serial dependence
between player appearances across dates and selection uncertainty remain limits.
No actual-price profitability, causal minutes effect or new optimization policy
is inferred. A separate post-inspection fixed ablation is explicitly exploratory.

## Threshold and ticket intelligence

The interactive report compares observed timing/hit/margin profiles by player,
category and threshold. These are research grids, not claims of offered contracts.
Historical snapshots do not provide executable sportsbook prices for this pilot,
so no actionable threshold-policy superiority or SGP payout gain is claimed.
Recorded current contracts retain their original book identity and require exact
quote evidence for pricing conclusions. A lower threshold is not automatically
better; a late successful milestone is not automatically overpriced.

Current 2026–27 wager timing uses a completed, integrity-checked, off-host snapshot.
It is stored in `current-descriptive.json` and **cannot enter training**. Ticket
completion is the maximum verified required-leg time only when all required
milestones are finally met. Missed tickets receive no invented completion clock.
Intervals and missing timing remain explicit. Existing NBA grading is reconciled
without writing back to a wager or settlement. Repeated exposure across tickets
is descriptive and not independent evidence of performance.

## Artifacts, tests and reproduction

`run-v3/` is the immutable successful research run. Its model files are reproducibility
artifacts, not approved challengers or a new production model. `run-v1/` and
`run-v2/` retain failed pre-fit attempts (loader/path repairs); they are not
silently overwritten. `ablation-v1/` is separate. Three artifacts are registered in an isolated research-only registry; there is no active-shadow, optimizer or promotion hook. Existing prospective data from 2026-07-01
onward remains reserved. Further evidence and explicit approval would be needed
for any new prospective experiment or production change.

```sh
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python \
  reports/time-to-milestone/collect.py \
  --out reports/time-to-milestone/pilot-v1 --limit 120
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python \
  reports/time-to-milestone/run.py \
  --input reports/time-to-milestone/pilot-v1 --out /new/versioned/research/run
.venv/bin/python -m unittest discover -s tests -p test_time_to_milestone.py
.venv/bin/python tools/courtside_release.py test
```

Collection uses normal authorized nba_api Stats endpoints, one request stream,
8-second request timeouts, bounded game counts, immutable cached responses and
0.6-second spacing. No bookmaker API quota is consumed. Training used one-thread
BLAS settings and 350 deterministic optimization steps, with a recorded seed.
The successful reconstruction/training/evaluation run took 23.4 seconds on Black-Box.
Tests cover proper gradients, monotone CDFs, reproducibility, OT, missing data,
DNP, censoring, intervals, ticket logic, grouped uncertainty, unchanged final-only
loss for late hits and the prospective-period reservation. Full regression results,
source hashes, raw evidence and the interactive report are retained separately.

## Experimental Sweat Score and interface

The conditional Sweat Score is 100 × mean(min(T,48)/48 | final-confirmed hit).
Higher means later completion; OT contributes 100 and OT frequency is separate.
This is an interpretable descriptive average, not a validated financial, risk or
forecast score. It intentionally excludes misses, so final hit rate and unconditional
checkpoint frequencies are always shown beside it. Ten distinct eligible appearances/
dates and five hits are required. A deterministic 500-replicate date-cluster bootstrap
provides a conditional timing interval. No weighted composite, ranking change or
expected-profit claim is made.

Player Explorer adds a compact timing section. Heatmaps link to its optional timing
view. Replay identifies the actual last-completing leg, ties and unavailable forecasts.
Live Tracker already displays current counts and links completed games to Replay;
no future completion information is added to live games. Model Health links timing
coverage/calibration. Game Lab's final-total simulator cannot validate timing and does
not generate event timelines. No compatible prospective joint timing model exists,
so final/early joint forecasts and a predicted last leg are explicitly unavailable.

The historical asset is a 2.08 MB compact sample of verified outcomes, not a model.
A private GET reads derived evidence; no PBP reconstruction occurs on page requests.
The existing idle-gated postgame job queues at most one recorded final game per tick
on Replay's shared single worker. Fresh evidence is reused, provider failures back
off six hours, good vintages refresh no more than daily, and corrections append new
source-hash keys in existing pg_meta. No schema migration or wager write occurs.
The existing systemd job's priority/resource controls remain unchanged. Recorded
final games are covered; automatic collection of the entire NBA archive is deferred.

## Limits and next evidence

No consistent final-hit gain was demonstrated. AST lacks the predeclared game-level
training minimum. The pilot does not establish threshold-policy or SGP pricing gains:
its historical timing cohort lacks contemporaneous exact-ticket executable quotes.
Role/minutes relationships are exploratory, not causal or verified coaching changes.
Timing coverage is sampled and assists can be ambiguous. Collect more pregame-cutoff
features and verified event revisions, then prespecify an independent prospective
study. Do not reuse this evaluation as an untouched holdout or promote these models.
