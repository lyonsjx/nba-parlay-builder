# Quality gates and evidence

Gates are decision criteria, not a demand for a large ritual on every task. Select the rows affected by the change. Use existing repository checks and add only the checks that resolve meaningful uncertainty. A copy change does not need a full model retraining run; a feature definition change may require one even if only two lines changed.

Mark each applicable gate **PASS**, **FAIL**, **NOT RUN**, or **NOT APPLICABLE** with a reason. Do not turn unknown evidence into PASS. A blocked gate can support a qualified handoff, but cannot support a claim of completion that depends on it.

## Shared gates

| Gate | Evidence | Blocking failure |
| --- | --- | --- |
| SCOPE | Request, changed surfaces, existing work preserved | Unrequested application/configuration changes or external side effects |
| MEANING | Defined units, entities, timestamps, states, and decision | A consequential ambiguity is hidden behind a label or default |
| CORRECTNESS | Relevant behavior checked at domain boundaries | Wrong identity, invalid constraint, misleading state, unauthorized access |
| EVIDENCE | Reproducible commands or observations and actual results | Invented test/benchmark/validation claims |
| INTEGRATION | One user path across changed boundaries | Individually correct parts combine into an incorrect product |
| HANDOFF | Result, limits, unresolved dependencies, and next action | User cannot distinguish implemented, verified, and proposed work |

## Specialist gates

| Discipline | Minimum useful evidence | Additional evidence when the risk warrants it |
| --- | --- | --- |
| Product design | Task and hierarchy; narrow/wide layout inspection; meaningful states; keyboard/touch path | Screen-reader check; content stress; 200% text and reflow checks; usability sessions |
| Data science | Target and availability audit; relevant baseline; valid splits; same-cohort metrics; uncertainty and slices | Calibration/coverage analysis; ablations; clustered resampling; search-history audit; prospective shadow evaluation |
| Software | Reproduction or acceptance behavior; contract check; required project checks; meaningful regression test | Race/cancellation; migration compatibility; error injection; end-to-end path |
| Data engineering | Grain and keys; null/duplicate/freshness checks; replay and correction behavior | Point-in-time reconstruction; backfill reconciliation; provider schema failure injection |
| Optimization | Formulation; independent feasibility; baseline comparison; solver status | Optimality bound/gap; timeout behavior; uncertainty sensitivity; robust/stochastic alternatives |
| Reliability/security | Impact or threat boundary; enforcement/failure check; observability and recovery | Load/fault tests; cross-account tests; secret scanning; restore exercise; incident rehearsal |
| Cross-discipline review | Claim-to-evidence map; changed-boundary trace; severity-ranked findings | Independent review if authorized and useful; sampled production evidence when authorized |

## Design acceptance in observable terms

“Looks polished” is insufficient. For a player comparison flow, require the user to find a player, add a comparison, understand the metric and horizon, change a filter, and recover from an unavailable result. Record the tested widths, input modes, and data states. A screenshot can prove visual arrangement; it cannot prove focus behavior or task success.

For a web interface, use WCAG 2.2 AA as the target when applicable. Check normal text contrast of 4.5:1 and large text of 3:1; applicable non-text contrast of 3:1; visible keyboard focus; semantic labels; reflow at 320 CSS px except content that needs two-dimensional layout; and the 24-by-24 CSS px target-size criterion with its exceptions. Prefer larger touch areas for comfortable mobile use. These spot checks are not a conformance certification. See [W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/).

## Model acceptance without score theater

Define the primary metric and guardrails before inspecting the final evaluation. Example project-specific proposal: lower next-game points MAE on the same eligible player-games, no material increase in severe errors among the starting-player slice, and acceptable interval coverage. The allowed degradation and uncertainty procedure must be chosen for the task; no fixed number in this package is a universal release criterion.

Reject a promotion claim if leakage, identity errors, selective exclusions, or reused holdouts invalidate the comparison. A p-value or a small mean improvement does not cure an invalid design. A confidence interval spanning harm can justify more data or a constrained trial; it does not establish broad superiority.

## Operational acceptance

Define service-level indicators from the user outcome. Measure response availability separately from useful fresh-data availability if both matter. Specify the window, eligible denominator, freshness threshold, and treatment of dependency outages. Separate a proposed target from an observed result. A rollback plan must identify a compatible prior version, data implications, trigger, and verification step.

## Severity and stop conditions

- **Blocker:** Invalid science underlying a claim, unauthorized data access, corrupt data, hard constraint violation, destructive out-of-scope change, or an unusable critical path. Fix or explicitly restrict the outcome before calling it ready.
- **Major:** Important task is materially impaired; a key slice regresses; failure recovery is absent; monitoring misses the relevant failure. Resolve before release or record an authorized, bounded exception with an owner and expiry.
- **Minor:** Localized friction or maintainability issue with limited impact. Address within scope or record it without expanding the task unnecessarily.

An exception records the failed gate, consequence, compensating control, owner, expiry/recheck condition, and who accepted it. It cannot override authorization or conceal invalid results.

## Example evidence record

Synthetic example, not an executed application check:

| Claim | Check | Result | Decision |
| --- | --- | --- | --- |
| Selection survives resize | Select two players, resize 390→1440→390 | Proposed check; NOT RUN | Cannot claim verified behavior |
| Forecast improves | Frozen chronological cohort; paired MAE | Synthetic delta −0.18; interval [−0.42, +0.07] | Improvement uncertain; retain baseline |
| Ingestion is replay-safe | Same batch ingested twice | Executable fixture in this package | Toy invariant only; inspect production implementation |
| Optimizer respects cap | Enumerate fixture; recompute salary | Executable fixture in this package | Toy formulation verified; no real contest claim |

Use [templates/RELEASE_EVIDENCE.md](templates/RELEASE_EVIDENCE.md) for a concrete review record. Package-level validation verifies these deliverables; it does not validate the user's application.
