# Reproducibility

Run on Black-Box in the existing venv; no providers or production credentials.

```
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python reports/monte-carlo-lab/run_research.py
PYTHONPATH=tests:. .venv/bin/python -m unittest test_game_lab
node --test tests/test_game_lab.mjs
node reports/monte-carlo-lab/benchmark.mjs
node reports/monte-carlo-lab/browser-qa.cjs
.venv/bin/python tools/courtside_release.py test
```

The trainer requires all three local archived league logs and refuses to fetch a
missing dataset. Hashes, date boundaries, source hashes, seed and selected
shrinkage are recorded. Only `web/game-lab-model-v1.json` and the accompanying
research validation summary are exported; no existing models are overwritten.
Rerunning offline research rewrites this new development artifact deterministically;
keep the released source/model hash when reproducing a deployed result. It does
not register or promote anything. Full regression is source-bound and isolated.

`game_lab_research.simulate(model, players, n=50000, seed=...)` permits optional
larger offline experiments on Black-Box. The interactive worker refuses anything
above 10,000 and never starts a server computation. Python and JavaScript use
different deterministic RNG algorithms; do not expect bit-identical draws across
engines. Each engine is reproducible, and marginal/distribution/logical checks are
shared. The released browser worker is tested separately on real historical input.

The archived forecast coverage audit used a verified read-only off-host SQLite
snapshot (generation recorded in archived-forecast-audit.json), checked its hash,
and sampled 300 forecasts. It reads no current-period outcome labels. Archived
Bernoulli parameters reproduce the unchanged Bayesian estimates; missing full
historical count vectors prevent exact-vintage simulation replay. This limitation
is not filled using later box scores. Historical fixture QA is explicitly a
walk-forward reconstruction, not a durably captured historical recommendation.

Browser tests are headless Chromium and WebKit 375×812 plus desktop Chromium.
They serve a static real historical fixture, block non-GET requests, and never
start a collector. No OS display/monitor settings are changed. Deployment QA runs
from Black-Box against private hoxbox routes, with no wager actions. Bounded cache
read and generation benchmarks are recorded separately from numerical research.
