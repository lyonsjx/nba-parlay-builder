---
name: courtside-task-routing
description: Route ambiguous or cross-discipline Courtside tasks across design, science, software, data, optimization, and operations. Use when cause or ownership is uncertain; skip for obvious single-discipline edits.
---

# Route a Courtside task

Turn a broad request into a useful sequence of evidence and work. Keep the original outcome and authorization intact. A lead perspective owns integration; supporting perspectives own specific checks. Routing does not require delegation or separate chats.

## Establish the task

Read the request and applicable repository guidance. Inspect the narrowest relevant surface: screen, reproduction, response, data contract, evaluation, trace, or constraint set. Do not infer a framework, provider, or existing implementation from the Courtside name.

Identify the user's desired outcome, the current observation, and the main uncertainty. Separate facts from hypotheses. If missing context changes correctness or scope, ask a targeted question while doing independent reconnaissance. Otherwise state a reasonable assumption and proceed.

## Select the lead

- Choose **product design** for task comprehension, interaction, hierarchy, accessibility, and adaptive layout.
- Choose **data science** for predictive validity, target definition, calibration, uncertainty, and experimental claims.
- Choose **software engineering** for behavior, contracts, application structure, and implementation defects.
- Choose **data engineering** for identity, ingestion, schema, historical availability, freshness, and replay.
- Choose **optimization** for objectives, hard constraints, allocation, feasibility, or measured computational tradeoffs.
- Choose **reliability/security** for active incidents, authorization, sensitive boundaries, failure containment, and recovery.
- Choose **quality review** when the requested outcome is an evidence-based readiness assessment.

Read [references/standards.md](references/standards.md) for mixed tasks or contested tradeoffs. Read [references/worked-example.md](references/worked-example.md) for a concrete investigation with a changing lead.

## Make the route actionable

For substantial work, record a compact route:

```text
Outcome:
Observed evidence:
Lead perspective and reason:
Supporting checks and owned invariants:
First discriminating test:
Affected boundaries:
Acceptance evidence:
Scope/authorization limits:
```

Avoid listing every discipline by default. A supporting check needs a concrete question, invariant, and expected return. Use installed specialist skills when available. If a skill is absent, use the relevant perspective directly and state only a material missing capability; do not pretend it was invoked.

## Execute and adapt

Start with cheap checks that distinguish competing causes. A confusing number might be wrong, mislabeled, or stale; inspect the contract and lineage before redesigning every page. An inaccurate result might be a join defect before it is a model defect.

When evidence changes the diagnosis, change the lead and carry forward the task state. State the finding, new owner perspective, and next decisive check. Preserve completed valid work. Do not expand to unrelated cleanup.

Resolve semantics and data validity before optimizing downstream decisions. In an incident, contain impact before normal feature development. Iterate design and implementation together when feasibility or interaction behavior is uncertain.

## Integrate and close

Trace one complete path across every changed boundary. Confirm that all disciplines use the same entity, units, horizon, eligibility, and version. Resolve contradictions explicitly. A local score, successful build, or screenshot is evidence for one claim, not every claim.

Return the requested result plus a concise account of what changed, what was checked, and material limits. For review-only work, return findings and evidence without performing fixes. For implementation work, carry authorized changes to a reviewable result; avoid ending with a plan when the user asked for execution.

### Gate

The route passes when the next action is concrete, support is limited to affected boundaries, the end-to-end outcome is checked, and unresolved dependencies are named. Reject a route that creates unnecessary approval steps, treats specialization as authority to change scope, or substitutes more planning for available work.
