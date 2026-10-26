# Experiment record / model card

- Question and intended decision: [Prediction or causal question; keep them distinct]
- Target: [Entity, observation unit, horizon, units, outcome maturity]
- Prediction cutoff: [When the estimate would be issued]
- Eligibility and label policy: [DNP, postponed, missing, traded, incomplete]
- Data lineage: [Source versions/hashes, availability rule, identity mapping]
- Feature ledger: [Field, event/published/ingested time, lookback, correction policy]
- Baseline: [Operational or simple relevant comparator]
- Split design: [Chronological boundaries, grouping, gap rationale]
- Preprocessing/calibration: [Where each operation is fit]
- Search: [Trials, budget, selection rule, seeds/environment]
- Primary metric and guardrails: [Chosen before final evaluation]
- Uncertainty method: [Paired comparison and dependence assumptions]

| Cohort / slice | N eligible | N scored | Baseline | Candidate | Paired delta / uncertainty |
| --- | --- | --- | --- | --- | --- |
| [Primary] | [N] | [N] | [Metric] | [Metric] | [Interval/method] |

- Calibration / interval evidence: [Reliability bins/counts or coverage plus width]
- Ablations and stress cases: [Question and outcome]
- Exclusions and missingness: [Counts and reasons]
- Limitations: [Validity and generalization boundaries]
- Decision: [Promote / retain / investigate / limited trial, with reason]
- Reproduction: [Code revision, environment, inputs, commands, prediction artifacts]
- Monitoring and reversal: [Operational dependencies, delayed outcome checks, rollback trigger]

Do not present an empty form or synthetic entries as an executed experiment.
