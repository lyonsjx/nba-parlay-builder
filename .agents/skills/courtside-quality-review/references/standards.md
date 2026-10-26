# Integration review standard

## Evidence levels

| Evidence | Supports | Does not establish by itself |
| --- | --- | --- |
| Static inspection | Contract and implementation findings | Executed runtime behavior |
| Unit/contract test | The exercised invariant and inputs | Complete user flow or operational health |
| Screenshot inspection | Visible arrangement and content | Keyboard focus, correct data lineage, task completion |
| Interaction check | Observed flow and states | Broad usability across all users |
| Historical evaluation | Performance under the valid evaluation design | Causality or future guarantees |
| Load/fault/restore exercise | Behavior in the exercised environment | Universal resilience or production equivalence |
| Production observation | The observed window/population | All future cases or unmeasured failures |

Use the strongest evidence needed for the claim. Do not demand production evidence for every reversible local change. Do not call a deployment verified solely because the build succeeded.

## Cross-boundary invariants

The entity is the same across source, feature table, prediction, recommendation, and view. The time horizon is explicit. Units and denominators agree. Null and zero remain distinguishable. Model and feature versions are coherent. Historical evaluation uses available inputs. Recommendations obey hard rules. The interface communicates meaningful status. Authorization is enforced at the trusted boundary.

Select only affected invariants. A review of typography does not need every data pipeline audited. A changed event-probability label does need the output semantics checked, even if the change appears to be copy-only.

## Findings

Prefer a reproducible trigger and concrete consequence: “When A's response completes after B's, the view combines B's heading with A's forecast” is stronger than “race condition risk.” Cite the smallest useful location or artifact. Explain the failing invariant and expected behavior without prescribing a large rewrite unless necessary.

Classify confirmed defects separately from evidence gaps. “No keyboard check was run” is an evidence limitation; “the compare control has no keyboard activation path” is a defect when observed. A missing test can be a finding when it leaves a specific consequential behavior unprotected, but avoid treating test counts as quality.

## Severity

Blockers invalidate the product's core claim, break a critical task, corrupt data, violate hard constraints, expose unauthorized information, or exceed scope destructively. Major issues materially impair an important task or guardrail. Minor issues have limited local impact. Match the severity to the concrete context.

Do not average blockers away with a numeric score. A polished screen cannot compensate for leakage; excellent MAE cannot compensate for inaccessible essential controls; a fast solver cannot compensate for an invalid roster.

## Closure

A review record identifies scope, artifacts, observed checks, findings, decisions, exceptions, and unresolved evidence. If a finding is fixed, connect the new evidence to the original trigger. If the review remains limited, preserve the limit in the final conclusion.

An independent review can add value for complex or high-consequence changes when delegation is authorized and available. It is not a universal requirement and does not justify creating external tasks, contacting people, or accessing live systems without permission.
