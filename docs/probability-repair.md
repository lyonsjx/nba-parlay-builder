# Historical probability research — 27 October 2026

**Decision: research candidate only; no validated production repair yet.**
Historical player statistics are sufficient to train and evaluate milestone
probabilities without odds. They cannot reconstruct historical sportsbook
availability, value-based selection, executable parlay prices or profit.

The new historical-distribution stack improves individual Brier and log-loss
scores on later dates and the following season. Multiplying those new marginal
probabilities slightly worsens the following-season six-leg stress test. A
separate ticket calibrator fitted on disjoint later games improves that synthetic
test, but does **not** validate actual live optimizer selections. Some individual
calibration slices still regress. No model or selection policy was promoted.

## Diagnosis from the verified local production snapshot

The completed 27 October backup was verified off-host on Black-Box at 20:13 UTC.
Hashes of the two databases used here still match that verified generation.
All analysis used read-only connections to the local copies.

| Cohort | Count | Average forecast | Observed hit rate |
| --- | ---: | ---: | ---: |
| Individual representative contracts | 3,786 | 69.11% | 69.65% |
| Unique contracts selected into research tickets, earliest across books | 334 | 79.97% | 66.47% |
| Same selected contracts, changed-role subset | 80 | 82.41% | 61.25% |
| Complete prospective research tickets, independence | 575 | 30.02% | 7.30% |
| Same tickets, existing frozen hybrid | 575 | 24.83% | 7.30% |

The individual aggregate hides calibration errors: its 80–90% bin predicts
84.67% and observes 79.41%; lower-probability bins underpredict. Selected tickets
concentrate error, and repeatedly select some of the same losing contracts.
These are overlapping research observations across five dates, not 575 independent
bets and not an audit of the user's actual wagers. The evidence supports a
selection-specific problem; it does not establish a causal explanation for all
future losses.

Regrading all 575 tickets and 3,738 leg entries against their saved final NBA box
scores found no outcome/identity mismatches. All 575 stored independence values
equaled the product of the saved leg probabilities. This checks internal
consistency against the retained provider evidence, not a second independent
score source. Separate backup databases are individually consistent, not an
atomic cross-database snapshot.

## Historical experiment

Protocol: `docs/probability-repair-v1.json`. Three hash-pinned seasons provide
79,358 raw player-game rows and 3,690 regular-season games. No odds, injury feeds,
target-game minutes, current-season outcomes or provider requests enter fitting.

The frozen production baseline is reproduced exactly. Candidate inputs combine
its probability with distributions from the previous 10 and 30 appearances,
exponentially weighted earlier appearances, and earlier minutes/sample/role
context. Nonnegative distribution slopes preserve milestone ordering. The
candidate must never assign a harder milestone a higher probability.

Four settings per stat were registered before scoring evaluation periods. Fit:
22 October–31 December 2024. Selection: 1 January–14 February 2025. Chosen settings
were refitted through the selection cutoff and all four artifacts frozen before
evaluation. All four selected the history stack with ridge 0.01. Actual last
training game date was 13 February 2025.

Each primary observation is one pre-outcome threshold nearest the baseline's
80% estimate per player/game/stat. Candidate and baseline use exactly the same
rows. Histories have at least 10 appearances and five mean minutes in their last
10. Unexpectedly low target-game minutes remain scored. DNP is outside this
conditional-on-appearance target, not a miss.

| Stat | Later 2024–25 Brier, baseline → candidate | Relative reduction | 2025–26 Brier, baseline → candidate | Relative reduction |
| --- | --- | ---: | --- | ---: |
| Points | 0.185950 → 0.180957 | 2.69% | 0.187337 → 0.183742 | 1.92% |
| Rebounds | 0.192623 → 0.188370 | 2.21% | 0.190830 → 0.187339 | 1.83% |
| Assists | 0.204084 → 0.200704 | 1.66% | 0.198299 → 0.195970 | 1.17% |
| Threes | 0.180305 → 0.179332 | 0.54% | 0.185439 → 0.184369 | 0.58% |

Counts: 8,359 primary observations per stat in 15 February–13 April 2025;
25,102 per stat in 2025–26. Log loss also improves in every primary comparison.
Paired two- and four-week moving-block Brier intervals exclude zero for each
primary comparison. Those are temporal sensitivity estimates, not proof of
independent player observations or a remedy for historical reuse.

**Failures and limits are material:**

- Every historical season was already inspected in earlier research. Neither
  evaluation is an untouched final test. Earlier-date outcomes never enter later
  model fitting beyond the declared cutoff, but the research programme has seen
  these evaluation results before.
- Brier improvement does not establish improved calibration. Following-season
  ECE rises from 0.0255 to 0.0281 for points, 0.0223 to 0.0291 for assists, and
  0.0240 to 0.0259 for threes. Rebounds improve from 0.0250 to 0.0234.
- The later-2024–25 sparse 0–4-appearance subgroup has only 73 cases per stat;
  points Brier worsens by 0.02259 and threes by 0.00464. This subgroup contains
  later-season debutants, not only October season openers. The corresponding
  2025–26 subgroup has 2,131 cases per stat and improves across all four stats.
- On the fixed synthetic six-leg selection proxy in 2025–26, candidate marginal
  products worsen Brier from 0.248253 to 0.248800 and log loss from 0.689735 to
  0.690705 across 1,230 games. Mean probability rises from 47.74% to 49.71% against
  41.38% observed. The paired Brier difference is +0.000548; two-week interval
  [−0.001552, +0.002602]. This fails to demonstrate a parlay improvement.
- The proxy selects fixed synthetic contracts by baseline probability, at most
  two stats per player. It cannot reproduce the app's payout-constrained choices
  without historical offers and odds. No comparison against the existing hybrid
  is claimed for this proxy.
- Archived final stats can include later corrections; historical publication
  timestamps are unavailable. Historical team membership is taken from the
  appearance record, without a timestamped pregame roster feed. Date lagging
  prevents direct future-game leakage but is not a perfect point-in-time replay.

## Disjoint ticket-calibration follow-up

After the first-stage failure, `docs/probability-joint-repair-v1.json` registered
one follow-up candidate with no hyperparameter search. The individual models
remain frozen through 13 February 2025. Their **later** predictions on 416 games
from 15 February–13 April 2025 train a separate monotone ticket calibrator with
ridge 0.01. Thus the two fitted stages use disjoint outcome dates. The joint
artifact was frozen before its following-season evaluation. This is still
explicitly reused retrospective research, prompted by the earlier failure.

On the identical 1,230 synthetic six-leg tickets in 2025–26:

| Measure | Existing independence baseline | New marginal product | Separately calibrated ticket |
| --- | ---: | ---: | ---: |
| Brier | 0.248253 | 0.248800 | 0.244599 |
| Log loss | 0.689735 | 0.690705 | 0.682374 |
| ECE | 0.078010 | 0.083892 | 0.057253 |
| Mean probability | 47.74% | 49.71% | 45.90% |
| Observed | 41.38% | 41.38% | 41.38% |

The combined candidate reduces Brier by **1.47%** versus the original baseline.
The paired Brier difference is −0.003654; two-week interval
[−0.005966, −0.001780], four-week interval [−0.006057, −0.001353]. No probabilities
needed clipping to the marginal probability bounds. Calibration improves but
the mean remains 4.52 percentage points too high. This result applies only to the
registered synthetic six-leg selection rule. Other sizes, real payout constraints,
current selected tickets and the existing hybrid have not passed this comparison.

## New, unexposed observations

An isolated one-shot batch contains 29 distinct selected leg predictions across
three upcoming games, committed at **2026-10-27 22:07:47 UTC**, before the first
tipoff at **23:30 UTC**. Four other contracts were excluded for insufficient
earlier history, with the denominator retained. The adapter reconstructs the
saved baseline and hit counts exactly before computing the candidate.

These forecasts are recorded only in local research files. They do not enter
the app, existing shadow cohorts, scheduler, user's ticket or training. This is
one batch, not a newly activated continuous collector. Outcomes are pending;
even a good result from three games cannot justify promotion. Scoring rules and
the artifact identities are saved with the receipt before outcomes occur.

## Reproduction and evidence

Run on Black-Box with the verified historical archives and an isolated environment:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python -B probability_repair.py \
  --output reports/probability-repair/<new-exclusive-run>
```

Every run records its exact protocol, sources, input hashes, selection trials,
frozen artifacts, per-contract predictions, slices, uncertainty and manifest.
Existing run directories cannot be overwritten. `probability_audit.py` reads a
verified backup; `probability_forward.py capture` writes a one-shot pregame receipt;
its `evaluate` command later grades against another verified local backup.
No command starts a server, collector or scheduler, calls a feed, or deploys.

Private evidence retained locally under `reports/probability-repair/`:
`diagnosis-verified.json`, `snapshot-verification.json`, `historical-v1/plan.json`,
`historical-v1/freeze.json`, `historical-v1/results.json`,
`historical-v1/manifest.json`, `joint-calibration-v1/results.json`,
`joint-calibration-v1/manifest.json`, and `forward-20261027/receipt.json`.
No databases, per-contract forecasts, fitted artifacts or private snapshots are
included in Git. Aggregate research results are documented here.

The historical run took 326.4 seconds on Black-Box with one numerical thread,
0.914 GiB maximum resident memory and no swaps. Development, tests and research
all ran on Black-Box. No hoxbox research computation, database migration, deployment or
service restart occurred. The initial read-only production audit found the
existing service running with one owned scheduler lease and no execution error.

Validation: all 564 portable Python cases pass, including eleven new research and
receipt tests. Syntax checks pass for Python and 492 JavaScript files; all 54
frozen/support artifact checks pass. Repository private-data checks and the
staged-file secret scan pass. The first portable run exposed the changed CI
inventory's historical hash; a narrowly scoped reversible audit records that
addition without altering old manifests. The final suite passes with that audit.
The full legacy local regression and browser tests were not run: this changes
isolated research tools and test registration, with no runtime or UI change and
no release. No policy deviation was needed. Settlement was not independently
rechecked on production; local saved outcomes were regraded as described above.

Modified source is limited to the six new `probability_*.py` research tools,
this report and three protocol/audit JSON files, one new test module and audit
guard, and the existing CI inventory/audit-chain hook. Frozen models, forecasts,
historical audits, runtime code, and production data remain unchanged.

## Next decision

**PASS:** reproducible historical learning, strict date lagging, monotone
probabilities, exact existing-baseline reproduction and internal settlement audit.
**PASS:** the separate calibrator improves the registered retrospective synthetic
six-leg benchmark. **FAIL:** blanket individual calibration improvement.
**UNVERIFIED:** superiority on new games, actual selected parlay probabilities,
other ticket sizes and profitability.

Grade the saved upcoming batch after its games settle, preserving all forecasts.
Then validate the separately fitted joint calibration on a larger newly reserved
prospective cohort with real ticket selection. Do not promote this candidate merely
because individual Brier scores or a synthetic ticket benchmark improved. Historical odds
would improve selection replay; their absence does not prevent the forecasting work.

## Actual-selection calibration continuation — 27 October 2026

**Research only. New-game superiority remains UNVERIFIED.** This follow-up does
not repair or replace the historical candidate's unresolved calibration slices.
It introduces a separate correction specifically for selected tickets, rather
than applying that correction across the player grid.

The older automatic research sampler and current interactive Parlay Lab use
different selection paths. Training on the former does not validate the latter.
The exact-ticket database now retains the real `selected-game-lab-v1` outputs,
including their original contract sets, production baseline, minutes challenger
when supported, selection identity, source hashes and durable pregame receipts.
A database `is_primary` flag identifies the first snapshot; the payload's
`selection` field identifies a primary versus alternative Lab output.

The first proposed same-game-only correction failed its training support check.
`docs/selected-calibration-v2.json` and both failed plans are retained. Neither
attempt produced an artifact. Before fitting succeeded, a separately recorded
v3 amendment permitted pooled single/multi-game selections for training, while
keeping the evaluation population restricted to actual same-game Lab outputs.
No sample floor was lowered. This introduces an explicit dependence/selection
domain shift that the future test must resolve.

The already-examined 22–26 October outcomes are **development data for v3**.
Original v1 protocols, reserved-data claims, artifacts and forecasts remain
unchanged. V3 uses one fixed setting, not a search over the fresh test:

- 119 unique selected contracts across 14 NBA games on 22–24 October fit one
  regularized log-odds adjustment, −0.846919.
- 159 selected tickets on the disjoint dates 25–26 October fit a separate joint
  adjustment, −0.558297. The reported joint `games: 30` field counts canonical
  **game sets**, not 30 independent games. Date weights are equal, then game-set
  weights, then ticket weights within each set.
- The fixed penalty is 0.1 for both stages. Ticket estimates are constrained by
  the adjusted marginal event bounds. These are fitted parameters, not observed
  improvements on unseen games. The candidate is scoped to core stats, 2–8 legs.

At **22:59:57 UTC**, the frozen candidate's predictions for **eight actual Lab
primary selections** were durably recorded locally, before their **23:30 UTC**
tipoff. All eight concern one game and overlap; they are not eight independent
trials. All eight have a matching production comparison. The minutes challenger
was unavailable for all eight, and is recorded as missing without substitution.
The immediate evaluation reports eight pending outcomes and no scored tickets.
The earlier batch of 29 individual historical-candidate forecasts is separate
and preserved.

`selected_trial.py` validates source identities and original timestamps, hashes
and fsyncs new local forecasts, excludes late captures, and deduplicates identical
contract sets across books/jobs/batches. Scoring regrades final-box evidence on
exactly the saved contracts. Primary selections and alternatives stay separate;
missing models, DNPs and pending/ambiguous results remain visible. Coverage uses
a unique-contract denominator across repeated batches. This is a one-shot tool,
not a newly installed continuous collector.

The v3 protocol ends at slate **30 November 2026**, with no early promotion based
on interim scores. Minimum evidence: 200 distinct tickets, 30 dates, 60 games,
20 wins and losses, and 100 paired observations per comparator. Require at least
80% modeled coverage, a Brier reduction of at least 0.001 with both two-day and
seven-day calendar-block upper confidence bounds below zero, no log-loss/ECE/
mean-bias deterioration, and separate subgroup review. Unsupported comparators
and insufficient samples cannot establish superiority. Automated tools always
return `promotionAllowed: false`; an eventual successful scientific review still
requires explicit approval of the specific model promotion.

Example local commands (use new output directories; never overwrite receipts):

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python -B selected_trial.py capture VERIFIED_EXACT_BACKUP \
  reports/probability-repair/selected-v3/model NEW_BATCH --slate YYYY-MM-DD
.venv/bin/python -B selected_trial.py evaluate VERIFIED_EXACT_BACKUP \
  NEW_RESULT_JSON BATCH_DIRECTORY [ADDITIONAL_BATCH_DIRECTORY ...]
```

`VERIFIED_EXACT_BACKUP` must be an integrity/hash-verified SQLite online backup
on Black-Box. Capture never reads outcome columns and never refreshes a feed.
Scoring requires a later verified backup containing the final games. Keep the
frozen source/artifact/protocol identical for additional batches; changed selector
cohorts require separate review, not silent pooling. All private records remain
ignored under `reports/probability-repair/selected-v2/` and `selected-v3/`.

Development, testing and research ran on Black-Box. Production work was limited
to read-only source/health checks and an approximately 1.2 MiB online backup of
the exact-ticket database, transferred and verified off-host. No deployment,
model promotion, migration, scheduler change, restart or wager change occurred.
This continuation adds `selected_calibration.py`, `selected_trial.py`, two
protocol JSON files, eight focused tests in the existing research test module,
and this documentation. Full legacy regression and browser QA are not applicable
to a release here because no release is being prepared; neither was run.

Continuation validation: **572 portable Python tests pass**, including all 19
probability-repair tests (eight added in this continuation). Python and 492
JavaScript syntax checks pass; all 54 frozen/support artifacts verify. The exact
staged source passes repository/private-artifact and secret scans. The service
remains on release `r-20261027t202337z-b565f45643a6`, PID 4137045, restart count 0;
its scheduler owns its lease and reports no error. The bet settlement checker was
idle after completing at 23:02:59 UTC with no unavailable games. No operating
policy deviation was required; the documented v2→v3 research amendment is not a
production or model-promotion exception.
