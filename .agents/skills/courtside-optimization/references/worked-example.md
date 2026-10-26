# Worked example: an auditable three-player roster

This is a synthetic teaching problem with invented units and rules. It is not a real NBA or fantasy contest rule set.

Choose exactly three unique eligible athletes. Total cost must be at most 18. Include at least one guard (G) and one forward (F). Maximize the sum of projected points. Each athlete has one position in this toy case.

| ID | Position | Cost | Projection | Eligible |
| --- | --- | --- | --- | --- |
| A | G | 8 | 15 | Yes |
| B | G | 6 | 11 | Yes |
| C | F | 7 | 14 | Yes |
| D | F | 5 | 9 | Yes |
| E | C | 4 | 8 | Yes |

## Enumerate and verify

There are ten three-athlete combinations. Reject ABC (cost 21), ABD (19), ACD (20), and ACE (19) for budget. Reject ABE for lacking an F and CDE for lacking a G. The feasible combinations are ADE (cost 17, value 32), BCD (18, value 34), BCE (17, value 33), and BDE (15, value 28). The unique optimum is **BCD**, cost 18, value 34.

Check every rule independently. In executable code, enumerate systematically rather than relying on intuitive pruning. The package's synthetic fixture verifies BCD and the full feasibility predicate.

## Injury correction

Snapshot s2 marks B ineligible. Revalidate the old result before presenting it as usable. It fails eligibility even though its stored cost and objective remain valid numbers. Resolve again under s2: ADE is feasible with value 32 and becomes the optimum. Attach s2 to the result.

A cache key using only budget and roster size would be incorrect because eligibility changed. A solver finishing under s1 after s2 arrives must not publish its result as current. Software needs a version acceptance rule; data engineering needs a coherent snapshot; design needs an invalidated/recomputing state.

## Infeasibility and timeout

If the cap falls to 14, no combination satisfies all rules: the cheapest three cost 15. Explain that bound and preserve the cap. Do not silently choose two athletes. If a real solver times out, return a validated incumbent as “feasible, optimality unproven” if it has one; otherwise report no feasible solution found within the limit, without asserting infeasibility.

## Sensitivity

Under s1, BCD exceeds BCE by one projected point. A small change to D or E could reverse them. Report that the decision is close if it matters to the user. Do not invent a probability that BCD will outperform BCE from these point forecasts. That requires an outcome distribution and dependence assumptions.

## Runtime extension

For a much larger problem, first profile formulation construction and solver time. A cached formulation might reduce overhead, but changing constraints or input snapshots must invalidate the relevant parts. Benchmark the same instances and time budgets. A faster answer from skipping eligibility checks fails correctness even if its projection is higher.
