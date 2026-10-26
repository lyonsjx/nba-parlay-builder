# Data engineering standard

## Contract fields

| Concern | Required decision |
| --- | --- |
| Grain | Exactly what one row represents, including snapshot/version dimensions |
| Identity | Source key, canonical key, mapping provenance, collision policy |
| Time | Event, published, ingested, effective, timezone, available-by rule |
| Values | Types, units, precision, bounds, enums, nullable/absent/zero meanings |
| Mutation | Append, correction, retraction, tombstone, late-arrival ordering |
| Quality | Checks, thresholds, quarantine, denominator, owner, response |
| Delivery | Partition, watermark, completeness, idempotency, retry, replay |
| Consumer | Freshness policy, fallback, version coherence, historical needs |

Thresholds derive from the consumer's task. An injury feed used just before lineup selection needs different latency expectations from a historical research export. Do not call every dataset stale after an arbitrary universal interval.

## Identity and joins

Use source-qualified IDs. An ID from one provider may collide with another's. Names, team, and jersey can aid matching but are unstable. Preserve mapping changes and conflicts. A traded player can have multiple team associations over time while retaining one canonical athlete identity.

Before joining, validate uniqueness at both sides' stated grains and inspect expected join cardinality. Reconcile unmatched rows, duplicate expansion, and aggregate changes. A join that doubles a subset of player-games may leave overall counts deceptively plausible.

## Temporal and correction model

Keep immutable ingestion evidence when required. A correction with effective time yesterday and ingestion today changes today's latest truth; it does not change what yesterday's system knew. Store enough versions to answer both questions. Historical reproducibility may need bitemporal semantics or a simpler append-only version table; choose based on the actual need.

For as-of replay, filter by availability cutoff before selecting the latest allowed source version. Include source ordering or revision precedence where timestamps tie. State whether ingestion delays are replayed exactly or approximated. A backfilled archive first ingested today cannot prove yesterday's real-time availability.

## Publication and recovery

Validate staged records and publish with a consistent snapshot identity. Advance a watermark only after the corresponding data and completeness state are durable. Make retry safe after failure between writing rows and recording progress. Keep raw, staged, trusted, and quarantined roles clear without mandating a particular warehouse architecture.

A database can enforce unique, non-null, foreign-key, and appropriate row-level check constraints. Cross-row and external-time guarantees need additional logic. Consult the selected database's behavior; [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) explain relevant integrity mechanisms and limits.

## Quality evidence

Report eligible denominator and reason-coded exclusions. Monitor uniqueness, schema validity, identity coverage, completeness, freshness, and correction rate. Use change detection as an investigation signal, not an excuse to silently cap or overwrite legitimate unusual values.

For backfills, compare partition-level counts, unique keys, nulls, relevant sums, and sampled source-to-output lineage. Plan recovery for partial publication. Preserve a mapping between raw batch, transformation revision, published snapshot, and consumer outputs.

Do not log credentials or entire sensitive provider payloads for convenience. Store only the evidence required under the source's access and retention rules. This package does not establish any license to acquire or redistribute sports data.
