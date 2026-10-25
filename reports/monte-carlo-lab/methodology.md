# Statistical methodology and limits

Historical empirical marginals are a transparent alternative to inventing a
parametric tail. Complete earlier appearances receive the unchanged production
season/role weighting: current observations one each, previous-season weight at
most 20 or five after the existing role flag. The simulation does not duplicate
Bayesian Bernoulli pseudo-observations as fictitious stat lines. Its distribution
and same-cutoff Bayesian reference consequently differ, especially in tails.

We evaluated Poisson and moment-matched negative-binomial count references with
chronological CRPS and overdispersion diagnostics. NB falls back to Poisson when
variance is no greater than mean; neither is automatically a basketball model.
The interactive version retains empirical component support: no invented
extreme historical stat lines or extrapolated count tails. Draws are synthetic
possibilities and are never presented as observed player performance.

Development residuals are randomized ranks computed using strictly earlier
weighted distributions. Shared historical game IDs estimate pooled within-player,
same-team and opposing-team covariance. Reuse `joint_models.project_psd` to form
positive-semidefinite game/team/player components, normalize total marginal
variance to one, select .25/.5/1 shrinkage on later development games, then refit
2024–25 only. Browser draws sum independent Gaussian component factors before
mapping uniforms to the player's weighted empirical marginal. Same-player stat
correlation, shared minutes exposure, team conditions and opposing-team game
conditions are modelled rather than multiplying all hit rates.

PTS = NON3 + 3×FG3M. Count components are nonnegative observed integers. Minutes
remain inside observed support, including overtime. PRA/PR/PA/RA are exact sums.
This does NOT simulate a complete physical game: lineup minutes do not sum to 240,
team scoring/assist accounting is not conserved, no possessions or injury/DNP
process is fitted, and pooled game conditions are not measured pace. PSD
projection and shrinkage can erase negative inter-player relationships. A
league-pooled exposure correlation is not a player-specific rotation forecast.

Evaluation: 2023–24 history; 2024–25 split Jan 15 for development/selection; refit
all 2024–25; retrospective 2025–26 evaluation (already inspected in earlier
research). The protocol fixes sample/threshold/ticket choices before labels.
Missing outcomes are ungradable. Eligibility uses only prior known team/minutes,
not final appearances. Conditioning evaluation on available final outcomes limits
transport to live SGPs. The 2026–27 prospective period is not trained or graded.

Individual proper scores and 70–90% baseline range are paired on identical rows.
The full shared-player/game/date overlap graph is reported. It connects this
sample to one component, so dependence-complete intervals are withheld. The
retained two-week calendar intervals are exploratory temporal sensitivities,
not independent repeated-player evidence. Complete-ticket sample is especially
small and cannot establish improved joint accuracy. No multiple-comparison or
model-selection uncertainty correction is claimed.

Monte Carlo Wilson intervals quantify simulation sampling error ONLY, conditional
on fixed history and fitted parameters. Empirical central ranges describe outcome
spread, not parameter confidence. More draws do not fix model/availability error.
Joint failures and their difference from simulated independent miss products are
model diagnostics, not causal explanations or sportsbook pricing rules.

Primary methodological references:
- Dunn & Smyth, randomized quantile residuals: https://gksmyth.github.io/smyth/pubs/residual.html
- Negative-binomial parameterization: https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.nbinom.html
The implementation uses existing NumPy plus standard-library probability formulas;
no SciPy dependency or production numerical-library upgrade was introduced.
