# Worked example: an invalid recommendation after an injury update

All artifacts and numbers in this case are synthetic.

## Request and first observation

“The best lineup still includes a player who was ruled out. Fix it and make the state clear on mobile and desktop.” The lineup is labeled updated at 18:03. The injury table contains an OUT event published at 18:01. Several causes remain possible: ingestion lag, identity mismatch, eligibility logic, stale optimization inputs, or an interface showing an old result with a new timestamp.

Start with software and data reconnaissance. Do not retrain the forecast model or redesign the full dashboard. Capture the selected slate, athlete ID, request ID, injury version, optimization input version, and displayed timestamp. These values are safe synthetic identifiers in this exercise; in a real system, avoid exposing sensitive payloads in logs.

## Evidence and route change

The API returns roster `r17` generated at 17:58 against injury snapshot `s40`. A metadata refresh at 18:03 updated a generic `updated_at` field. The interface uses that timestamp as the recommendation age. Snapshot `s41` correctly excludes the player, but the cached roster key includes only slate and salary cap.

**Lead:** software engineering, because cache identity and response semantics are now the dominant defect. **Support:** data engineering verifies correction order and snapshot completeness; optimization defines the eligibility/version invariant; product design specifies the invalidated and recomputing states. Reliability checks how frequently the failure can occur and what signal will reveal it.

## Concrete handoffs

- Data returns a monotonic snapshot identity scoped to provider and slate, plus completeness and publication time. It explains whether a correction can arrive out of order.
- Optimization accepts one coherent snapshot and returns the input version with the result. A post-solve validator checks current eligibility before presenting a usable result.
- Software keys cached results by all decision-relevant inputs and rejects publication if the active version changed during solving. It does not merely refresh the timestamp.
- Design displays “Inputs changed — recompute lineup” for an invalidated prior result, preserves selected filters, and exposes the unavailable player with a reason. On a wide window the reason is next to the roster; on a narrow window it is in the result status before the action.

## Acceptance sequence

1. Generate a result under `s40`.
2. Deliver OUT event `s41` while the old result is cached.
3. Confirm that the old result cannot be represented as current or valid.
4. Begin recomputation, then deliver another correction while solving.
5. Confirm the completed result is either tied to the current snapshot or clearly invalidated again.
6. Resize between narrow and wide windows; keep filters and status semantics.
7. Replay the same event and an older event; verify no downgrade or duplicate notification.

## Closure

Evidence would include cache/contract tests, a correction-order fixture, independent eligibility validation, and observed narrow/wide states. If only the backend tests ran, report that UI verification remains outstanding. The final result should explain the stale-input defect and the corrected behavior. “Added a red OUT badge” alone leaves the invalid recommendation usable and fails the task.
