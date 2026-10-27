# Minutes challenger coverage repair — 27 October 2026

**Coverage repair PASS in isolated research. Fresh-game superiority UNVERIFIED.
No production change or model promotion.**

The eight actual selected-game Lab tickets did not fail because a feed or model
file was missing. Frozen minutes v1 was trained on at least ten earlier
appearances, a latest-ten mean of at least 20 minutes, and at least three
contiguous appearances on the current team. `exact_shadow.py` correctly enforced
that historical support. One unavailable leg makes the ticket product unavailable.

There were twelve distinct contracts, four unsupported by v1:

| Player | Relevant history | Why v1 abstained |
| --- | --- | --- |
| Mitchell Robinson | 63 earlier appearances; latest-ten mean 19.9 minutes | Below its 20-minute training boundary |
| Noah Clowney | 69 earlier appearances; latest-ten mean 19.4 minutes | Below its 20-minute boundary; two stat contracts |
| Mikel Brown Jr. | Two earlier appearances; no prior-season appearances | Below its ten-appearance training boundary |

The other eight distinct contracts had v1 forecasts. Every one of the eight
selected tickets included at least one of the unsupported contracts. No missing
NBA history was invented, no original support rule was removed, and no archived
unavailability was rewritten.

## Research changes and failed attempt

`minutes_support.py` broadens the feature contract to at least one valid earlier
appearance and one contiguous current-team appearance, retaining explicit
unavailability for zero history, no current-team history, invalid values,
duplicates and future inputs. It adds observed support indicators and trains on
bench and sparse-history cases. Its 2024–25 fit uses 2023–24 history, date-lagged
inputs, one fixed ridge setting and a positive baseline-logit slope. No 2026–27
outcome enters this training.

This pooled v2 candidate restored 8/8 ticket coverage, but **failed** the reused
2025–26 benchmark's short-history calibration guard: Brier rose from 0.207948 to
0.241334 on 4,000 representative short-history contracts. Overall Brier improved,
which would have concealed this harm. Its protocol, frozen artifact, report and
23:18:52 UTC pregame receipt are retained. It is rejected for promotion.

A separately registered v3 follow-up in `minutes_stratified.py`:

- Preserves frozen minutes v1 on exactly its supported population.
- Fits distinct fixed corrections for fewer than ten earlier appearances;
  otherwise one or two current-team appearances; otherwise bench players below
  the 20-minute mean. These cohorts are disjoint and chosen using pregame inputs.
- Uses one baseline-only threshold nearest 80% per player/game/stat for fitting
  the added cohorts, matching the declared primary evaluation unit. All four
  stats receive equal weight. This avoids letting abundant starter appearances
  and low-value milestone rows dominate the missing-support groups.
- Keeps the same ridge setting and monotonicity constraints, with no parameter
  search or tuning on fresh games. V3 follows an exposed historical failure;
  its historical results cannot be represented as an untouched holdout.

## Reused historical results

The frozen v3 was evaluated on 1,230 later-season NBA games across 164 dates:
104,924 representative contracts from 26,231 player appearances. These are
correlated observations, not 104,924 independent trials. The frozen v1 support
covers 16,025 of those appearances; new support increases coverage without
substituting a baseline and calling it a minutes forecast.

| Population | Contracts | Production Brier → v3 | Production ECE → v3 |
| --- | ---: | ---: | ---: |
| All representatives | 104,924 | 0.190539 → 0.18499 | 0.024937 → 0.00629 |
| Baseline at least 70% | 50,123 | 0.16418 → 0.16183 | 0.01150 → 0.00675 |
| Previously supported v1 cohort | 64,100 | 0.17867 → 0.17399 | 0.02623 → 0.01003 |
| Additional bench cohort | 35,256 | 0.20954 → 0.20278 | 0.03012 → 0.00984 |
| Additional 1–2 team-appearance cohort | 1,568 | 0.20405 → 0.19525 | 0.04913 → 0.03338 |
| Fewer than ten earlier appearances | 4,000 | 0.207948 → 0.20045 | 0.059060 → 0.02761 |

The supported-cohort v3 predictions use the existing frozen v1 model; this is not
an improvement over v1 there. All four stat groups improve Brier and ECE versus
production in this reused benchmark. The report includes paired two-/four-week
calendar-block intervals. No milestone-order violations occurred. Exact values,
log loss, counts, exclusions and intervals are retained in the private report.

Historical limitations remain: final statistics can include later corrections;
team membership comes from an appearance record rather than a timestamped roster;
these are synthetic thresholds, not historical sportsbook selections. Ticket
products still assume independence. Better individual historical scores do not
establish better same-game ticket probabilities or profitable betting.

## Actual-ticket and ongoing test

V3 predictions for the eight actual primary Lab tickets were durably saved at
**23:24:28 UTC**, before the **23:30 UTC** tipoff. All twelve distinct contracts
are supported and all eight tickets have predictions. The original v1 missing
entries remain missing. Compare production, supported v1, selected-calibration-v3
and the new model on matching contracts; report each comparator's actual coverage.
Candidate predictions use newly copied cache inputs available before their new
capture timestamp, with exact reconstruction of the original baseline counts and
probabilities. They are never backdated to the original 20:35 ticket timestamp.

The first batch still covers only one NBA game. Predictions are frozen; original
outcomes were pending at capture. `minutes_stratified_trial.py` checks immutable
receipts, source/model identity, feature availability, contract identity and
prediction reproduction. It reports deduplicated ticket and leg scores, sparse/
bench/team-support/ticket-size slices, exclusions and unresolved outcomes.

For continued capture, use the same frozen source/artifact/protocol; do not refit
from incoming results. The trial's November 30 final slate, minimum 200 tickets,
30 dates, 60 games, 20 wins and losses, paired support and calibration/coverage
criteria remain required. Never pool changed selector versions silently. Any
further model revision needs a new experiment and fresh evaluation. All tools
return `promotionAllowed: false`; separate scientific review and explicit
approval are required even if numerical gates pass.

The read-only helper `tools/minutes_trial_snapshot.py` takes a bounded SQLite
online backup of the exact-ticket archive and copies only existing NBA cache
files for upcoming recorded Lab selections. It verifies hashes, integrity and
inventory on Black-Box. It calls no feed and performs no production computation
beyond the small backup and cache reads. It does not generate user selections.
No new game in the archive means no extra actual-ticket evidence that run.

```sh
.venv/bin/python -B tools/minutes_trial_snapshot.py NEW_SNAPSHOT_DIRECTORY
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python -B minutes_stratified_trial.py capture NEW_SNAPSHOT_DIRECTORY \
  NEW_SNAPSHOT_DIRECTORY/history reports/probability-repair/minutes-support-v3/frozen \
  reports/probability-repair/selected-v3/model NEW_BATCH_DIRECTORY --slate YYYY-MM-DD
.venv/bin/python -B minutes_stratified_trial.py evaluate NEW_SNAPSHOT_DIRECTORY \
  reports/probability-repair/minutes-support-v3/frozen NEW_RESULT_JSON \
  BATCH_DIRECTORY [ADDITIONAL_BATCH_DIRECTORY ...]
```

Every output directory/file must be new. Keep all batches, including failures;
exclude late captures instead of altering timestamps. Copy private artifacts and
receipts to protected storage outside the managed worktree before archiving it.

## Operations and validation

Development, tests, historical fitting/evaluation and research capture ran on
Black-Box. V2 fitting took 14.14 seconds with one numerical thread and approximately
1.17 GiB peak resident memory. Its first invocation stopped at the resource bound
because the implementation accidentally included non-core stat groups; that failed
plan is retained. The implementation was corrected to the declared four stats,
tests passed, and a new output directory was used before any artifact was frozen.

Production source remains unchanged. No deployment, model promotion, migration,
service restart, scheduler activation, feed refresh or user wager/selection change
occurred. Immutable v1, earlier historical experiments, selected-calibration-v3,
and both rejected/new minutes trial records remain preserved. The only production
writes were disposable completed backup/cache-copy files outside the runtime tree.

Source additions: two minutes model research modules, two versioned capture/evaluation
modules, the historical evaluation runner, bounded snapshot helper, two protocols,
this report, and focused tests in the existing portable research test module.
The full legacy regression and browser QA are not run for this research-only
change; no production release is being prepared.

Validation completed: **579 portable Python tests pass**, including 26 focused
probability/minutes research checks. Python and 492 JavaScript syntax checks pass;
all 54 frozen/support artifact checks pass. The bounded snapshot helper was tested
against the 1,232,896-byte live exact-ticket archive and verified 16 existing cache
files locally. Source audits show release `r-20261027t202337z-b565f45643a6` unchanged,
PID 4137045 and restart count 0, with the scheduler owning its lease and reporting
no error. The settlement checker was idle after 23:30:00 UTC, with no unavailable
games. No operating-policy deviation was required.

The local chat heartbeat `courtside-frozen-minutes-trial` is active for morning
settlement and evening pregame capture checks. It uses only frozen v3, records
new actual selected games when available, stays quiet on unchanged/non-actionable
state, and forbids retraining, promotion or production changes. It depends on
Black-Box being available and able to reach hoxbox; missed pre-tip windows cannot
be repaired by backdating. The heartbeat is not a production scheduler.

**Comparison limitation:** v3 deliberately equals frozen v1 on that model's
supported population. It cannot demonstrate strict superiority over v1 on that
unchanged intersection. The existing conservative automated all-comparator gate
therefore remains unsatisfied by equality; it has not been relaxed. This study
can establish coverage and improvement over production on additional cohorts,
but cannot by itself justify a blanket "beats every current model" claim or a
release. Any later promotion assessment must address that distinction explicitly.
