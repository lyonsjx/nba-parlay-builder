---
name: courtside-software-engineering
description: Implement, refactor, or debug Courtside application behavior and contracts with focused verification. Use for code changes, concurrency, and integration; route statistical validity or ingestion semantics to their disciplines.
---

# Implement dependable Courtside behavior

Complete the authorized software change with explicit domain behavior and proportionate verification. Follow the repository's architecture and commands. Preserve user work and avoid unrelated cleanup.

## Establish the change

Read applicable repository instructions. Inspect the working tree, surrounding modules, callers, tests, and relevant contracts. Reproduce the reported defect or define observable acceptance for the feature. Identify the boundary at which behavior becomes incorrect.

Do not choose a new framework, state library, database, or deployment arrangement merely because it is familiar. If a dependency or architectural change is necessary, explain the concrete reason and use the existing authorization boundary.

Read [references/standards.md](references/standards.md) for contract, state, concurrency, and compatibility checks. Read [references/worked-example.md](references/worked-example.md) for an asynchronous response race and the regression evidence that matters.

## Model the behavior

Define inputs, outputs, state transitions, invariants, errors, and ownership. Make units, source-qualified identity, nullability, timestamps, model versions, and input versions explicit at data-product boundaries. Do not use display names as keys or let `0` collapse into a missing state.

Keep domain rules testable outside presentation code when the architecture permits. Share rules that must agree across consumers. Validate untrusted input at the trusted boundary. A compile-time type does not validate a provider or network payload.

For asynchronous work, specify cancellation, duplicate requests, stale completion, partial failure, retry, and unmount behavior. Prefer a coherent snapshot to a response assembled from incompatible versions. Do not assume aborting a request is sufficient to prevent its result from being committed.

## Implement a coherent slice

Change the smallest set of modules that delivers the requested outcome. Preserve public contracts unless change is necessary and consumers are accounted for. For evolving schemas, use an appropriate compatibility plan, including migration order and rollback constraints.

Make failure handling useful. Preserve valid state where appropriate, explain recoverable errors, and distinguish permanent validation failures from transient dependency failure. Bound retries and avoid duplicate side effects through idempotency where needed.

When UI changes are involved, use the intended interaction and state model. Consult product design for information hierarchy and input behavior. When numeric semantics change, consult the data/science contract rather than guessing from existing labels.

## Verify the risk

Run required project checks and focused checks of changed behavior. Add meaningful regression coverage for a consequential defect. Verify success, important boundary inputs, and the failure that motivated the work. Use integration or end-to-end checks when the defect crosses layers.

For a race, control completion order. For identity, use colliding display names. For missingness, test zero, null, absent fields, and malformed payloads as distinct cases. For a cache, vary every decision-relevant input. Avoid tests that merely snapshot implementation details without checking the invariant.

Inspect the final diff for unrelated changes, accidental secrets, generated noise, and contract mismatches. Record checks that could not run and why. Do not keep broadening a passing verification suite without a new unresolved concern.

## Deliver and gate

Report resulting behavior, reason for the change, tests/observations, and material limits. Include exact files or artifacts when useful. Distinguish local verification from deployment. Follow user authorization for commits, pushes, and external actions; this skill does not add it.

Block readiness on a broken critical path, an incompatible unhandled consumer, data corruption, an authorization defect, or a claim unsupported by executed evidence. A passing build cannot compensate for a known wrong-entity or stale-response error.
