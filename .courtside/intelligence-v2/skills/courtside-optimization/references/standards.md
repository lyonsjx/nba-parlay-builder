# Optimization and computational performance standard

## Formulation

For a simple selection, define binary `x_i`, projected value `p_i`, cost `c_i`, budget `B`, and roster size `K`. Maximize `sum(p_i*x_i)` subject to `sum(x_i)=K`, `sum(c_i*x_i)<=B`, eligibility, and all actual product rules. These symbols are a starting pattern, not a real contest specification.

For positional slots, use `y_i,s` only where athlete `i` is eligible for slot `s`, enforce one athlete per slot, and prevent an athlete occupying multiple slots. Exposure constraints across multiple lineups, locks, exclusions, team limits, and correlated outcomes require their own explicit formulation.

Hard constraints define validity. Soft preferences belong in the objective or an explicit ordered relaxation policy. Penalty weights change meaning with scale; document units and sensitivity. Do not choose a huge constant without understanding numerical conditioning and solver behavior.

## Status and independent checking

Check feasibility outside the solver integration. A solver can solve the wrong model perfectly. Validate source identity, accepted input snapshot, assignment, budget, eligibility, and recomputed objective. For small cases, enumerate every feasible combination as an oracle.

Record solver/version, parameters, time budget, termination, incumbent, and bound if provided. A time limit is distinct from infeasibility. A feasible incumbent is distinct from proven optimality. Follow the selected solver's documented statuses; [SciPy milp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html) illustrates the need to inspect termination and bounds rather than only a returned vector.

## Uncertainty and robustness

Expected-value maximization does not itself account for variance, correlation, or uncertainty in estimates. If the user's decision requires risk management, define it explicitly. Compare plausible scenarios, perturb uncertain inputs, or use a robust/stochastic formulation when justified. Do not add a risk penalty that silently changes the requested objective.

Report instability when small input changes cause large recommendation changes. Explain near-equal alternatives when useful. A single deterministic optimum can be mathematically correct and practically fragile.

## Infeasibility

First check contradictory locks/exclusions, insufficient eligible players, incompatible slot coverage, and minimum feasible cost. A solver's irreducible inconsistent set can help when supported; a human-readable explanation still needs domain context. If infeasibility is not proven because of a timeout, report that uncertainty.

Suggest the smallest relevant rule edit only when preferences are negotiable. Changing a locked hard cap without instruction is not an acceptable recovery. Preserve the original constraints and record any accepted alternative.

## Benchmarking

Define hardware/runtime, dataset version, workload distribution, concurrency, warmup, sample count, measurement boundary, and comparison procedure. Compare median and tails plus resources meaningful to the user. Separate server computation, network transfer, and rendering when the bottleneck is uncertain.

Do not mix cold-cache baseline with warm-cache candidate. Prevent benchmarks from accidentally using cached outputs when the intended task is recomputation. Validate numerical/semantic equivalence at the chosen tolerance, with the tolerance set before the result is interpreted.

Use profiling to guide work and benchmark to validate the final claim. A profiler identifies where time is spent; it does not prove user-visible improvement. Include overhead and invalidation costs of new caches or precomputation.
