# Player Milestone Heatmaps

Development, history analysis, tests and browser QA run on **Black-Box**. Only
completed browser assets and their integration links are deployed to hoxbox.
No probability model, optimizer, wager, settlement or frozen forecast changes.

## Architecture and data

The existing private Player Explorer API verifies NBA player IDs, retained game
and sportsbook context, NBA source timestamps, completed results and positive
minutes. This feature consumes those profiles; no new history/odds provider or
backend route is introduced. Missing seasons may use Explorer's existing bounded
history warm-up. No new odds requests or market scans are caused by a heatmap.

`web/milestone-heatmaps.mjs` reuses Explorer's window selection. A defensive client
filter excludes malformed/missing metrics, zero or unknown minutes, future or
selected-game dates and impossible points/threes totals. Unique appearances are
sorted by game date/ID; current and prior seasons stay separate and cross-file
duplicates count once. Recent windows can cross the season boundary, and venue
filtering precedes the last-N truncation. Every cell counts `stat >= target`, shows
actual hits/n and percentage, and uses unknown rather than 0% for n=0. No overlapping
windows are added together, averaged or treated as independent evidence.

Default descriptive grids are PTS 5–50 by 5, REB 2–20 by 2, AST 2–16 by 2 and FG3M
1–8. Observed book-specific targets expand those grids. A descriptive threshold
is not represented as an offered contract. Sample sizes reflect available verified
appearances, not a promise that N games exist. The selected matchup's date is the
research cutoff, including when inspecting an older completed game.

## Interface and integrations

Heatmaps live after the compact player identity panel in Player Explorer. The
existing stat tabs, player comparison and venue controls apply. The ▦ shortcuts
in Suggested Legs / prop markets, BetSlip Advisor and Parlay Lab preserve exact
NBA player ID, game, sportsbook, category and return context. Existing profile
research remains available.

Cells have numeric percentages, hit fractions and descriptive accessible labels;
five green intensities are supplementary. iPhone 12 mini defaults to the chosen
window plus milestone/market columns. An explicit all-windows option enables an
internally scrollable table with a pinned milestone column. Desktop shows all
five windows. No animation is required, and navigation respects reduced motion.

Observed current/in-play contracts require a valid price and the existing
freshness checks before receiving an Offered marker or market link. Saved,
withdrawn, invalid or unavailable prices are labelled separately and never treated
as live contracts. The optional comparison is the existing cached pregame Bayesian
estimate; observed minus model is a percentage-point difference, not a betting edge
or proof that observed frequency is the best prediction. Odds and model values are
not stored in the historical aggregation cache.

`web/market-focus.js` only opens/focuses the exact `data-point` contract in Builder.
It never clicks a price, adds a leg or changes the actual slip. It observes normal
board rendering for at most 40 seconds, disconnects when found, and reports an
unavailable contract if it cannot be found. No missing offer or price is invented.

## Performance and integrity

A bounded 12-entry LRU caches aggregates in memory and, where available,
sessionStorage. The key includes verified player ID, metric, threshold set,
venue, cutoff and actual historical records, so statistic corrections invalidate
results even when game IDs remain unchanged. Stored structures/counts are
validated before reuse; corrupt storage and quota failures fall back to computation.
Source timestamps and market freshness are independent of cached aggregates.

Source reversals pin every modified integration to its exact prior bytes. The
existing protected source manifests remain unchanged; a new scoped audit layers
on top. No DB schema migration, scheduler change or additional service is needed.

## Tests and reproduce

```sh
node --test tests/test_milestone_heatmaps.mjs
.venv/bin/python -m unittest discover -s tests -p test_milestone_heatmaps.py
node reports/milestone-heatmaps/browser-check.cjs
.venv/bin/python tools/courtside_release.py test
```

The browser script uses `example-profile.json` from a read-only existing Explorer
response (Tre Jones: 2 earlier current-season appearances, 65 previous-season
appearances at that selected matchup's cutoff). These are real cached statistics.
It serves isolated local GET fixtures; all non-GET requests are rejected. Separate
synthetic market-focus fixtures verify navigation without slip mutations. They
are not real sportsbook prices or wagers. Chromium and WebKit cover 375×812 and
desktop viewports, accessible labels, window/stat navigation, all-window mobile
scrolling, no page overflow, and no errors. External images may deliberately
use the existing neutral fallback during deterministic offline QA.

Generated `report.html`, `browser-results.json`, screenshots, benchmark and
source-bound regression attestation provide evidence. Deployment verification
records release identity, exact files, original wager/frozen-model preservation,
scheduler/settlement health and restart count. Static heatmaps can share the
already-authorized replay backend release, avoiding a second restart.
