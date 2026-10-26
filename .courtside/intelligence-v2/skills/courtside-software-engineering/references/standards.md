# Software engineering standard

## Contracts carry meaning

A prediction response should keep its entity, game/slate, prediction horizon, units, model version, feature snapshot, generated time, and data status coherent. Adapt fields to the real architecture; this is a semantic checklist, not a mandated API schema.

Use a discriminated state where it prevents ambiguity. For example, `ready` can contain a valid estimate; `unavailable` has a reason and no fabricated estimate; `stale` contains last valid data plus explicit age and policy. An API can use another representation if consumers preserve the same distinctions.

Document whether a field is optional, nullable, zero-valued, or not applicable. Validate finite numeric values, sensible domain ranges, enum membership, and identity. A runtime validator should reject malformed external data before it enters trusted domain state.

## State ownership

Keep one owner for each durable fact. Derive displayed values from that owner rather than maintaining competing copies. Persist user intent such as selected players independently from transient request status. Make state transitions explicit when requests can overlap.

Server responses need request identity or version acceptance rules. A client should commit only a response matching the active selection and relevant input version. Cancellation reduces wasted work; an acceptance guard protects correctness when cancellation races or is not honored.

## Caching and invalidation

A cache key includes every input that changes the result: entity, horizon/slate, constraints, model/input version, and account scope where relevant. Do not put sensitive values into keys or logs without need. Distinguish result age from metadata retrieval time. Invalidate based on domain changes, not only a timer.

If a dependency returns partial data, define whether to serve a coherent last-known snapshot or a partial result. Do not combine old and new pieces while presenting a single fresh result. Test updates that arrive during computation.

## Compatibility and migrations

Use expand/contract when a rolling change needs old and new consumers to coexist: add compatible schema, deploy compatible readers/writers, backfill with reconciliation, switch traffic, then remove obsolete fields after evidence permits. A code rollback may not undo a data migration. Test compatibility against the actual deployment sequence if migration work is in scope.

Do not introduce destructive migrations casually. Identify irreversible steps and backup/restore implications before execution. An implementation task does not automatically authorize modifying live data or infrastructure.

## Testing and maintainability

Choose tests from failure modes: domain unit tests for invariants, contract tests for external boundaries, integration tests for data flow, and an end-to-end check for critical user paths. Keep fixtures representative and obviously synthetic. Avoid giant snapshots that obscure the behavior under test.

Prefer explicit interfaces and small cohesive modules. Comments should explain non-obvious constraints or why a seemingly simpler approach is incorrect. Remove dead branches caused by the change when it is safe and local; avoid broad style refactors that obscure review.

Record performance effects only when measured with a relevant workload. A new memoization layer can increase memory or stale-state risk. A simplification that meets requirements may be preferable to a complex micro-optimization.
