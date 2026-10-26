# Worked example: correction-safe injury history

All IDs, events, and timestamps are synthetic UTC values.

## Contract

Raw event grain: one source revision for one athlete/slate status. Key: `(provider, event_id)`. Semantic identity: canonical athlete mapping from a versioned crosswalk. Retain `published_at`, `ingested_at`, `revision`, `status`, and raw batch reference. Allowed statuses are a provider-specific enumeration mapped explicitly to domain values.

Define production availability as the later of publication and ingestion for this source. A provider embargo or transformation delay could require a later cutoff in a real implementation. Do not treat this example rule as universal.

## Events

| Event | Published | Ingested | Revision | Status |
| --- | --- | --- | --- | --- |
| e1 | 17:00 | 17:01 | 1 | Questionable |
| e2 | 18:00 | 18:02 | 2 | Out |
| e3 | 17:30 | 18:05 | 1 | Questionable |
| e4 | 18:04 | 18:06 | 3 | Available |

Assume `e3` is an older delayed event whose provider ordering cannot supersede revision 2. The contract must explain how provider revision and event identity interact. Never sort only by ingestion time and declare the last arrival authoritative.

At cutoff 18:01, only e1 is available to this application, even though e2 was published at 18:00. At 18:03, e2 is selected. At 18:05, e3's late arrival does not downgrade the latest state. At 18:07, revision 3 is available. Replaying e2 twice changes neither row count nor selected state.

## As-of algorithm

```text
1. Select the athlete/slate/provider using stable IDs.
2. Filter records to availability_time <= forecast_cutoff.
3. Apply documented revision precedence and deterministic tie handling.
4. Return the selected status plus provenance and availability metadata.
5. If mapping or ordering is ambiguous, return an explicit unresolved state.
```

A latest-state table can serve the live interface, but historical evaluation reads the retained version history. An OUT status corrected later is not erased from the historical knowledge state.

## Failure and recovery

A batch contains 100 expected entities, 97 valid rows, two unknown status values, and one unmapped athlete. Quarantine the three failures with reasons. Publish an explicit incomplete snapshot only if consumers support it; otherwise retain the prior trusted snapshot and mark the dependency degraded. Do not report all 100 as fresh because a network fetch succeeded.

If publication fails after row writes but before progress recording, replay must be safe through unique event keys or an equivalent idempotent mechanism. Reconcile row count, unique keys, selected latest status, and snapshot completeness after recovery.

## Evidence and downstream effect

Test duplicate replay, out-of-order arrival, correction, cutoff boundaries, provider-ID collision, and a failed publication watermark. Science uses the historical snapshots to rebuild features. Optimization uses one coherent eligibility snapshot. Design distinguishes “unavailable status” from an athlete being ruled out. Reliability watches source age, ingestion lag, and quarantine fraction separately.

The package's executable synthetic fixtures demonstrate these invariants in memory. They do not establish that a particular provider supplies revision numbers or a usable archive.
