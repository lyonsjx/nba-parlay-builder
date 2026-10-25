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

Partial recorded-contract cache seeds are used only for exact recorded-ticket replay, not cross-threshold player summaries. Player timing comparisons use complete reconstructed category grids. Evidence/sample counts are shown separately where a category has unresolved timing. Never pool overlapping threshold outcomes as independent evidence.
