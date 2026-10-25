# Live SGP Tracker

Developed and tested on Black-Box. Lightweight production observer and private
read-only interface on hoxbox. No probability, optimizer, forecast, cash-accounting
or existing settlement code changes. Deployment evidence is captured separately.

## Architecture and sources

`live_tracker.py` reads actual, unarchived recorded wagers with `BetStore.list`.
Research and hypothetical tickets are excluded. Stable NBA game/player IDs and
cached NBA schedule/roster assignments identify the event and player. Team/name
conflicts and missing identities are never guessed. Rosters must be timestamped,
NBA-sourced, season-matched and no more than 48 hours old. Schedule game IDs,
team identities and source times are checked. The tracker never fetches NBA
rosters/history itself or takes the research collector's upstream lock.

Live statistics reuse the existing `LiveStats` ESPN public box-score fallback,
previously authorized by the user after NBA live endpoints were unavailable.
No new sportsbook endpoint, credential, paid feed, scraping or access bypass is
introduced. ESPN IDs are never substituted for NBA IDs: its unique exact
normalized-name/team match is resolved against the verified NBA roster. This is
an unofficial live source and can lag or disagree with sportsbook displays.
The official NBA Stats final cache, populated by the existing `BetChecker`,
remains the final statistical authority. Bookmaker cash settlement stays separate.

`live_tracker_http.py` exposes `/api/live-tracker` only for allowed private hosts.
GET reads an in-memory projection, never contacts providers, writes a wager,
forces settlement or runs inference. `server.py` starts/stops one daemon observer
with the existing server. Multiple tickets and open pages share per-game locks,
provider cache, scoreboards, retries and progress. There is no second collector.

## Polling and resources

One observer pass every ~30 seconds; at most two concurrent games and 16 active
games per pass, independent of ticket count. Existing provider requests time out
at eight seconds each. Active game refresh: 30s minimum; pregame: 120s; final or
interrupted: 300s. Failures back off 30, 60, 120, 240, 300s. The shared existing
feed can supply a cached successful snapshot; stale snapshots cannot create hits.
A scoreboard is shared for 60s. No manual force-refresh control is necessary.
Real latency includes request time, scan order and upstream publication delay.

Live requests begin 30 minutes before a recorded tipoff and stop after 72 hours
without a verified rescheduled start. Cached updated NBA schedules can identify a
reschedule without altering the original wager. Older games still read final
NBA caches, with no live provider requests. Unresolved postponed/suspended games
stay unresolved; no timeout is interpreted as a loss. The browser reads the
projection every 15s while visible, uses a 10s request timeout, pauses while hidden
and retries after network recovery. It does not query box scores directly.

Derived state uses **only `live-tracker:v1:*` keys** in the existing, backed-up
`postgame_diagnostics.sqlite3.pg_meta`. No schema migration or new authoritative
DB is introduced. A successful provider vintage is stored at most once per
minimum poll interval; reads and failed attempts do not rewrite snapshots.
A 0.5s database timeout protects other writers; failure is exposed and retried.
The journal, event log, final grading records, financial confirmations, immutable
forecasts and frozen models are not modified.

## Status logic

- **Hit:** a reliable current total reaches X+. Live hits remain provisional and
  may be retracted after corrections or when freshness cannot be established.
- **In progress:** active game, reliable total, below target. Overtime is active.
- **Final miss:** the existing official NBA final grader confirms participation
  and a final total below target. An ESPN-only final miss stays under review.
- **Unavailable:** missing, delayed, failed or stale live totals; pregame and
  interrupted play are explained. Missing values remain null, never invented zero.
- **Under review:** identity conflict, unsupported stat, unverified participation,
  final-source discrepancy or incomplete official grade.

All required legs must be finally graded before the tracker describes an NBA
final ticket result. All live hits merely say “awaiting NBA final”. Neither state
confirms bookmaker settlement or payout. Confirmed user-entered bookmaker metadata
is displayed separately through the existing financial reconciliation function.
Unsupported recorded categories remain visible and flagged; PTS, REB, AST and
FG3M are supported. Existing multi-game records are displayed faithfully rather
than silently rewritten as SGPs.

## Final reconciliation and audit history

The last in-game snapshot and the first final observation are retained, with
source/time and tracked player totals. Later decreases and final-source changes
append statistic revision records. The first final is not overwritten. A change
between the last live poll and official final may reflect elapsed unobserved play;
it is labelled **final reconciliation**, not falsely asserted to be a scoring
correction. No historical live vintages are manufactured for existing old wagers.
Missing evidence of a correction remains unknown. Final cache reads never kick,
replace or delay the existing settlement checker. No sportsbook outcome is inferred.

## Reproduce and test

On Black-Box, without production credentials or an authoritative local scheduler:

```sh
PYTHONPATH=tests:. .venv/bin/python -m unittest test_live_tracker test_live_stats
node --test tests/test_live_tracker.mjs
node reports/live-sgp-tracker/browser-check.cjs
PYTHONPATH=tests:. .venv/bin/python reports/live-sgp-tracker/benchmark.py
.venv/bin/python tools/courtside_release.py test
```

The browser script uses a synthetic fixture, 375×812 Chromium and WebKit and
1440×1000 Chromium. Screenshots are illustrative tests, not real wagers or live
observations. It checks expansion persistence, progress, scores/clock, overtime,
corrections, final grading, network failure, retained cash distinction and overflow.
External image requests are blocked in fixtures, exercising neutral logo fallbacks.
No physical display, monitor resolution or user browser window is changed.

See `test-results.json`, `browser-results.json`, `benchmarks.json` and
`deployment-verification.json` for executed results. Production verification uses
read-only routes and exact source hashes, journal/event fingerprints, protected
artifact hashes and scheduler/settlement health. Actual in-game feed verification
requires an NBA game in progress; synthetic coverage must not be represented as
an observed live production result.
