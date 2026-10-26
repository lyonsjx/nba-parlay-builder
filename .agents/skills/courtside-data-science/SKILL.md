---
name: courtside-data-science
description: Build, evaluate, or diagnose Courtside forecasts, features, probability estimates, and experiments using point-in-time data and defensible validation. Use for statistical claims, not visual styling alone.
---

# Develop and validate a Courtside model

Produce a reproducible claim about a defined target and use case. Treat prediction quality, uncertainty, calibration, and decision utility as separate questions. Preserve the repository's actual data and modeling conventions unless the task requires changing them.

Read [references/standards.md](references/standards.md) for any substantive modeling or validation task. Read [references/worked-example.md](references/worked-example.md) when introducing a time-dependent feature or diagnosing suspicious gains.

## Define the estimand and decision

Specify entity, unit of observation, target, prediction time, horizon, eligible population, and downstream decision. For points forecasts, decide how DNP, postponed games, traded players, and incomplete outcomes are treated. Do not silently exclude difficult cases after seeing predictions.

Identify the current baseline and cost of errors. Choose a primary metric and relevant guardrails before viewing the final evaluation. A point forecast may use MAE or another loss aligned with the decision; an event probability needs proper scoring and calibration assessment; an interval needs coverage and width; a ranking needs decision-relevant ranking evaluation.

## Audit data availability

Trace features to source-qualified identity, source publication, ingestion, corrections, and historical snapshots. Distinguish an event's time from the time its content became available. Use the availability definition that reflects actual production operation, including delivery delays when relevant.

List target-derived and post-outcome fields. Audit rolling windows and joins. Keep all snapshots of the same outcome together where leakage would otherwise occur. Fit imputers, scalers, encoders, feature selection, and calibration using only appropriate development partitions.

If historical availability cannot be reconstructed, state the limit. A latest-state backtest must not be represented as a valid point-in-time evaluation. Data engineering may need to establish versioned history before further claims are supportable.

## Design the experiment

Use chronological development and evaluation for future prediction. Select windows that represent the intended horizon and retraining schedule. Group shared outcomes and relevant dependencies. Use rolling-origin folds for development when helpful; choose a separate untouched final period. Add a gap only when availability or label overlap requires it, and explain the reason.

Freeze data version, code revision, feature definitions, hyperparameter search space/budget, random seeds, metric, eligibility, and stopping rule. Compare candidate and baseline on the same eligible observations. Report coverage of the product population, not just scored rows.

Tune inside development. Fit any calibrator on disjoint appropriate data or cross-fitted predictions. Inspect final holdout once for the planned decision; repeated use converts it into development data and requires a new evaluation strategy.

## Evaluate the claim

Report primary and guardrail metrics, sample size, missingness, error distribution, and meaningful slices such as starters/bench, low/high minutes, recent trades, or injury uncertainty. Use paired comparisons and a resampling or uncertainty method that respects dependence. Do not treat repeated player-game snapshots as independent observations.

For probabilities, inspect reliability curves with bin counts and uncertainty; proper scores alone do not isolate calibration. For intervals, report nominal and empirical coverage with width and slice behavior. For decisions, assess utility under realistic eligibility, constraints, and information timing.

Run focused ablations and stress tests if they resolve the question. Explain whether observed gains are robust, uncertain, localized, or invalidated. Avoid causal language for predictive feature associations or observational before/after results.

## Deliver and gate

Return a compact model/experiment record with target, data lineage, splits, baseline, search history, metrics and uncertainty, failure slices, decision, and reproduction details. Link artifacts when available. State which work was executed and what remains proposed.

Block promotion claims on leakage, identity ambiguity, invalid target definitions, reused final evaluation, selective exclusions, or a material unexplained guardrail regression. An uncertain gain can support further testing; it cannot support a claim of established superiority. Do not deploy a model unless the task authorizes that action.
