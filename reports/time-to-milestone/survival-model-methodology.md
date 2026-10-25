## Models and chronology

`run.py` joins frozen historical Bayesian predictions by exact game/player/category/
threshold, verifies the original contextual dataset logical hashes, checks that
contextThrough < prediction date, and verifies frozen models and raw NBA archives
before and after execution. Changed historical outcome vintages are excluded from
paired comparisons, not used to rewrite original backtests.

New covariates use only completed **earlier dates**: earlier TTM appearances, hit/
halftime/late rates, hit-conditional median timing, earlier mean/SD minutes, recent
minutes change and earlier current-season sample count. Missing timing history has
an explicit flag. No actual target-game minutes, final OT duration, future lineup
or inferred injury status enters the predictor. The model is conditional on verified
appearance, not an availability or DNP prediction system.

The constrained regularized model has a final-hit head with the frozen Bayesian
logit as an offset and an eight-bin conditional completion distribution. F(t) is
final-hit probability × cumulative softmax bin mass, enforcing nondecreasing curves
and F(t) ≤ final-hit probability. The equivalent discrete hazard is each bin mass
divided by the remaining probability mass; residual terminal-miss mass is preserved.
Bins end at the seven fixed checkpoints plus a final OT-hit bin. Unknown future OT
duration is never used to define pregame features.

The proper research objective is final Bernoulli log loss plus lambda times mean
Bernoulli log loss across the fixed checkpoint outcomes, with L2 regularization.
The final label for an early and late hit is identical. Lambda is selected only
on chronological development from {0,.1,.5,1}; lambda=0 is the binary-only ablation.
The reported timing Brier is checkpoint-averaged, not a claimed continuous-time
integrated score. Empirical checkpoint baselines and Bayesian × pooled conditional
timing baselines are also evaluated. Existing minutes/contextual/dependency models
are audited, not activated or retrained; their incompatible historical fit periods
are not silently treated as comparable prospective predictions.

Final Brier, log loss, calibration, fixed baseline 70–90% ranges, timing Brier and
paired uncertainty use identical supported cohorts. Bootstrap resamples complete
NBA game dates, preserving every overlapping player/threshold/checkpoint in a date.
There are 30 main and 20 secondary evaluation date clusters. Serial dependence
between player appearances across dates and selection uncertainty remain limits.
No actual-price profitability, causal minutes effect or new optimization policy
is inferred. A separate post-inspection fixed ablation is explicitly exploratory.

