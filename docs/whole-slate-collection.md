# Independent whole-slate prospective collection

The frozen candidate trial no longer depends on someone opening Parlay Lab. The
production research scheduler already collects market boards across the slate.
`whole_slate_trial.py` consumes verified copies of those boards on Black-Box and
records a separate automated research population. It never invokes a live Lab
selection endpoint, changes a user ticket, starts a collector, or promotes a model.

## Two separate questions

1. **Are the player probabilities better?** Capture every supported observed
   points/rebounds/assists/threes milestone before its game. Reconstruct the
   original baseline exactly from cached, identity-qualified earlier history;
   compare frozen production, minutes v1, minutes v3 and selected calibration.
   Statistical forecasts do not require a currently executable price. Old-price
   thresholds remain clearly statistical targets, with original observation ages.
2. **Does the Lab combine them well?** Run the frozen production selector locally
   on fresh copied offers, with fixed declared defaults, pregame availability,
   quality and compatibility checks. Candidates cannot influence selection.
   Record the actual primary/alternative distinction and incomplete-search flags.
   These are automated research tickets, not user-created tickets or confirmed
   sportsbook quotes. The new cohort is not merged into the original Lab trial.

The target is conditional on confirmed appearance. All-contract calibration and
selected-ticket calibration are different populations. Repeated books/snapshots
do not create independent games. DNP, missing participation and incomplete finals
are not losses. An independence product is not a learned same-game probability.
Frozen v3 equals v1 on v1's supported population; do not call that an improvement.

## Run and preserve

The registered protocol is [whole-slate-trial-v1.json](whole-slate-trial-v1.json).
The active private experiment is
`reports/probability-repair/whole-slate-v1/trial/freeze.json`; it pins source,
transitive selector dependencies, model artifacts and the protocol. Never replace
its freeze or edit a pinned implementation. A later change needs a separate
prospective cohort and untouched future games. Do not recreate the active freeze.

From the existing `fix/historical-probability-repair` worktree on Black-Box:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python -B whole_slate_trial.py run \
  reports/probability-repair/whole-slate-v1/trial
```

Each run obtains a new verified source extract, captures any new pre-tip
observations, and evaluates all immutable batches against available final boxes.
Every game/book receives an entry in `runs/<time>/coverage.json`. Inspect that
inventory even when prediction counts are nonzero. The local lock prevents
overlapping runs; one game's failure does not stop other games. A repeat cannot
overwrite or duplicate the first recorded forecast. Original timestamps survive.

`runs/<time>/evaluation.json` keeps marginal, primary and alternative scores
separate. It reports distinct games/dates, candidate support, calibration bins,
paired metrics and date-block intervals (unavailable before 30 dates). Interim
results are evaluation-only: no fitting, threshold changes or model selection.
The fixed final slate is November 30, 2026; later runs only finish evaluation.
Even a favorable final report is not permission to deploy. Apply every registered
coverage, sample-size, calibration and subgroup criterion during final review.

The existing Codex heartbeat `courtside-frozen-minutes-trial` now runs this
pipeline at quarter-hour opportunities during configured daytime/evening hours,
including shortly after the existing production scan windows. It requires
Black-Box and Codex to be available, but no open Lab tab or user action. It must
remain quiet on unchanged/non-actionable state and report material capture
failures, genuinely new-game evidence or matured comparative results. An asleep
Mac cannot make new candidate predictions; missed pre-tip captures cannot be
backfilled. Keep user-triggered trial records intact as a separate cohort.

Retain every new private generation, its inputs, source and model identities and
hash manifest outside the managed worktree under
`/Users/jameslyons/courtside-research/whole-slate-v1-20261028T000215Z`.
Never commit inputs, per-player predictions, databases or generated trial results.

## Source boundary and resource limits

`tools/whole_slate_snapshot.py` reads hoxbox's existing data; it imports no server
and calls no provider or refresh endpoint. A read transaction selects the latest
board per book/game/stat and requested final boxes from `shadow_forecasts.sqlite3`.
It copies that small in-memory selected-table database through SQLite's online
backup API, transfers it to Black-Box, and checks hashes, integrity and inventory.
This is a **partial research extract**, not a production recovery backup.
Compatibility evidence has its own read transaction; cache files have individual
hashes. Existing cached final boxes can fill missing retained labels. There is no
claim of atomic consistency across databases and cache files.

This narrowly scoped extraction avoids repeatedly copying the approximately
1.5 GB production research database on the resource-constrained host with its
reported disk issue. Existing verified full backups remain unchanged. Source
queries are slate-bounded or game-keyed. The helper caps board/history transfers,
uses a 60-second SSH bound, and removes only its own disposable temporary files.
Local solvers run sequentially with a 192 MiB Node heap and 15-second wall bound.
Expected peak is under 500 MiB and a normal slate should take seconds to a few
minutes. Check disk/memory before extending scale or concurrency.

## Acceptance evidence — October 27 evening, 2026

- All four scheduled games and both books were inventoried without UI activity.
- First receipt: 239 unique pre-tip marginal forecasts for POR–LAL, with all 239
  supported by frozen minutes v3. The other three games had already started.
- No fresh research tickets: all 239 FanDuel offers exceeded the 15-minute price
  limit; bet365's latest POR–LAL boards were failed. No older healthy snapshot was
  substituted. Fresh tickets remain to be exercised on a future collection window.
- A second real run added zero duplicates and preserved the original receipts.
- Seven focused collector checks cover multi-game continuation after failure,
  idempotency/tamper detection, identity and chronology, latest-failure precedence,
  statistical-versus-price freshness, frozen-selector independence, and the
  official-out availability path without network access.
- Full probability-repair module: 33 tests pass with `PYTHONPATH=.:tests`.
  The first direct invocation lacked that existing test-support path and failed
  one import; its log is retained. It was not an assertion/model failure.

Private run outputs and test logs are under
`reports/probability-repair/whole-slate-v1/`. Development, testing and research
execute on Black-Box. No application deployment, database migration or service
restart is part of this work. Unseen prediction improvement remains **UNVERIFIED**
until sufficient independent outcomes meet the registered gates.
