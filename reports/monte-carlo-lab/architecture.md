# Architecture and existing-component audit

| Component | Existing evidence | Game Lab use |
| --- | --- | --- |
| Production Bayesian | recommendations.posterior_parameters, role_context; unchanged 20/5 prior policy | Same-cutoff reference only. Never overwritten or consumed by simulation output. |
| Historical game-simulation-v1 | joint_models.GameSimulator; four-dimensional learned hierarchical covariance, milestone-only copula | Reuse PSD projection and game/team/player covariance methodology offline. Existing four-component artifact remains untouched/inactive. |
| Original dependency | Frozen ticket-level logistic correction | Not a count/minutes generator; no runtime activation. |
| Expanded dependency / hybrid | Broader frozen joint-ticket support, prospective pilot | Not a coherent box-score generator; no change to artifacts, policy or forecasts. |
| Expected minutes | expected_minutes_model.py; constrained regression, uncertainty and nonlinear milestone research | Inspect limitations; do not activate. Lab MIN is a descriptive historical marginal coupled to counts, not this challenger. |
| Player-game datasets | Three complete NBA Stats league logs, 1,230 games per season; normalized by backtest.py | Chronological training/validation on Black-Box; hashes retained. |
| SGP optimizer / Advisor | Current same-game candidates, individual estimates, compatibility and quote separation | Read-only copies of slip or recommendation; no optimizer scoring, quote, payout or selection changes. |
| Model registry / shadow | Explicit statuses, immutable identities, four-model pilot | No registration/status transition, training, capture or inference hook into these systems. |

The count extension is explicitly a new research artifact, not an unexplained
replacement. Five components (MIN, non-three points, REB, AST, FG3M) replace the
old milestone-only four-dimensional output, with the same fitted hierarchical
PSD methodology. Original implementation and all frozen models remain intact.

`game_lab_data.py` reads only current saved schedule, cached verified rosters and
individual current/prior-season NBA histories. Both season observations must
exist; a missing current cache is not an empty season. It strips the target date
and future games, validates counts and IDs, deduplicates games, retains existing
role-aware season weights and reports unsupported requested players. It neither
calls feeds nor imports the research trainer. Up to 16 players, 200 appearances
each, 1 MB/file, eight cached input packs. No SQLite source writes or new schema.

`game_lab_http.py` adds one authenticated private GET. No simulation job, provider
quota, scheduler or collection owner is introduced. Two adapter lines in server.py
preserve existing routing. The browser runs a dedicated cancellable Web Worker,
with 1,000/5,000/10,000 draws, a deterministic seed and two result-cache slots.
Only small chart summaries cross the worker boundary. Threshold and alternative
comparisons reuse the same outcomes. New run/import/cancel invalidates old results;
request generations discard stale responses.

A schedule navigation link follows the selected game/book. A Parlay Lab button
copies only displayed contracts into a separate browser-local research handoff.
Game Lab reads a copy of the current sportsbook draft; no draft, wager, quote,
settlement record or recommendation is written back. Invalid/mixed-game/missing
players stop the complete-ticket result instead of grading a reduced ticket.
Existing licensed headshots and ESPN team logos are reused with neutral fallbacks.
