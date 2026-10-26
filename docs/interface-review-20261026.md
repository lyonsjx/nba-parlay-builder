# Courtside interface review — 26 October 2026

The first whole-app review covers all 12 top-level pages and their shared navigation. Local changes are ready for review. This is not a production release or a claim that every possible data/state combination has been exercised.

## Outcome

- **PASS — tested UI behavior:** 48 layout checks at 375×812, 390×844, 768×1024 and 1440×900; no page-wide overflow, uncaught script errors or unlabelled visible form fields in those fixture states.
- **PASS — workflow families:** 88 browser checks across Chromium/Chrome and WebKit at 375 and 1440 pixels. These include 65–66 reachable disclosures per browser/width and all 11 linked secondary page targets. Repeated rows and controls are inventoried separately from representative workflow checks.
- **PASS — JavaScript:** 625 tests, zero failures or skips.
- **FAIL — full Python gate:** 1,151 tests run, 1,150 passed, one failed. The failure is the existing `test_github_setup_audit.GithubScopeTests.test_reviewed_scope_preserves_frozen_models_and_historical_manifests` check for `AGENTS.md`. The identical failure was reproduced against untouched HEAD in a disposable directory. Actual hash `e81fd2be70930f27da652303ffb66bbaf177dd73de5f6d577d0810fb0d9d2836`; historical expected hash `30b2f17a624d8b8362924ac6fab3608a6d0facebe539df6edb4f28d7ebab97a2`. No instruction file or historical audit manifest was rewritten to hide it.
- **PASS — exact UI scope:** the separate interface scope check verifies the recorded source hashes and reversals, rejects unrelated drift, and preserves all 18 frozen artifacts plus 535 baseline authority files. The two dedicated scope tests and 29 final source/audit checks pass against the final source.
- **UNVERIFIED — production and devices:** actual phones, assistive technology, production-only provider/job/correction timing, every data-dependent combination, and external NBA image availability. No wager, real quote, collection-control, model-promotion or deployment action was exercised.

## Changes

Stat selection stays visible as chips. Tonight has one selection mechanism, with duplicate market accordion headings removed. Game Lab, portfolio scenarios and per-leg Playground stat editors now use chips too; the original select values and change handlers remain the owning contracts. Chips support arrow keys, Home/End, selected state and disabled/locked state.

The earlier mobile work is retained: shared player comparison summaries, larger appearance inspection controls, readable evidence labels, and optional data checks above Tonight's market. Failure text distinguishes unavailable data from an update in progress.

Player search now describes its actual player-only scope, gives explicit no-match feedback and retains selected comparison players. Player-search and watchlist dialogs have accessible names. Shared navigation adds a skip link, outside-click/Escape menu dismissal and keyboard-focusable horizontally scrolling tables.

Shadow Validation and Backtest have section tabs with URL-persisted selection and keyboard navigation. Existing sections, IDs, data and event handlers are retained. Their historical numbers were not recomputed.

Pricing, Replay and Game Lab expose saved-data retry actions. Pricing preserves its last report on a refresh failure and hides otherwise empty result sections on initial failure. Replay retains the previous report on directory failure, clears it for a genuinely empty directory, and exposes a refresh action. Replay's ticket disclosure had intentionally disabled pointer events; it now opens and closes with a visible disclosure affordance.

## Page and control coverage

| Page / surface | Exercised states and controls | Boundary |
| --- | --- | --- |
| Tonight, Suggested Legs, Parlay Lab, Matchup, Availability | All five views; all 11 stat chips; filters/disclosures; readable price actions; local slip additions/removal | Two synthetic PTS offers; other stat chips include legitimate unavailable/empty states. Not every market has populated offers. |
| My Slip / journal | Cash/bonus selection, stake/boost, book-specific draft restoration, clear, mobile dismiss; journal opens and closes | Disposable browser storage and synthetic saved journal only; no wager save or settlement write |
| Player Explorer | Two-player overview, all five views, four stat chips, no-match search, appearance inspector | Synthetic player histories; all combinations of opponent/window/season not enumerated |
| Search / watchlist / settings | Named dialogs, no-match and active-player control, empty watchlist, theme, three densities, Escape and focus return | Watchlist creation from every legacy research filter combination not exercised |
| Live Tracker | Saved halftime progress, slate selection, ticket and source disclosures | Live provider polling, overtime/correction transitions and failure timing not exercised in the browser |
| Results | Saved diagnostics, result/kind/date filters, detail disclosure, portfolio panel and download | Synthetic diagnostics and journal; confirmed real settlement changes not exercised |
| Replay | Checkpoints, previous/next, slider, ticket disclosure, refresh, injected directory failure and recovery | One synthetic replay; every correction/coverage mode remains outside browser coverage |
| Insights / Model Health | Saved report refresh, cohort/window/rotation filters, evidence and advanced disclosures | Existing captured historical report shape; not a fresh production health assessment |
| Shadow Validation | All six report tabs, URL/reload, Home/End/arrows, disclosures, horizontal-table focus | Collection enable/disable/run deliberately not invoked; no new research collection |
| Pricing | Saved empty report, legacy disclosures, injected unavailable state, retry and restoration | Actual quote-entry/history/correction states not supplied by the empty fixture |
| Game Lab | Input failure/retry, two synthetic players, chip selection/keyboard, add/remove, pinned comparison, 1,000-outcome simulation | Small browser-worker simulation only; no training, promotion or large research run |
| Playground | Named dialog, empty scenario, additional synthetic offered-contract pool, chip replacement focus, lock/unlock/remove, Escape | Actual slip copy and sportsbook quote writes not invoked |
| Timing Research | Empty/unsupported timing state and method disclosures | Populated timing curves and archived event cohorts not supplied by this fixture |
| Backtest | Five section tabs, keyboard/URL persistence, tables, retained held-out evidence | Existing static results; no backtest run |
| Media Credits | Page, navigation, disclosures and local page targets | External assets were blocked; their fallback behavior is what was reviewed |

The full machine-readable [coverage record](../reports/interface-review-20261026/coverage.json) and [control inventory](../reports/interface-review-20261026/control-inventory.json) separate inventoried controls from exercised workflows. The Chromium inventory contains 48 page/size entries; it does not imply every button was clicked or every hidden state was visually inspected.

## Evidence and reproduction

Local evidence is retained in `reports/interface-review-20261026/` (an ignored reports directory, not committed):

- `coverage.json`, `control-inventory.json`, `interaction-results.json`, `dialog-results.json`.
- `javascript-tests-final.txt`, `python-tests-final.txt`, `head-audit-check.txt`, `final-source-checks.txt`.
- `tonight-mobile.png`, `players-desktop.png`, `game-lab-mobile.png`, `research-desktop.png`.
- `fixture.py`, `inventory.cjs`, `interactions.cjs`, `dialogs.cjs`.

The executed fixture and original artifacts are also in `/tmp/courtside-whole-app-20261026/`. Copied browser scripts accept `COURTSIDE_UI_BASE`, `COURTSIDE_UI_OUTPUT` and `PLAYWRIGHT_MODULE`. Start the fixture with `.venv/bin/python -B reports/interface-review-20261026/fixture.py`, then supply its printed localhost port to the browser scripts. The fixture requires the repository's existing local research-support report and imported fixture-server chain; it is not a newly portable standalone server. It blocks external requests, removes provider credentials, uses temporary databases, and imports no production server or scheduler. Browser time is fixed at 23 October 2026 to match the synthetic slate. The normal browser clock will not reproduce the same market state automatically.

Regression commands:

```sh
node --test tests/test_*.mjs
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python -B reports/mobile-market-redesign/run_python_tests.py
.venv/bin/python -B -m unittest discover -s tests -p test_interface_review_audit.py
```

The new [scope manifest](interface-review-source-hashes.json) records the exact cumulative presentation delta from `3d3adb73de9e10837a736c6a7349ca2a21b26227`, including the preceding comparison and Tonight fixes. The current influence-map pins were refreshed for changed source files. Historical protection records are unchanged; their tests reverse only this exact separately checked delta before applying the existing audit chain. `tests/ci-suite.json` includes the new portable scope tests.

## Operating-policy completion

Development and testing: Black-Box. Research execution: only the bounded disposable browser simulation on Black-Box; no model training or new historical research. Branch: `design/interface-usability`. Existing untracked `courtside-design-governance/` was preserved.

Before this implementation pass, `tools/courtside_release.py audit` completed its read-only production inspection; its result is `/tmp/courtside-intelligence-audit-20261026/pre-whole-app-release.json`. Installed release: `r-20261026t053925z-5b3d49a60302`, commit `5b3d49a60302c3628f7a5a15cc7b785ddeca4c07`, complete. Backend revision remains separately reported as `c37600288f767fc8e5f80f16aa7ffb61ce1c2744`. Relevant installed source audit showed no drift. No production code was changed.

Modified source: the 16 `web/` files in the scope manifest; the current influence map; CI inventory; exact-reversal audit helper/tests and UI regression tests; the new scope generator/manifest and this report. All actual source paths are listed in the scope manifest. No application backend, probability, accounting, optimizer, feed, scheduler or settlement source was modified.

Database migrations: none. Service restarts: none. Deployment, commits and pushes: none. Scheduler/settlement health: not reassessed as a release gate; no production job or scheduler was changed. Linux runtime tests: not run; changed application assets are browser-side, and no Mac runtime dependencies were copied. Policy deviations: none requiring a machine or production change.

Next action before release: resolve the reproduced historical `AGENTS.md` audit mismatch through a separately reviewed instruction-package audit, without weakening the policy or rewriting its historical record. Then complete fresh guarded release checks and production-specific smoke verification if deployment is explicitly authorized. The production-only and device states above remain unverified.
