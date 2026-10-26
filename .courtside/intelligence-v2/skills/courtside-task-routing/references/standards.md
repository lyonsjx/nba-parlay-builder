# Routing standard

## Three questions before assigning a perspective

1. What is the person trying to accomplish?
2. Which uncertainty most threatens that outcome?
3. What observation would most cheaply change the next action?

The lead is the perspective best able to resolve question two, not necessarily the discipline mentioned in the user's wording. “Fix this screen” may still be a design task, but an inspection can reveal a data identity defect. Explain a meaningful route change without losing the requested screen outcome.

## Evidence order

Use observable behavior and actual artifacts before assumptions about architecture. In a data product, trace identity and time before trusting aggregates. In a model workflow, validate eligibility and historical availability before comparing algorithms. In performance work, profile the actual critical path before adding caches. In design work, establish the task before choosing components.

No single sequence covers every task. Incident containment can precede a full causal diagnosis. A static layout task may have no scientific uncertainty. A pure historical analysis may have no UI work. Match effort to the consequence and reversibility of the decision.

## Ownership at shared boundaries

| Boundary | Lead question | Joint invariant |
| --- | --- | --- |
| Data → model | Was this information knowable at prediction time? | Identity, time, missingness, and feature meaning agree |
| Model → API | What exactly does this output estimate? | Target, horizon, units, calibration/coverage, version travel together |
| API → interface | Can the user interpret and act on it? | Zero/unknown/stale/error states remain distinguishable |
| Model → optimizer | Is the objective suitable for the decision? | Forecast scale, eligibility, uncertainty, and scenario agree |
| Optimizer → interface | Is this recommendation valid and explainable? | Constraints, solver status, timestamp, and objective are visible as needed |
| All → operations | How does failure affect the task? | Partial or degraded results are truthful and recoverable |

## Conflict record

Record competing requirements, the consequence of each choice, evidence, decision owner, and the smallest reversible decision. If a requested interaction requires a contract capability that does not exist, identify and resolve that dependency within authorization. If it cannot be resolved, deliver a truthful reduced state with a specific limitation.

Do not rank disciplines permanently. Statistical honesty can constrain a design label; interaction research can reveal that a technically valid metric does not support the user's decision; operational limits can constrain computation; security boundaries constrain all paths. The task determines the tradeoff.

## Readiness rubric

A good route can be executed without guessing who owns the next question. It names evidence, not only activities. It has one integrated completion criterion. It uses only necessary supporting perspectives. It does not authorize changes on the user's behalf. It can shrink as uncertainty is resolved.

When evaluating a route, ask whether removing one supporting perspective loses an important invariant. If not, remove it. Ask whether another hour of planning will change the next action. If not, start the action.
