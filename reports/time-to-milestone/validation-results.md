## What the evidence says

There is no consistent improvement sufficient to change production predictions.
A chronological development grid selected timing loss lambda=0 for PTS and FG3M.
REB selected lambda=1 but was worse than the unchanged Bayesian baseline in the
main evaluation: Brier 0.09183 vs 0.08482, paired difference +0.00702 with a
95% game-date grouped interval [0.00298, 0.01129]. Its 70–90% baseline-probability
band was also worse. The positive/negative results do not replicate consistently
in the already-inspected 2025–26 secondary period.

The fixed exploratory ablation separates timing-history features from ordinary
calibration and earlier-minute covariates. It shows no main-period PTS benefit,
worse REB results, and uncertain FG3M results. Its PTS secondary improvement is
retrospective, post-inspection evidence and not prospective validation. AST retained
49 rather than the required 50 independently supported training games after identity/
event-quality filtering. It was deferred despite thousands of threshold rows;
correlated rows do not replace game-level evidence.

Timing can still describe how outcomes happened. The recorded Tre Jones 10+ PTS
contract in CHI @ MIL on October 23 reached its final-confirmed milestone at
Q4 0:04.6, elapsed 47.9233 game-clock minutes, with final margin +1. This remains
a successful final milestone. It is not declared mispriced or a bad decision.
Three recorded tickets completed all NBA milestones; thirty did not. These are
descriptive NBA outcomes, not bookmaker cash confirmations or independent model
validation observations.


Machine-readable calibration, paired intervals and probability-band results are in run-v3/results.json. The fixed feature ablation is ablation-v1/results.json. No new untouched evaluation period was available.
