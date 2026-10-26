# Data science and validation standard

## Prediction contract

Record `(entity, game, prediction_time, horizon, target, units, eligibility, feature_snapshot, model_version)`. Examples: expected points in the next scheduled game; probability of at least 20 points; or an interval for one game's points. These are different outputs and need different evaluation. Define whether “next” is resolved at request time or from a fixed slate.

Missing labels, DNP, cancellations, and rescheduled games need explicit policy tied to the product decision. If a model is conditional on playing, label that condition and evaluate the availability prediction separately if the product requires it.

## Temporal validity

Split before learning transforms. Ensure training labels were available before each simulated training cutoff. Ensure prediction features were available before each forecast cutoff. Use as-of joins over versioned records; a record with an old effective date but a new ingestion timestamp may be unavailable historically.

Pipelines help keep learned preprocessing within training folds, but they cannot correct a feature table already containing future information. See [scikit-learn's leakage guidance](https://scikit-learn.org/stable/common_pitfalls.html).

Maintain a feature availability ledger: field, source, event time, publication time, ingestion time, maximum lookback, correction policy, and permitted cutoff. A “season average” computed over the full season is invalid for an early-season prediction. A rolling statistic must exclude the target game and respect completed/available results.

## Metrics and uncertainty

For regression, report absolute or squared error according to the decision and inspect tails. For probabilities, use proper scoring, discrimination where useful, and reliability analysis. Brier loss mixes calibration and discrimination, so a lower value alone does not prove improved calibration. See [scikit-learn calibration](https://scikit-learn.org/stable/modules/calibration.html).

For intervals, assess coverage and width jointly; an extremely wide interval may cover well and provide little value. Label conditional coverage limits. Do not imply guarantees from a nominal level.

Use paired loss differences on a common cohort. Choose a dependence-aware unit for uncertainty: game, slate/date block, player, or a justified multiway procedure. Explain limitations when dependencies overlap. Report the interval and practical effect size, not only a significance threshold. Keep exploratory subgroup discoveries separate from prespecified guardrails.

## Comparison discipline

Record every meaningful trial and the final selection rule. Use the same resource budget when the comparison concerns algorithm choice, or disclose differing budgets. Include an operational baseline such as recent mean or existing production model where relevant. A candidate that scores slightly better but is unavailable for many more cases may be worse for the product.

Separate development metrics from final evaluation. If an error analysis on the final period causes a model change, that period has informed development. Use a fresh holdout, rolling prospective evaluation, or clearly qualified report rather than rebranding the same period as untouched.

## Reproducibility and readiness

Store immutable input references or hashes, environment, code revision, seed policy, feature schema, split boundaries, eligibility counts, and output predictions. Seeds do not guarantee determinism across all libraries/hardware; record material numerical limitations.

A model record states intended use, excluded use, target, input availability, baseline, evidence, limitations, operational dependencies, monitoring, and promotion/rollback criteria. Drift is a signal for investigation, not automatic proof that predictive quality degraded. Monitor delayed outcome metrics once labels mature, along with freshness and availability.

For causal claims, define the intervention, assignment/identification strategy, confounders, estimand, and assumptions separately. Predictive improvement from an injury feature does not establish the causal effect of an injury on points.
