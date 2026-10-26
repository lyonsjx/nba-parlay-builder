# Cross-discipline task routing

## Route by the uncertainty and the failure cost

Choose one lead perspective accountable for the requested outcome. Add a supporting perspective when the task crosses its boundary. A perspective is a workflow, not necessarily a separate person or agent. Do not create delegation merely because a table lists multiple disciplines.

For a trivial task, proceed directly. For a substantial task, use a short brief: outcome; observed problem; lead; supporting checks; affected surfaces; evidence; scope. Use [templates/TASK_BRIEF.md](templates/TASK_BRIEF.md) if a persistent record would help.

| Trigger or dominant uncertainty | Lead skill | Supporting check | First decisive evidence |
| --- | --- | --- | --- |
| People cannot find or interpret an action | `courtside-product-design` | Software for feasibility; science if numeric meaning changes | Task walkthrough and observed interaction |
| Forecasts look too good, worse, or unstable | `courtside-data-science` | Data engineering for availability and identity | Point-in-time feature and split audit |
| Wrong rows, duplicates, missing data, freshness | `courtside-data-engineering` | Science for training impact; reliability for live impact | Grain, source timestamps, lineage, quality counts |
| A reproducible code failure or feature implementation | `courtside-software-engineering` | Design or data owner for domain semantics | Minimal reproduction and boundary contract |
| Invalid or poor constrained selections | `courtside-optimization` | Data engineering for eligibility; science for objective inputs | Mathematical formulation and independent feasibility check |
| Slow service or expensive computation | Software or optimization, based on measured bottleneck | Reliability for load and regression limits | Representative profile with latency distribution |
| Active outage, suspected exposure, auth boundary | `courtside-reliability-security` | Owner of affected code/data | Impact, containment option, evidence timeline |
| Review for readiness across surfaces | `courtside-quality-review` | Only disciplines touched by the diff | Claims mapped to observed evidence |
| Ambiguous mixed request | `courtside-task-routing` | Pick after reconnaissance | Hypotheses ranked by cheap discriminating tests |

## Sequencing rules

1. **Protect affected users first during incidents.** Contain or isolate within authorization; preserve evidence. Improve aesthetics or tune a model after service integrity is understood.
2. **Resolve semantics before presentation or optimization.** Agree on what “projection”, “available”, “updated”, and “eligible” mean before encoding those terms in UI or constraints.
3. **Validate the data before trusting model comparisons.** Source identity and historical availability failures invalidate downstream score claims. Recompute affected features and predictions after correction.
4. **Design and implementation inform each other.** Sketch the interaction and state model, check feasibility against real components and contracts, implement a vertical slice, inspect it at representative widths, then refine. Avoid a rigid phase gate for every small edit.
5. **Optimize after establishing correctness.** Freeze an objective and workload; measure a baseline; change one causal factor; compare under the same conditions.
6. **Integrate at the user's path.** Local checks are necessary but cannot prove that a person sees the correct player, timeframe, units, and recovery state.

## Handoff contract

A handoff contains the decision to make, the artifact or boundary it owns, the invariant it must preserve, evidence already collected, unresolved uncertainty, and the expected return. It must not say only “review this.”

Example: “Science owns the meaning of the interval. Return whether 22–31 is a prediction interval for one next-game outcome, its nominal coverage, and its held-out coverage with sample size. Design may change the wording and placement; it may not convert it into an 80% chance of exceeding 22.”

Record a contradiction where it occurs. If a new API field cannot distinguish unavailable from zero, the design cannot truthfully show the desired state. Change the contract within scope, or state that dependency. Do not paper over the mismatch in the view layer.

## Switching perspectives without losing continuity

Switch when a discriminating test changes the causal story. Carry forward the original user outcome and accepted constraints. Record the finding and the new next check in one sentence. Do not restart a full plan merely because the lead changed.

Example: “The screen is displaying the response accurately; the response joins two provider IDs for one name. Data engineering now leads the fix, followed by software regression checks and a design check of the unavailable state.”

## Conflicts and tradeoffs

| Conflict | Decision rule | Required evidence |
| --- | --- | --- |
| More attractive display hides freshness | Keep meaningful age/status visible; tune hierarchy | User can identify the stale value at the decision point |
| Better aggregate score harms a key slice | Investigate eligibility, sample size, and product consequence | Paired metrics, uncertainty, and agreed slice limit |
| Speedup changes numerical behavior | Define acceptable error from the task before measuring | Same-workload correctness comparison and resource profile |
| Hard constraints make the solver infeasible | Explain conflicting rules; offer explicit, authorized alternatives | Minimal conflicting set when feasible; independent recheck |
| Security control interrupts a flow | Preserve enforcement; redesign recovery and messaging | Unauthorized action remains blocked; legitimate flow completes |
| Scope excludes an otherwise useful change | Deliver the scoped result and identify the dependency | Concrete remaining limit, without an unrelated rewrite |

Universal thresholds do not resolve these conflicts. Use agreed product requirements or label a proposed threshold as provisional. A serious correctness failure cannot be averaged away by a scorecard.

## Worked route: “Make projections more trustworthy”

**Initial ambiguity:** “Trustworthy” could mean comprehensible, statistically reliable, fresh, or dependable under failure. Inspect the screen, response contract, feature availability, and evaluation report if available. Ask a targeted question only if the desired outcome remains materially ambiguous.

**Observed synthetic evidence:** A screen labels `0.78` as “confidence”; the underlying output is a next-game event probability, computed from an old injury snapshot. The validation report uses a random row split across snapshots of the same games.

**Route:** Data engineering establishes which injury version was available at each prediction time. Science rebuilds chronological game-grouped evaluation and defines the probability claim. Software carries model version and input snapshot through one response. Design names the event and horizon, displays the relevant update age, and specifies missing/stale states. Quality review traces the complete path.

**Done:** Historical inputs are reproducible; evaluation is valid for the stated use; displayed numbers match one coherent snapshot; the person can identify the event, age, and limitation. Better wording alone does not close the task. A statistically sound report alone does not close the interface work.

## Additional routes

- **“Fix the terrible comparison page.”** Design leads a task audit; software checks state restoration and layout; science reviews any changed metric descriptions. Preserve the existing model unless evidence requires model work.
- **“Increase optimizer projection.”** Optimization checks formulation and hard constraints; science checks input quality; design presents tradeoffs. Do not silently raise a salary cap or remove an unavailable player constraint.
- **“Scores are suddenly zero.”** Data engineering traces missingness and parsing; software checks null handling; reliability checks provider failure. Determine whether zero means a true observation or a fallback defect.
- **“The page takes five seconds.”** Software gathers traces; database/data owner handles repeated queries if they dominate; optimization handles repeated solving if it dominates. Design considers progressive disclosure only after truthful partial states are defined.

## Routing acceptance

A useful route names the next decisive check, avoids unnecessary specialists, keeps authorization intact, and ends in a user-observable outcome. See the routing skill's [standard](skills/courtside-task-routing/references/standards.md), [worked example](skills/courtside-task-routing/references/worked-example.md), and the package [acceptance scenarios](examples/ACCEPTANCE_SCENARIOS.md).
