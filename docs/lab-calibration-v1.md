# Separate Lab calibration experiment

This experiment audits the data needed to calibrate the current Lab's selected
tickets. It does not replace the live model, change ranking, amend an existing
trial, or establish that a new model predicts better. Its machine-readable plan
is [lab-calibration-v1.json](lab-calibration-v1.json).

## Audit completed on October 29, 2026

The fresh exact-ticket snapshot was copied using the existing bounded SQLite
online-backup workflow, then verified on Black-Box. The older market archive was
read from an already retained, hash-verified off-host backup; no large production
database scan was needed.

| Evidence | Observed result | Training decision |
| --- | --- | --- |
| Current exact-ticket archive | 43 records: 19 from the older selector on October 23–24; 24 current-Lab records on October 27–28 | No admissible current-Lab development examples |
| Protected dates | All 24 current-Lab records fall in the October 27–November 30 evaluation reservation | Excluded before requesting any outcome labels; zero label-game queries |
| Historical market scans | 2,863 boards from October 22–26 across 37 distinct games; 2,431 ready, 149 partial, 223 stale, 60 failed | Useful market history, insufficient for exact current-Lab replay |
| Replay provenance | None of the 2,431 ready boards carries the saved selector hashes, pregame snapshot reference, compatibility reference, or history-manifest reference required for a complete replay bundle | Do not substitute today's availability or compatibility state |
| Existing selected-calibration-v3 artifact | 119 selected contracts over 3 dates/14 games for its leg correction; 159 tickets over 2 later dates for its joint correction | Retain as a frozen comparator, not matched current-Lab training |

The older joint artifact reports 30 **canonical game sets**, which must not be
described as 30 independent games. Its own training claim identifies pooled
single/multi-game selections from an older selector. Transfer to today's
same-game primary and alternative tickets remains unproven.

The live `season-blend-v1` code uses completed appearances before the prediction
date, deduplicates game IDs, caps the prior season at 20 pseudo-appearances, and
reduces that cap to 5 after a detected role change. Three current appearances
against an unreduced prior therefore give the prior about 87% weight. This is a
verified code property, not a finding that every player's estimate is inflated
by the same amount. Historical hit rates and selected-ticket calibration are
different populations. This audit does not claim a complete audit of every
historical NBA source record or identify a causal injury effect.

Private evidence is retained outside Git under
`reports/probability-repair/lab-calibration-v1/`, including the exact snapshot,
`historical-board-audit.json`, and the registered training audit. The historical
backup's SHA256 is
`df43cdcdc6a0968008b77fc0fac8c77fbfde64a3dd64bede00ad829ce2d81de8`.

## Registered design and current gate

The October 27–November 30 games remain evaluation-only for every original
cohort. Their results cannot enter this experiment's fitting, tuning, or model
choice. This new design is a future experiment, not another contender scored
retroactively on those games as unseen evidence.

The user confirmed these dates on October 29, 2026:

| Phase | Toronto game dates |
| --- | --- |
| Selected-leg training data | December 1–15, 2026 |
| Ticket training data | December 16–31, 2026 |
| Mature training labels and fit/freeze once | January 1, 2027 |
| Unseen evaluation | January 2–February 28, 2027 |

`datePlanConfirmed` is true. The existing `proposedDates` JSON field keeps its
schema name; its dates are now fixed. The active registration is
`reports/probability-repair/lab-calibration-v1/experiment-confirmed-20261029`.
The earlier `experiment` registration remains byte-for-byte unchanged, with its
original source and policy retained in the private archive and commit `b5f2c07`.
It is historical and cannot validate against the newly confirmed policy.

The existing single heartbeat will hand off to this separate experiment after
the original trial's November 30 final slate. It must finish grading and report
the original trial separately; those labels and forecasts never become this
experiment's training rows. This does not extend the original trial or create a
second scheduler. Before December 1, the new collector performs no extraction or
prediction. Missing training labels or unmet sample floors block the January 1
fit; do not change dates, lower floors or backfill a missed capture to compensate.

The candidate is a small, regularized two-stage calibrator. Its first stage uses
baseline log-odds and stat type. Its second stage uses the adjusted independent
ticket probability, leg count, repeated-player pair fraction and primary versus
alternative role. The stages use disjoint dates and one fixed fitting budget.
It is not an injury redistribution model. There is no daily retraining.

Only the frozen baseline selector chooses tickets. Candidate probabilities never
enter selection. The collector reads existing production scans and cached
history, availability and compatibility data; no Lab tab is required. Research
history support is checked **after** selection so missing research inputs cannot
quietly cause a different ticket to be chosen. A failure rejects that game/book
capture and records the reason. The inherited whole-board readiness gate is
explicit: partial boards remain excluded. This can limit product coverage and
must be reported separately from prediction quality.

Original timestamps, full inputs, source identities, candidate identity and
pre-tip receipts are retained. Price freshness is checked again after search.
Late predictions, changed source/model files, duplicate contracts and changed
receipts fail closed. Repeated runs skip already captured game/book families.
Identical contract sets across books count once within each selection role;
shared selected legs count once in marginal reports. All calendar-date tickets
remain together in uncertainty resampling.

## Evidence required

Training requires at least 250 unique selected contracts across 20 games/10 dates
with both outcomes represented. The later ticket stage requires at least 100
primary and 100 alternative tickets, each role spanning 30 games/10 dates with
at least 10 wins and 10 losses. These are feasibility floors, not a power claim.

Unseen primary evaluation requires at least 200 tickets, 60 games, 30 dates,
20 wins and losses, 100 paired tickets per comparator, and 80% candidate support
among captured primary tickets. Source/admission failures remain separate from
this conditional model-support denominator; a high support percentage does not
mean complete slate coverage.

Compare the same retained tickets against production independence, frozen
minutes-support-v3 and frozen selected-calibration-v3. Report primary and
alternative results separately, plus duplicate-free selected-leg calibration,
stat/history/role slices, pending/DNP cases and missing coverage. DNP and missing
final statistics are not losses. Inferential gates concern primary ticket Brier;
descriptive marginal slices are not extra independent trials.

Require at least 0.001 paired Brier improvement, negative upper 95% difference
bounds with both 2- and 7-day calendar blocks, no log-loss/calibration/bias
regression, and independent subgroup review. No decision before the final
registered slate and mature labels; no automatic extension or promotion.
Equality is not improvement. A later change that feeds calibrated probabilities
into ranking needs a separate experiment and fresh unseen games.

## Reproduction and operation

Run from this isolated Black-Box research worktree. Use the project Python with
`-B` and `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`.
All outputs must stay in the separate `reports/probability-repair/lab-calibration-v1`
tree. The existing whole-slate trial is a read-only comparator reference.

```sh
.venv/bin/python -B lab_calibration.py audit reports/probability-repair/lab-calibration-v1/exact-snapshot reports/probability-repair/lab-calibration-v1/training-audit.json
.venv/bin/python -B lab_calibration.py register reports/probability-repair/lab-calibration-v1/exact-snapshot reports/probability-repair/lab-calibration-v1/experiment-confirmed-20261029 --reference-trial /Users/jameslyons/.codex/worktrees/full-stack-performance/nba-parlay-builder/reports/probability-repair/whole-slate-v1/trial
.venv/bin/python -B lab_calibration_trial.py run reports/probability-repair/lab-calibration-v1/experiment-confirmed-20261029
```

The last command before December 1 returns `NO_COLLECTION_WINDOW`, copies nothing
and does not fit. The register command creates a new directory and refuses to
overwrite the existing confirmed registration. Invoke collection only after genuinely
new production scans within the registered period. Check readiness before the
bounded extract. Do not poll unchanged inputs, invoke providers, or extend a
missed window. Record a failed or unavailable window honestly.

`lab_calibration_trial.py labels EXPERIMENT` obtains a bounded read-only extract
of existing final results for captured games. It does not predict past games.
Use its returned snapshot with `fit EXPERIMENT SNAPSHOT` once in the fit window,
or `evaluate EXPERIMENT SNAPSHOT` for held-out results. Fit refuses incomplete
training labels or insufficient evidence and cannot overwrite an existing model.
Evaluation always returns `promotionAllowed: false`. Registered source changes
require a separate reviewed version, not rewritten hashes.

Tests cover protected-label exclusion, disjoint fitting dates, duplicate and
DNP handling, real Node selection/capture integration, replay identity, late
capture refusal, missing history, and comparative evaluation support. Synthetic
tests establish workflow behavior only; no real candidate is fitted and no
predictive improvement is established by this setup.
