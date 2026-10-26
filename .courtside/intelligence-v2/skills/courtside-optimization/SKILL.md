---
name: courtside-optimization
description: Formulate and validate Courtside constrained selections or allocations, and measure computational improvements. Use for lineup feasibility, solver behavior, objective tradeoffs, and performance optimization; forecast training belongs to data science.
---

# Optimize a defined Courtside decision

First distinguish constrained decision optimization from runtime performance work. For constrained decisions, specify objective and feasible set. For runtime work, establish the representative workload and measured bottleneck. Use both workflows only when both uncertainties are present.

Read [references/standards.md](references/standards.md) for formulation, status, independent validation, and benchmarking. Read [references/worked-example.md](references/worked-example.md) for a fully enumerated toy roster with an injury correction.

## Constrained decision workflow

Define the entity and decision horizon. List variables, units, objective, hard rules, preferences, and data assumptions. Confirm actual platform/contest/product rules if relevant; never invent them from the NBA context. Describe whether the objective is expected points, utility, risk-adjusted value, or another explicit quantity.

Resolve identity, eligibility, salary/cost, positions, team constraints, and data version before solving. Check obvious feasibility bounds. Represent multi-position eligibility through explicit assignment if a single selection variable cannot enforce slot validity.

Choose an approach appropriate to scale and structure: enumeration for small fixtures, exact combinatorial algorithms, mixed-integer optimization, constraint programming, or a justified heuristic. Use the repository's supported solver when suitable. Do not claim a heuristic is optimal without a proof or certified bound.

Independently validate the result: unique entities, eligibility, slots, budget, exposure, locks, and other hard rules. Recompute the objective from accepted inputs. Compare against a simple feasible baseline or known small-instance optimum. Verify an infeasible input and a timeout path.

Return solver termination, feasible incumbent if any, bound/gap when meaningful and available, input snapshot, constraint summary, and important sensitivity. Distinguish optimal, feasible-but-unproven, infeasible-proven, time-limited-with-no-incumbent, and error. If preferences must be relaxed, show which and why; never relax a hard rule silently.

## Runtime performance workflow

Define the user's latency/resource problem and relevant correctness tolerances. Profile the actual critical path under a representative workload, including realistic data volume, warm/cold state, concurrency, and dependencies. Establish a baseline distribution and environment.

Choose a targeted change based on the bottleneck. Possibilities include query shape, reduced repeated work, algorithm choice, batching, caching, or data layout; none is the default answer. Include memory, freshness, and numerical tradeoffs.

Compare before/after under the same workload. Verify output correctness and meaningful tail behavior, not just mean latency. A faster result based on stale inputs is a regression. If the environment is noisy or samples are too few, qualify the conclusion and collect better evidence if authorized.

## Integration and gate

Science owns predictive validity of objective inputs; data engineering owns identity and timing; software owns version coherence and delivery; design owns interpretable tradeoffs and failure states. Bring them in only at affected boundaries.

Pass when the decision is feasible under the declared rules, claims match solver evidence, and performance claims use comparable measurements. Block on invalid hard constraints, mixed snapshots, silent relaxation, unsupported optimality, or a speedup that violates correctness. Deliver the result and limits without deploying or running expensive external computation unless authorized.
