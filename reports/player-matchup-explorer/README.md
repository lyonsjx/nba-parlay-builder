# NBA Player Matchup Explorer

Built/tested on Black-Box; lightweight private research view on hoxbox. Production
Bayesian calculations, optimizer objectives, forecasts and all wager data are
unchanged. No experimental model is loaded, fitted or activated.

## Architecture

`player_explorer.py` validates cached NBA player identities, two season histories,
retained schedules and timestamped current rosters. `player_explorer_http.py`
exposes private GET `/api/player-explorer?players=id[,id]&game=id&book=...`.
It snapshots only existing exact-game/book market rows under the existing job
lock. It does not start a feed, record a forecast, write a database or take
collector ownership. One or two players are supported; retained schedule lookups
are bounded to 40 files, outside-matchup roster lookups to 30 files, input JSON
sizes to 1.5 MB, and the static context artifact to 3 MB.

The native browser module renders compact player summaries, SVG stat/minutes
charts, per-game tables, venue/H2H splits and sportsbook milestone evidence. It
reuses the existing identity presentation assets and credits. The two-player
layout remains side-by-side on 375×812, with local table scrolling. Search filters
both player pickers; outside-game comparisons retain their own verified cached
team or explicitly unknown team and do not inherit a false opponent.

Existing `data-research`/`data-profile` entry buttons open the explorer through a
presentation-only capture listener. Parlay Lab, Advisor and wager history use
explicit exact-leg links. Game, book, statistic and the originating return URL are
retained. This changes research navigation only; it never changes a leg or wager.
The old full Player Research page remains available from its original navigation.

## History definitions

- Verified NBA source, matching player ID and season, non-future retrieval time.
- Unique NBA game ID, W/L result, positive minutes, valid nonnegative counts and
  consistent threes/points. DNP, incomplete, game-day and future rows are excluded.
- Histories stop strictly before the selected slate date. They are descriptive
  retrospective views, never reconstructed original pregame forecasts.
- Conflicting duplicate game rows are excluded. Exact duplicates count once.
  A game shared across season files is retained in current only.
- Last 5/10/20 use the most recent appearances across the two displayed seasons.
  Home/away filtering precedes the window. Current/previous season stay separate.
- Each window is computed independently. Overlapping windows are never pooled.
- Mean, median and sample standard deviation (n−1); SD is unknown for n=1.
- X+ hit means `stat >= X`, including equality. Empty samples have null means and
  null hit rates, not zero. Hit rate is conditional on recorded positive-minute
  appearances and is not a participation forecast or production probability.

The top season averages remain explicitly labelled current season. A research
threshold may be changed freely; it is not an offered contract unless present in
the observed market table. No missing odds or Bayesian estimates are synthesized.

## Roles, minutes and opponent context

Descriptive minutes reuse the existing `role_summary` and its production role
context flags. Current roster team is independent of old game team labels.
Missing/duplicate/stale team assignments remain unknown. Existing pregame
availability/rotation annotations are read without requesting a refresh. Statistical
minutes changes remain separate from verified injury or coaching information.
Current team-dependent flags are unavailable when team identity is unverified.

`build_context.py` runs on Black-Box and reuses the audited
`contextual_data.team_games` reconstruction, unchanged, on existing complete NBA
archives. The shipped artifact contains 4,920 paired team games over 2024–25 and
2025–26. Raw inputs, hashes and reconstruction checks are recorded in
`context-build.json`. This is descriptive aggregation, not model training.

The possession proxy is `FGA + .44*FTA - OREB + TOV`, averaged across teams. Pace
normalizes it to 48 minutes, defence is opponent points per 100 proxy possessions,
and allowed categories normalize opponent player totals to 48 minutes, including
overtime adjustment. Rebounds omit credited team rebounds. These are the existing
research proxies, not official possessions or opportunity/tracking data.

Opponent rows must precede the selected slate date and are deduplicated. The most
recent available season is shown as last 20 and full season with n/through-date.
Current 2026–27 team metrics are not available in this historical artifact and are
explicitly labelled unavailable; 2025–26 never masquerades as current data.
Head-to-head is a separate two-season descriptive sample, with a small-sample
warning below 10 appearances. It does not establish predictive advantage.

Published matchup and expected-minutes research conclusions are reused from the
existing audited Insights evidence, including metric-specific evidence labels,
minutes MAE/RMSE, inspected holdout warning, positive-minute conditioning and
source hashes. Neither model produces new live estimates here. The existing
Bayesian recommendation object is copied verbatim only for a matching contract,
identity, exact game/book, model version and pregame cutoff. Missing support stays
unavailable. No new probability adjustment, forecast or model registry entry exists.

## Freshness and requests

The core GET reads caches only. Browser profile/selection changes request it; a
visible page also refreshes saved observations every 60s. Hidden pages pause.
Responses use selection-generation checks and aborts, preventing stale book/player
responses from replacing a newer selection. Disclosures survive re-rendering.

Prices retain current/saved/in-play/unavailable/invalid/identity-review states,
15-minute existing freshness and source timestamps. A pre-tipoff quote is never
presented as a new live quote after tipoff; ended-game prices are references.
Client age checks also demote stale data. Individual prices are not exact SGP quotes.
No withdrawn market is revived and no missing offer is reconstructed from archives.

Missing season caches may be warmed once per player/season/page through the
existing `/api/analyze` NBA-history integration, serially, using its shared cache,
upstream lock/retry controls and 25s browser timeout. No new provider adapter or
paid sportsbook request is made. Failed history warming leaves cached details
visible; valid empty histories are not repeatedly fetched. No background warmer,
research scheduler or model job is introduced.

## Reproduction and tests

On Black-Box with existing named research archives:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python reports/player-matchup-explorer/build_context.py
PYTHONPATH=tests:. .venv/bin/python -m unittest test_player_explorer
node --test tests/test_player_explorer.mjs
node reports/player-matchup-explorer/browser-check.cjs
.venv/bin/python tools/courtside_release.py test
```

Full regression runs in isolated sources/databases with credentials removed.
Browser fixtures test all windows, equality hit rates, venue filters, two profiles,
stat tabs, chart taps, source labels, book races, search, context/return links and
375×812 Chromium/WebKit plus desktop. Screenshots labelled synthetic are not real
player observations. QA uses headless browsers and changes no monitor settings.
Scoped source reversals prove the Parlay Lab/Advisor/history/market navigation
changes leave their original calculation/selection code intact. Existing protection
manifests and frozen artifacts are preserved. Production probes remain read-only.
See `test-results.json`, `browser-results.json`, `benchmarks.json` and
`deployment-verification.json` for executed evidence; deployment is guarded by the
existing idle-window/backup policy. No database migration is required.
