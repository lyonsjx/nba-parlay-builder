# Data contract

- Dataset and consumers: [Purpose and owner]
- Source and access: [Provider, permitted access/use, retention]
- Grain and primary key: [Exactly one row represents...]
- Identity: [Source-qualified IDs, canonical crosswalk, ambiguity policy]
- Time semantics: [Event, publication, ingestion, effective, timezone]
- Availability rule: [What was knowable/consumable at a cutoff?]
- Correction and retraction: [Ordering, revision, tombstone, history]

| Field | Type / units | Null / absent / zero meaning | Validation |
| --- | --- | --- | --- |
| [Name] | [Type] | [Meaning] | [Rule] |

- Publication: [Batch/snapshot identity, completeness, atomicity]
- Idempotency: [Duplicate key and replay policy]
- Watermark: [Meaning and safe advancement condition]
- Freshness: [Consumer-specific threshold, denominator, fallback]
- Quality: [Uniqueness, range, enum, mapping, completeness checks]
- Quarantine: [Reason codes, evidence, owner, recovery]
- Backfill: [Bounds, resume, overlap, reconciliation, recovery]
- Lineage: [Raw batch → transformation → trusted snapshot → consumer]
- Compatibility: [Schema evolution and consumers]
- Evidence: [Actual fixture/replay/reconciliation outcomes and limits]
