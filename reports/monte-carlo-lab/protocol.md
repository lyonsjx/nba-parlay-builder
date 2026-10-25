# Predeclared Game Lab research protocol

Extension of joint_models.py's learned PSD game/team/player copula to five
components: MIN, non-three-point points, REB, AST, FG3M. PTS = non-three points +
3*FG3M; marginal distributions resample observed counts using the existing
20-game/changed-role five-game season weighting. No linear minutes scaling.

2023–24 supplies prior history. Fit on 2024–25 through Jan 15; select shrinkage
from .25/.5/1 using equal-category milestone Brier plus six-leg joint Brier on
later 2024–25 games. Refit on all 2024–25 only. Evaluate on 2025–26, which has
already been inspected in prior research and is not an untouched holdout.
2026–27 prospective records remain reserved; no training/promotion/pilot edits.

Use deterministic fixture sampling independent of final performance: one in every
20 scheduled games, players with >=10 earlier complete appearances and historical
weighted minutes >=20, at most eight per fixture selected by earlier minutes.
Milestone per player/category is the fixed standard threshold whose unchanged
Bayesian estimate is closest to 80%, before reading that game's outcomes.
Joint ticket uses first six distinct player/category legs in fixed metric/player
order; no optimizer or outcome-based selection. Conditional on observed appearances;
missing outcomes excluded, never losses. This selection/availability conditioning
limits transport to offered SGP markets and does not establish profitability.

1,000 draws for development selection, 5,000 evaluation. Reuse joint_evaluation
proper scores, calibration and paired two-week date blocks. Report categories and
70–90% Bayesian probability cohort separately, joint frequency against product
of Bayesian estimates, count-distribution CRPS against Poisson/NB references,
minutes MAE/RMSE/central80% coverage, and support/physical violations.

Keep all exploratory results; no production feedback. MC Wilson intervals describe
sampling error only, not model uncertainty. Report distinct history/effective
support and role warnings. Historical forecast archives missing full exact-cutoff
input vintages are coverage-only comparisons, not reconstructed durable forecasts.
