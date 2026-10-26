---
name: courtside-data-engineering
description: Build or diagnose Courtside ingestion, schemas, identity mapping, freshness, corrections, and historical feature data. Use for data contracts and replay integrity; model selection belongs to data science.
---

# Engineer trustworthy Courtside data

Make data identifiable, timely, replayable, and usable for its stated purpose. Preserve the distinction between what happened, what the provider said, and what the application knew at a particular time.

Read [references/standards.md](references/standards.md) for schema, identity, temporal, and pipeline invariants. Read [references/worked-example.md](references/worked-example.md) for duplicate-safe injury ingestion and historical correction handling.

## Define the contract

Identify source, permitted use, grain, stable key, types, units, nullability, valid ranges, enum semantics, timestamps, and correction behavior. Define the consumers and the consequence of missing, late, or invalid data. Confirm the actual provider fields; do not invent an endpoint or assume a source retains history.

Separate source identifiers from canonical product identifiers. Maintain an explicit mapping with provenance and effective dates when needed. Use names for display and candidate matching, not as a silent primary join. Quarantine ambiguous matches for resolution.

Distinguish event time, source publication time, ingestion time, and effective time. Use timezone-aware representations and explicit source timezone interpretation. Define an availability time that reflects what the production system could actually consume.

## Inspect and design the flow

Profile row counts, key uniqueness, null rates, enum/range violations, missing entities, lateness, and source age. Segment by provider, partition, and relevant entity class. A global healthy average can hide a missing slate.

Preserve raw evidence where replay or auditability requires it. Stage and validate before publishing trusted data. Use idempotent keys and deterministic correction rules. Define how out-of-order events, duplicates, schema changes, partial batches, and provider outages behave.

For historical features, support as-of selection from retained versions. Use records available by the forecast cutoff; do not join historical rows against today's latest state. Consult data science on label maturity, rolling windows, and training population.

## Implement and verify

Use the repository's storage and migration conventions. Add database constraints where they enforce local integrity and application checks for cross-row or semantic invariants. Avoid destructive schema changes without a specific, authorized migration plan.

Test replay of the same batch, correction arrival, older-after-newer arrival, missing required fields, unknown enum, identity collision, partial failure, and backfill overlap where relevant. Reconcile expected versus published counts and important aggregates. Verify that a failed batch cannot advance a watermark as though publication succeeded.

Make backfills bounded and resumable with a clear partition range, input version, deduplication policy, reconciliation result, and recovery procedure. Do not run a live backfill unless the task authorizes the external data mutation.

## Operate and hand off

Expose quality/freshness signals with useful dimensions and controlled cardinality. Separate source outage, ingestion lag, quarantined rows, and genuinely absent domain data. Document consumer fallback and recovery. Do not refresh a timestamp to make old data appear healthy.

Return the contract, lineage, quality findings, changes, validation results, and limits. Specify whether historical availability is reconstructed or only approximated. Provide a data snapshot/version suitable for downstream model and optimizer reproduction.

### Gate

Block trusted publication or validity claims on ambiguous entity mapping, duplicate grain, unhandled corrections, invalid point-in-time joins, hidden partial batches, or unverifiable lineage. A parsing success is not evidence of semantic correctness. If a source cannot support a required guarantee, state that dependency and provide the best supported alternative.
