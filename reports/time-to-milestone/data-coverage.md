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

