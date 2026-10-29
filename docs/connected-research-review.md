# Connected player research

This change keeps the odds grid and the user's slip as the starting and return
points for player research. It does not change the probability model, automatic
selection policy, scientific cohorts, feeds, settlement or payout calculations.

## User journey

- Main navigation is Odds, My Slip and Results. Find a player uses the selected
  matchup's roster; it never defaults to a saved player from another game.
- Opening a slip leg preserves its player, game, book, stat and exact milestone.
  Opening a grid player shows that stat's actual offered milestones as chips.
- The research view presents the price's observation age, recent chart, game log
  and minutes. Current and prior seasons remain separate. Historical frequencies
  are explicitly distinguished from the existing model's estimate.
- On desktop, research is a panel beside the visible grid. On mobile it fills
  the viewport with a persistent return control. Browser Back/Forward and Escape
  restore the originating view, keyboard focus, grid position and existing slip.
- Compare replacement keeps the original slip leg fixed while the user chooses
  another player's stat and milestone. Both players' logs and availability remain
  available. The explicit Replace action changes exactly one slot; Add is also
  explicit. Neither action chooses a candidate automatically.
- Before changing the slip, its owning controller checks the current observed
  board, matched roster identity, price, availability, game phase, existing
  selections and whether the research session is still open. Rejected actions
  leave the draft unchanged. A changed selection clears the prior ticket quote.
- Repeated verified players get a shared playing-time/availability exposure note.
  Advanced reports remain available through Settings. Heatmaps and timing are
  optional within research. Stat controls remain chips.

## Validation

Run on Black-Box, with synthetic browser responses and disposable local test
directories; no live provider is contacted by the browser fixture.

```sh
node tests/connected-research.browser.cjs
node --test tests/test_connected_research.mjs
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B tools/courtside_release.py test
node tools/frontend/build.cjs --check
.venv/bin/python -B tools/repository_guard.py
```

The browser fixture uses installed Playwright (or `COURTSIDE_PLAYWRIGHT`) and an
installed Chromium (`COURTSIDE_CHROMIUM` can override the Black-Box path), plus
Playwright WebKit. It covers Chromium at 375×812 and 1440×900, WebKit at 375×812,
additional 320px/landscape/tablet sizes, light mode, explicit replacement, price
changes, expiry, closed-session cancellation, failed loads and browser navigation.
The test runs against the real page/controller files with synthetic API data.
Its output goes to `/tmp/courtside-connected-research` unless
`COURTSIDE_BROWSER_OUTPUT` is supplied. These are not live player forecasts.

`connected-research-source-hashes.json` records this exact delta against
`a91445d67560221a1ae255db167a787a91999b7f`, including reversible projections for
historical audits. Existing protection manifests are not rewritten. All 18
registered frozen files and 19 model/feed/selection/accounting authorities retain
their previous hashes. The current influence map records the changed UI readers. Gitleaks matched the
baseline Git commit ID as a Sourcegraph token; it was verified against Git. Only
that exact commit/file/rule/line fingerprint is excepted, following the existing
repository policy. No scan rule or file is broadly excluded.

## Operating boundary

Development, browser checks and regression computation: Black-Box. Production
deployment: not performed by this implementation task. No database migration or
service restart. hoxbox release/source identity, owned scheduler lease and wager
settlement were checked read-only; production remained healthy. No other research
worktree, frozen registration, receipt or live model was edited. No policy
deviation was required.

Browser evidence validates the interface and action boundaries, not predictive
quality or real-feed coverage. Existing calibration and same-game dependence
limitations remain visible. A production release and live smoke check are separate
steps requiring deployment authorization.
