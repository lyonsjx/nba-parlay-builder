# Selected-game worker budget recovery

The selected-game worker accounts for preparation, seeding and branch search in
its configured search budget. The parent allows a separate bounded 12 seconds
for process startup and result transfer, capped by the remaining 45-second
interactive deadline. Linux nice, CPU affinity, CPU-time and Node memory limits
remain unchanged.

A streamed feasible seed checkpoint can survive a parent wall-time deadline.
It carries no optimality proof. Every returned ticket still passes existing
selected-game, sportsbook, contract, compatibility, market freshness and
availability validation. Changing selection or yielding to guarded work discards
old work even when a checkpoint exists. Crashes and malformed outputs remain
errors. A bounded search with no ticket does not establish infeasibility.

This changes execution and status reporting only. Probability models, ranking
objectives, sportsbook pricing, user preferences, wagers, frozen forecasts and
scheduled research policy are preserved. Existing immutable runs are retained.
No database migration is required.

Verification: `reports/selected-game-timeout/`. Regression tests include real
subprocess cancellation, large output, deadlines and legacy protocol support,
as well as exhaustive small-pool comparisons and scoped service validation.
