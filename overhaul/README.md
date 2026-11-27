# Courtside daily props

Open the local workspace with `./start.command` at the repository root. It serves the overhaul at `http://127.0.0.1:8777`. The archive tag `archive/retired-20261111` preserves the retired system. This branch reuses its NBA schedule and roster normalization and exact sportsbook identity matching.

The current private preview runs on [Black-Box over Tailscale](https://black-box.tail2f7cb5.ts.net:9443/). The old hoxbox bookmark on port 9443 redirects there, including shared player links. Both the NBA and FanDuel refreshes use the Mac preview database. When running the app behind Tailscale Serve, pass its exact HTTPS address with `--tailscale-origin` so browser forms and player research can submit through the proxy.

## Use the workspace

- **Prop screener** opens on the current slate. Search or filter by game, stat, side, recent hit rate and opponent defense. Sort by experimental expected return to compare current prices across the slate. The shortlist keeps one single per player and shows the combined price still needed for an unquoted partner. Opening the screener reads saved data and leaves the paper-pick ledger alone. Save filters to reuse them on the same device.
- **Bet tracker** records receipts in units. Use Log single or Log pair from the screener, open the line on a player page, or enter a dated ticket. Each ticket keeps the taken line, side, book, timestamp, stake and actual American price. Personal tickets and frozen paper picks have separate histories. Confirm a repriced payout, cashout, book-specific void or other adjustment under Update result. Exclude mistaken entries there and restore them with Use final box score.
- New tickets logged before tip automatically save a research estimate for each entered line and side using evidence available at the time taken. Expand a ticket to see the estimate, any measured matchup or lineup context, and the joint estimate for a same-player pair when available. **My angle** adds an optional personal tag. For a leg entered after tip, the tracker can use a matching paper forecast saved before placement.
- **Closing line value (CLV)** uses the last active same-book board in the five minutes before scheduled tip with a source price updated within 15 minutes of capture. Same-line fair CLV is taken decimal odds × the normalized closing probability of that side − 1. Raw price CLV compares the two decimal prices directly. A moved line shows signed line movement in stat units. Whole-number scores condition price CLV on a non-push. Combined price CLV requires an exact closing quote on every leg, side and line. Missing benchmarks stay visible in coverage. A book-reported close can be entered in the tracker after tip.
- The same monitor checks official NBA injury reports and daily lineups every five minutes for the upcoming slate and discovers games hourly. Run `python -m courtside --availability` for a one-time check. Player research shows confirmed or projected starter/bench roles and the last five measured appearances in each role. The minutes control can replay the matching role. Paper picks and ticket reads record the evidence available at their decision time. Lineup observations expire after 20 minutes. A stale unresolved adverse designation holds the player out of paper selection until availability clears.
- When the Mac serves the observed preview, a database lock elects one in-process tracker monitor. It checks the FanDuel board every five minutes while the current Eastern slate has an upcoming game. An open screener reads updated prices automatically. The separate closing-price check for logged FanDuel tickets and saved FanDuel paper picks continues to use the same one-minute cooldown. It checks verified NBA finals for tracked games every ten minutes starting two hours after scheduled tip. The Mac must be awake and online to capture those prices. Private tickets and settlement changes live only in the workspace SQLite file.

- **Similar players** defaults to each appearance’s own historical FanDuel pregame line. Ungraded appearances remain in the table and pushes are excluded from hit rate. Archive imports stay separate from the live board and become available to research at import time. The line is the last eligible saved observation and may differ from the closing line or another region’s price.
- To replay the [Hoop Lab snapshots](https://github.com/joshwilliams332/nba-research/tree/data/odds/props), provide the matching `days/` and `odds/props/` folders to `python -m courtside --import-fanduel-history FOLDER GIT_REVISION`. For the [published FanDuel boards](https://github.com/sspam1189-stack/Model/tree/main/data/props_cache/nba), `--import-published-fanduel FOLDER` reads a `manifest.json` array of `day` (ISO date), `revision` (full Git commit), and `published` (UTC committer time), with the original files saved as `YYYYMMDD-REVISION.json`. A revision must predate the game to qualify. Both imports are idempotent.

- **Daily card** lists the Toronto-date slate. **Refresh NBA slate and injuries** updates the schedule, current rosters, recent finals, tracking and the official injury report. The first refresh includes a week of history. Later refreshes include the preceding day so finished games can be graded.
- **Player research** includes upcoming players and team history. Select any combination of absent teammates and compare full-game outcomes, minutes, shooting volume, touches and rebound chances. Each average shows its sample count. An inactive listing supplies evidence of absence. A coach's decision or an omitted record does not establish an injury. Historical comparisons describe association.
- Open a matchup in the player explorer to browse both teams, or search by player or team. The market selector and chart tabs stay in sync. Player history is available separately in the matchup menu. Open a player to compare two-sided lines, game results, opponent rankings and teammate-out splits. Points, threes and points combinations show the scoring court, shot types and play types. Assists shows the receiver’s shot zone. Rebounds shows comparable players. Look up a saved line or set a comparison in the graph. A saved-line marker records a pregame observation.
- NBA season shot types show each category’s share of tracked field-goal points. Play types show points per game and share of season points. A free throw can also count toward a Synergy play type. The manual NBA refresh updates these season tables. Use `python -m courtside --sync-player-dashboard 2026-27` to capture the regular-season tables separately. FanLine Wire supplies the four two-sided combination markets for player research when FanDuel posts them.
- On phones, **Player research** opens with three views. **Graph** plots game results against a saved market or a comparison line you enter. **Shooting** compares a player’s court zones with the opponent, and shows tracked chances for rebounds. **Similar** compares other players who faced that defense, by role or position. Its default hit rate uses each player’s saved pregame line. The matchup strip switches players while keeping the selected stat. On Points → Shooting, a player’s zone percentage uses made field-goal points across verified games. The opponent’s rank orders teams by points allowed per game in that zone, with the fewest ranked first. Each sample reconciles two- and three-point makes to the box score. Free throws are excluded.
- **Points allowed by position** compares the upcoming opponent with all other defenses in loaded same-season finals. The table includes all players, guards, forwards and centers. Points reconcile to the scoring team's final box score, including free throws. The positional points-per-game range runs from confirmed position points to confirmed plus unassigned points, divided by all verified team-games. It collapses to a single value when every point is attributed. Points per 36 pool the minutes of players with a known position, including partially labeled games. Expand the sample details for counts, minutes and missing coverage. Teammate-out selections narrow the player's own scoring sample.
- **Rebounds allowed by position** compares all player-credited rebounds and NBA-tracked rebound chances against the upcoming opponent with those against all other opponents. Switch between per 36 player-minutes and per team game. Chance rates per 36 use measured appearances and minutes, including partial tracking games. Chance rates per game use only completely tracked team-games. Unknown positions produce per-game bounds, and the sample details show the tracking denominators. The player’s own averages follow the selected teammate absences. [NBA rebounding definitions](https://www.nba.com/stats/help/glossary).
- **Assists allowed by passer position** compares credited assists per team-game and per 36 player-minutes against the upcoming opponent and all other defenses. The destination table compares the selected player’s assist mix with baskets set up by the selected passer position against those defenses. The denominator includes every box-score assist. Unmatched plays, unknown locations and conflicting event credits stay unresolved. Zone coordinates belong to the receiver’s made basket. The player’s sample follows teammate absences, while both defensive samples retain all eligible lineups.
- **Three-point shooting** compares the player, other shooters at the selected position, the opponent and other defenses. Each view shows makes, attempts, pooled 3P%, and attempt share. Choose shot location (including backcourt), catch-and-shoot or pull-up, or closest-defender distance. Player history supports teammate splits. Per-100 and per-team-game defensive rates use complete team-games with NBA offensive possession counts. The evidence shows how many attempts were classified. The optional type-by-zone table gives count bounds from each shooter's makes and misses, narrowed by verified event tags. [NBA shooting dashboard](https://www.nba.com/stats/players/shots-general) · [Closest-defender splits](https://www.nba.com/stats/players/shots-closest-defender)
- **Shot tendencies** shows a player’s own shot mix from the first game with located attempts. Upcoming opponents get the same treatment. Choose a zone and compare all shooters, guards, forwards or centers. The two league comparisons exclude the selected player and selected defense respectively. Volume is the number of matching shots in the zone divided by all located attempts covered by the selected source. Finishing uses makes divided by matching attempts in the zone. The focus view shows the number of measured games above the pooled peer shot share. Selecting absent teammates restricts the player and assist-recipient samples to exact full-game absence matches. Defensive and peer samples use all loaded final games in that season as of the decision time.
- NBA play-by-play subtypes identify explicitly labeled pull-ups, including running pull-ups. This measure and imported tracking classifications have separate filters. A generic jump shot or assist cannot establish catch-and-shoot. Guard comparisons use primary roster position (including G-F) and fall back to a game box position when available. Unknown positions and missing source fields have explicit coverage. For a typed shot, the defense also shows its all-shot-type frequency in the same zone.
- **Record sportsbook prices** accepts the actual over and under for one standard full-game line. Both prices are American on entry. Once two props for the same player are present, enter both selections and the book's combined price. Whole lines also require the book's price for the surviving leg if the other pushes. A manual pair quote expires after five minutes or at tipoff, whichever comes first.
- **Run and save paper card** ranks singles by model EV on exact, fresh over/under prices across the slate. At most three distinct players qualify. Each single can anchor its own same-player two-leg ticket. The second prop has the strongest positive hit correlation among pairs with a qualifying quoted price. Each slice is 0.25u, or up to 0.75u across three separate tickets. Singles stakes are unspecified. The engine can return fewer than three. The correlation grid also shows co-hit probabilities without requiring a pair price.
- **Model evidence** compares mean absolute errors and interval coverage on later games. Saved paper selections are graded against final box scores using original prices. Singles and slices have separate reports. Missing results or DNPs remain ungraded. Paper returns assume the recorded settlement rules and do not represent sportsbook payments.

## Local setup

Python 3.11+ and Node for the optional JavaScript check. From this directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m courtside --serve
```

The PDF reader dependency enables official injury reports. Schedule, historical statistics, modeling, manual prices and the demo use Python's standard library. The local SQLite database defaults to `data/courtside-overhaul.sqlite3`. Source control excludes local data and virtual environments.

```sh
# One NBA date, optionally including up to 31 preceding days
.venv/bin/python -m courtside --sync-nba 2026-11-21 --history-days 14
# Backfill or retry potential assists for every loaded final
.venv/bin/python -m courtside --sync-passing
# Backfill or recheck the shot chart, tracking splits and possessions for all loaded finals
.venv/bin/python -m courtside --sync-threes
.venv/bin/python -m courtside --injuries
# Evaluate appearances in an inclusive date window after importing earlier games
.venv/bin/python -m courtside --evaluate-history 2026-11-15 2026-11-20
# Optional FanDuel capture using your dedicated FanLine Wire key
.venv/bin/python -m courtside --sync-nba 2026-11-21 --odds-book fanduel
# Capture today's pregame lines from the already loaded slate and save qualifying paper picks
.venv/bin/python -m courtside --capture-prices --odds-book fanduel
# To include that book in subsequent browser refreshes
.venv/bin/python -m courtside --serve --odds-book fanduel
```

The daily slate’s **Refresh FanDuel odds** button captures the dedicated FanLine Wire NJ NBA board once per click. Configure `FANLINEWIRE_API_KEY` on the server or in the private `~/.config/courtside-preview/bookfeeds.env` file. Player pages prefer standard two-sided lines. The line picker also lists active full-game FanDuel milestones for points, rebounds, assists and made threes at their posted Over price. For example, 2+ assists is Over 1.5 assists. When only milestones are available, the page initially shows the one priced closest to even. Daily rankings and historical main lines still use two-sided markets. Freshness uses the provider’s update time. bet365 lines and exact two-leg quotes can be recorded manually. MoviOdds’ announced Free and Lite tiers cover only game markets. [MoviOdds pricing](https://moviodds.com/pricing/)

All FanDuel captures, including `--odds-book fanduel`, use FanLine Wire exclusively. A feed error leaves the shared credits untouched. For other explicitly selected books, the [event-odds API](https://the-odds-api.com/sports/nba-odds.html) charges against the configured account's quota. Book and region coverage depend on the provider. Automatic imports bind the two sides to the same bookmaker, NBA game, roster player, market, line and update. An empty later board withdraws the earlier offers. Book prices are never derived from box scores or from different books. Automatic bet365 combined pricing needs separate [Bet Builder access](https://moviodds.com/doc). The workspace supports entering those quotes directly.

The one-time capture uses the Toronto slate date. It reports matched boards, two-sided lines, unmatched games and paper selections. The provider key may also come from an explicitly configured `NBA_ODDS_ENV_PATH` pointing to an existing key file. In Player research, saving a book's exact two-leg quote also checks the paper card while the quote is current. A qualifying pair is frozen with both legs and the combined price.

## Evidence and limitations

The joint model samples a historical player-game, giving shooting opportunities, assists, rebounds and minutes shared context. For a specific absence scenario it shrinks the exact combination toward broader history. Eight minutes of pooled opportunity rates stabilize short appearances, and six attempts of prior shooting accuracy stabilize game-level percentages. The paper simulator matches the player to the opponent by season, competition phase and position. It compares other defenses with the upcoming opponent per player-minute, using two-point shot zones, three-point zones and shot styles, free-throw opportunities, rebound chances, potential assists and assist destinations when covered. Shooting efficiency uses makes per attempt. Alternative measurements of an outcome are averaged. Defensive volume uses 720 prior player-minutes, efficiency uses 100 prior attempts, and half of the shrunk difference enters each draw, capped at 15% for volume and 3.5 percentage points for field-goal percentage. Missing measurements use the available components or the player baseline. Paper partners show a minimum combined price for half-lines with positive simulated hit correlation. Only an exact quote can qualify a slice. These are experimental settings. No model is approved for live recommendations. A paper forecast can be evaluated after three eligible appearances. The paper card displays actual and recency-weighted effective games. It uses the same pricing, freshness, EV, and exact pair-quote rules as the regular card. The separate regular-card policy requires a validated model and defaults to 20 effective games. These thresholds are engineering settings.

Backfilled boxes and reports keep actual receipt times. The next-appearance review reconstructs earlier games using their final statistics, conditions on playing, and compares the candidate with a last-ten average on the same appearances. It does not reconstruct contemporaneous injury news, bookmaker lines or profitability. Verified shot-class intersections, consistent early-exit designations and prospective quoted outcomes for a reviewed model remain data dependencies. The shot-zone trial learns a bounded coefficient on earlier games, then compares the adjusted forecast with the same unadjusted last-ten baseline on later appearances. A zero fitted coefficient keeps the adjustment at zero. The evidence tab reports both errors.

Each observed game update is atomic and identical successive content is deduplicated. Final box scores, participation and plays share a snapshot. The injury report supplements game inactives for two hours from publication. The workspace uses local manual refreshes and excludes production services and schedules.

The three-point attempts replay compares the player's last ten appearances (or all available from the first prior appearance) with an opponent adjustment. It weights corner and above-the-break rates allowed per possession by the player's prior shot mix. Each defense is shrunk toward the other teams' rate using 300 possessions. Only reconciled shot charts contribute. Missing matchup coverage falls back to the player's average and stays in the score. The adjustment weight minimizes absolute error on earlier dates and is held fixed through the evaluation window. This replay uses reconstructed finals and conditions on playing.

## Optional data imports

Use `--import-bundle PATH` for schema version 1 JSON containing `synthetic` and arrays of `logs`, `markets`, `quotes`, or `shot_classifications`. The first three match the types in `courtside/domain.py`. A classification row contains string NBA `game_id`, play `event_id` (actionNumber), `team`, `shooter`, measured `shot_type` (`catch_and_shoot`, `pull_up`, `other`, `unknown`), timestamp `available_at`, and `source`. Only an exact event/team/shooter match contributes. The display reports classification coverage. Separate databases hold synthetic and observed data.

```sh
.venv/bin/python -m unittest discover -s tests
node --check web/app.js
.venv/bin/python -m courtside --demo --serve
```

Player research includes potential assists per game and per 36 minutes for each teammate-availability split. NBA refreshes match one-game passing totals by Eastern game date, season, team, player and credited assists. When a player is listed under a different team, the importer checks the NBA query for the team he played for and verifies his minutes. The backfill preserves earlier snapshots and reports appearances without a verified measurement. [NBA passing dashboard](https://www.nba.com/stats/players/passing)

The demo uses an automatically removed temporary database. Store, pricing, scenario, correlation, ingestion, revision, identity, settlement and application tests run offline.

### Opportunity and paper tracking

In Prop screener, choose a book, games and an optional Eastern start-time window,
then select **Check and log paper pick**. With no games checked, the card uses the
screener game filter. Ranking uses the existing experimental EV threshold and
price freshness policy. The first qualifying opportunity freezes a paper entry
for that exact contract. A price refresh on the same contract appends a quote.
The Paper view shows 1u flat-stake results and comparable close coverage for
these entries. Enter manually captured bet365 Ontario two-sided prices through
the existing price form. A manually observed close must be within five minutes
before tip. Open exposure groups unresolved exact legs across books and allocates
round-robin stake across the surviving component bets that still need the leg.

### Research-only assists comparison

On a consistent local snapshot, run:

```sh
python -m courtside.assist_trial SNAPSHOT.sqlite3 2026-11-15T00:00:00Z 2026-11-26T00:00:00Z
```

Both variants used identical historical minutes and archived FanDuel half-lines.
The comparison used only historical player-game versions received before the
target tip. The recorded-assists baseline used a rate over up to 20 prior games.
The opportunity variant used potential assists per minute and a conversion rate
shrunk toward 50%, reverting to baseline with fewer than five usable tracking
games. The report includes sample coverage and calibration by probability decile.

| Holdout cohort | Lines scored | Baseline Brier | Opportunity Brier | No-vig Brier |
| --- | ---: | ---: | ---: | ---: |
| All | 77 | .25871 | .25945 | .25056 |
| Tracking covered | 37 | .27011 | .27167 | .24668 |
| Baseline fallback | 40 | .24816 | .24816 | .25415 |

Of 521 archived half-lines matched to final games, 418 lacked three usable
point-in-time history games and 26 had missing or ungradable player outcomes.
Weighted absolute calibration error across ten bins was .09315 baseline,
.09298 candidate and .06484 no-vig on scored lines. Lower is better. The small
covered cohort and worse Brier provide no basis for changing live rankings.
