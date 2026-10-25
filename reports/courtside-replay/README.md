# Courtside SGP Game Replay

Developed, researched, benchmarked and tested on **Black-Box**. hoxbox serves a
bounded, on-demand historical reader. This is event reconstruction, not a new
probability model or settlement system.

## Data audit

A completed, off-host-verified `daily-20261025T144425.925674Z` SQLite snapshot
contains 35 original records, 33 active wagers and 25 distinct games. The snapshot
passes SQLite integrity checks; its manifest hash is in `evidence/coverage.json`.
Existing Live Tracker storage contains 25 game keys, retaining first final,
last in-game and corrections; it is not a complete snapshot history. No existing
play-by-play cache was found. The recommendation-replay modules evaluate selection
policies and are unrelated to on-court event reconstruction.

The authorized `nba_api.stats.PlayByPlayV3` endpoint responds. Its live CDN
counterpart was unavailable in the development probe; deprecated V2 returned no
usable response. No proxy, authentication workaround or restriction bypass was
used. Schema references:
- https://github.com/swar/nba_api/blob/master/src/nba_api/stats/endpoints/playbyplayv3.py
- https://github.com/swar/nba_api/blob/master/docs/nba_api/stats/endpoints/responses/playbyplayv3.json
- https://github.com/swar/nba_api/blob/master/src/nba_api/stats/endpoints/boxscoretraditionalv3.py

An initial audit supports play-by-play for 31 of 33 active tickets. Two tickets
share MEM @ GSW, whose PBP final score (111–106) disagrees with the NBA traditional
box score (111–108); they retain final-only results unless independent period
boxes reconcile. Some individual histories are withheld for identity/statistic
mismatches. This is reported as incomplete evidence, not silently repaired.
`evidence/coverage.json` is the exact final coverage record.

## Architecture and methodology

`courtside_replay.py` reads the existing journal and NBA final caches. It never
calls the settlement checker or writes a wager. `leg_progress` and the underlying
`grade_leg` remain the sole milestone/final grading logic. The browser imports
Live Tracker's `ticketHTML` for the same progress rows, statuses and image assets.

NBA `actionId` orders actions; `actionNumber` is not a unique sequence (a steal
and turnover can share it). Duplicate identical action IDs collapse; conflicting
IDs, reversed clocks or missing period boundaries fail validation. Game clocks
come directly from source events. Points accumulate explicit made field goals and free throws; NBA description
point counters can already include a later same-clock and-one free throw and
therefore do not define scoring-event totals. Rebounds use explicit cumulative
player counters. Made threes count verified three-point field goals. Assists
use the NBA description's cumulative counter only after unique same-team alias
resolution against that game's NBA box identities. Team rebounds do not count
as player rebounds. Counter jumps, ambiguous assists, recorded identity conflicts
and final-total mismatches withhold that player/stat timeline. Decreases remain
visible as corrections. No live-observation timestamp is relabelled as a game event.

Every period must have start/end evidence, including OT. Final PBP score must
match the NBA full-game box score. All relevant player counters must reconcile.
The separately saved final NBA grading cache controls final results. A historical
achievement later removed is flagged, and the actual final grade stays separate.
This reconstructs the current NBA event revision; it cannot establish what users
saw in the original live broadcast or feed.

If PBP fails, cumulative `BoxScoreTraditionalV3` ranges use `RangeType=2` and elapsed
tenths of seconds: 7200 per regulation quarter plus 3000 per OT. Period parameters
alone were observed returning full-game totals and are not trusted. Each range
must match cumulative official summary quarter scores and reconcile to full-game
player totals. Missing player values remain unknown. Period checkpoints say
**by End Qn**, not an exact achievement clock. Failed fallbacks leave an honest
final-only view. Neither final-only nor source-conflicted legs get made-up hit times.

The original sportsbook, stake/free-bet face value, boost, exact quote (if saved),
price source and individual odds remain inspectable. NBA results, actual wagers,
research/hypothetical scope and user-confirmed sportsbook cash settlement are
labelled separately. No missing odds or cash return is reconstructed.

## Resource and storage policy

One background worker, at most four queued game fetches, 8-second provider timeouts,
2500 actions, 25 legs, 12 periods and a 4 MB raw response bound. Two ordinary NBA
Stats calls provide a full game; fallback costs one summary plus at most 12 period
calls. Tickets/tabs share a game. Successful history refresh is at most daily;
failed/unavailable history backs off six hours, durably across restarts. Browser
polls every three seconds only during an outstanding fetch and pauses when hidden.
No market provider quota is consumed. No new scheduled job or collector is added.

Raw vintages use SHA-256 keys in existing `postgame_diagnostics.sqlite3.pg_meta`:
`game-replay:v1:<game>:<hash>` plus a current pointer. Successful vintages are not
overwritten; failure metadata can update only the pointer. Existing backup coverage
includes this database. No schema migration or destructive repair is performed.

## Reproduce

From the repository on Black-Box:

```sh
.venv/bin/python -m unittest discover -s tests -p test_courtside_replay.py
node --test tests/test_courtside_replay.mjs
.venv/bin/python reports/courtside-replay/audit-coverage.py \
  --snapshot /path/to/completed/offhost/verified/generation \
  --out reports/courtside-replay/evidence
node reports/courtside-replay/browser-check.cjs
.venv/bin/python tools/courtside_release.py test
```

The browser check uses the saved real `example-replay.json`, isolated local GET
fixtures and no production mutation routes. It tests Chromium/WebKit at 375×812
and desktop size, period/event/keyboard navigation, image fallbacks, overflow and
reduced motion. Generated evidence, logs and screenshots are retained separately
from source; no private DB or credential dump belongs in the report bundle.

Deployment receipt and final verification are recorded in generated `report.html`
and `deployment-verification.json`. Frozen hashes, original wager/event fingerprints,
source-bound regression attestation and scheduler/settlement status must be verified
before completion. A safe guarded restart is required for the additive HTTP adapter.
