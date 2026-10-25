# Pregame intelligence: sources, freshness and role methodology

Developed and tested on Black-Box. hoxbox is the production runtime; historical research, fitting and full tests do not run there.

## Authorized public sources

| Source | Use and verification | Limits |
| --- | --- | --- |
| [Official NBA injury reports](https://official.nba.com/nba-injury-report-2026-27-season/) and its linked `ak-static.cms.nba.com/referee/injury/` PDFs | Primary game-specific participation designations, explicit NBA report timestamp, game date, matchup and team. A captured report produced 102 status rows across seven pages. | The landing page returns 403 to the app HTTP client. Do not evade it. One directly published PDF URL is attempted per quarter-hour interval, allowing two minutes for publication. Failed/404/403 fetches are recorded; no URL enumeration or credential bypass. |
| [NBA daily lineup feed](https://stats.nba.com/js/data/leaders/00_daily_lineups_20261024.json) | Public NBA IDs, team IDs, per-game state, explicit Confirmed versus Projected/Expected. Eight games retrieved in the source audit. | Only observed pre-tip while both the source and authoritative schedule say pregame. Naive provider timestamps have unspecified timezone; preserve raw text, use actual retrieval time as the chronological bound. Never convert final-box-score starters into pregame announcements. Unrecognized status stays Unknown. |
| NBA Stats `CommonTeamRoster`, through the existing `nba_api` integration | Fresh exact NBA player/team membership; verified aliases only; no ESPN-ID-to-NBA-ID substitution. Existing per-team caches/locks are reused. | Roster freshness <=60 minutes and no stale/schedule warning. Names must match uniquely within the verified team, or use an existing verified NBA alias. Recently signed/unresolved players remain Unknown. |
| [ESPN public injury cross-check](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries) | Secondary explicitly named status with its actual item publication time. Seventy recognized entries in the audit. | Public but undocumented API; no availability SLA. Old items are not fresh merely because downloaded again. Day-To-Day is not coerced into Questionable. A secondary report alone cannot establish confirmed game-specific exclusion. |
| NBA Stats `PlayerGameLog`, existing completed-game cache | Earlier appearances and minutes only. No additional per-player history requests. | Same-date and future rows, DNP/missing/invalid minutes excluded; missing history yields warnings, not invented projections. |
| [NBA league schedule](https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json), with existing NBA `ScoreboardV3` fallback | Previous completed team game date and rest. The league endpoint returned 403; a previous-day scoreboard returned 12 completed games. | At most one schedule attempt per six hours plus one bounded fallback. A failed source remains unknown, not a fabricated back-to-back. No bypass. |

No odds endpoints are used for intelligence. FanLine Wire, MoviOdds and The Odds API do not supply an authorized confirmed lineup/injury capability in Courtside's configured contracts. Their markets remain pricing/identity observations, never proof a player is available. Commercial [SportsDataIO](https://sportsdata.io/developers/workflow-guide/nba) and [Sportradar](https://developer.sportradar.com/basketball/v5/reference/nba-injuries) document injury/lineup feeds, but no new paid subscription or credentials were introduced.

The public source probe and captured PDF/text/JSON are separate research artifacts in this directory. They are not synthetic observations written to production.

## Freshness and classification

The existing scheduler requests one nonblocking, single-flight refresh; it never starts a second scheduler or alters the frozen research pool. Refresh is no more often than every five minutes within two hours of tip and every fifteen minutes earlier. Books/categories share the same snapshot. The general market and private read endpoint join that cadence; no per-cell request. A report PDF is fetched/parsed once for its publication URL. Existing roster caches and past minutes are reused. Failures preserve previous source rows with original timestamps.

A usable availability record requires publication and retrieval times <=now and strictly before tip, official schedule status 1, publication age <=60 minutes and retrieval age <=20 minutes. Official records must match the exact Eastern game date and away@home pair. Membership must be uniquely identified in the current team roster (<=60 minutes old). The exclusion deadline is the earliest publication expiry, retrieval expiry and tipoff, and is rechecked before generation/copying. Browser warning refresh is every 30 seconds while visible; transient source outages never relabel evidence fresh.

States: Out, Doubtful, Questionable, Probable, Available, Unknown. Missing, ambiguous, stale, future-dated, post-tip or unavailable reports cannot establish current availability. Absence from a report is Unknown. A newer complete report that omits a prior entry supplies no current official designation; omission never means Available. A separately current secondary report remains explicitly attributed as a cross-check. The latest official snapshot replaces prior rows; transient retrieval failure retains older evidence only until its original expiry.

Only fresh **official game-specific Out**, with verified identity/team, excludes actionable recommendations. Doubtful is a concern, not confirmed absence. Other existing probability, price, support and compatibility eligibility rules retain their prior behavior. Concurrent differing current reports expose a conflict; a reliable official Out remains blocking while current. Same-source newer reports supersede earlier ones through immutable source snapshots. All valid offered markets stay visible and manually selectable, including Out players. No wagers or slip changes are automated.

Lineups require explicit Confirmed and observation before tip; Projected/Expected remain projections. Missing or unrecognized lineup rows do not prove bench status. Lineup, availability and role are distinct: confirmed starter is not automatically relabeled Available. Complete five-player pre-tip announcements are compared across snapshots; changed players receive an explicit lineup-change warning. Partial or final-game feeds cannot establish that change; there is no invented historical lineup or injury reconstruction.

Snapshots are immutable hash-named JSON under `data/pregame-intelligence/`, with an atomic latest pointer. Ticket context contains snapshot ID, retrieval and assessment timestamps and whether evidence was current. Existing immutable forecasts and model hashes are not rewritten. The supplemental JSON archive is separate from the existing ten-database backup inventory; ticket/analysis context stored in existing application records follows their regular backup coverage. Do not rely on the supplemental archive alone for disaster recovery.

## Descriptive role uncertainty

The existing production `role_context` is read without modification. Earlier game logs supply previous/current-season minutes, last five/ten earlier appearances, population SD, observed nearest-rank 10th/90th quantiles, last-five minus prior-five shifts, current-team appearances, known team changes and previous completed team game rest. No current-game minutes, final starting lineup or historical injury inference enters a feature.

Warnings are descriptive heuristics: fewer than five earlier minutes samples; current-team appearances <5; existing team/role-change indicators; last-ten minutes CV >=0.25; or absolute last-five/prior-five difference >=5 minutes. A verified previous-day completed team game produces a back-to-back warning. Missing/stale history or schedule is explicit. Small samples do not imply injury or a guaranteed role increase. The 10-90% range is an observed distribution, not a prediction/confidence interval.

No linear minutes-to-stat assumption, probability adjustment, training or expected-minutes model activation occurs. Role flags do not impose extra eligibility filters. The Bayesian model, experimental minutes weights, frozen shadow models/policy, historical backtests and settlement calculations stay unchanged.

## Reproduction and tests

Run from the canonical repository on Black-Box:

```sh
.venv/bin/python -m unittest discover -s tests -p test_pregame_intelligence.py
node --test tests/test_pregame_intelligence.mjs
.venv/bin/python tools/courtside_release.py test
.venv/bin/python reports/pregame-intelligence/verify_backtest.py
.venv/bin/python reports/pregame-intelligence/fixture_server.py
node reports/pregame-intelligence/browser.cjs
```

The browser fixture binds localhost:8767 and uses temporary databases/synthetic markets; stop it afterward. It has no provider calls or authoritative collector. The full suite runs in the existing disposable copy workflow. The historical replay uses a temporary source tree and compares original settings, code hashes, development, holdout, model selection and paired comparisons exactly; it does not overwrite prior reports. Poppler `pdftotext` already exists on hoxbox; use the bundled Poppler path locally or an explicit `PublicSources(reader=...)`. Missing reader produces Unknown/source-error behavior, not a fabricated report.
