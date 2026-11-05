# Courtside — NBA Prop Lab

## Postgame SGP diagnostics

Open **[Postgame diagnostics](https://hoxbox.tail2f7cb5.ts.net:9443/postgame-diagnostics.html)** from the builder, Model Health or shadow-validation page. Actual wagers, shadow tickets and exact-optimizer research have separate views. Compact expandable rows show final NBA milestone results, one/two-leg misses, shortfalls in each statistic's own units, archived pregame probabilities, quote provenance, boosts, confirmed payouts and diagnostic revision history. Filters include 90%+ missed milestones; the exposure view shows repeated players, contracts, games, teams and statistical categories.

`postgame_diagnostics.py` reads the existing wager, pilot, exact, individual-forecast and compatibility databases in read-only mode. It reuses `ModelHealth.cached_result` and the existing appearance-aware NBA settlement function; it never requests a duplicate box score or changes settlement records. New derived state lives in `data/postgame_diagnostics.sqlite3`. Final-cache content changes, including minutes-only corrections, append diagnostic revisions rather than overwriting prior conclusions. Incremental row/event cursors prevent routine reanalysis of historical tickets. Invalid source records are quarantined for review, without changing their source; the next source event or explicit implementation revision can retry them.

Calibration preserves model/source policies, deduplicates repeated contracts and selects one threshold nearest 80% per player/game/stat/model before inspecting outcomes. It reports Brier score, log loss and the 70–80%, 80–90%, 90–95%, 95%+ ranges. Existing conservative overlap blocks merge shared players, games and dates; intervals require at least 30 forecasts and six effective blocks. Calendar dates and overlapping tickets are never treated as independent trials. Overview leg counts retain ticket overlap; the same-estimate-cohort hit rate identifies the denominator when estimates are missing.

Historical wager records did not always retain the displayed recommendation. A matching verified individual pregame archive is labelled as context, not the exact forecast shown when a wager was placed. Minutes projections require a pre-tipoff capture **and** durable commit receipt. Missing projections remain unavailable; historical averages are descriptive. Binary probabilities do not imply a full predictive distribution, normalized statistical shortfall, injury explanation or coaching explanation. Counterfactual alternatives require an actually archived pregame line and individual price, are selected outcome-blind, and carry no invented SGP compatibility, quote or payout. Only manually confirmed bookmaker settlements enter realized financial totals.

The independent `courtside-postgame.timer` checks every two minutes. `postgame_runner.py` requires the existing research scheduler to be healthy, own its lease, have no active/due collection, and be at least three minutes from the next collection window. It rechecks while processing, uses a process lock and bounded batches, and runs at Nice 19, 15% CPU and 512 MiB maximum memory. It never restarts the app, schedules provider requests, loads a new model or changes the four-model pilot. `ops/courtside-postgame.{service,timer}` are the user-systemd units; only this timer is enabled during installation. Pause diagnostics with `systemctl --user stop courtside-postgame.timer`; this does not stop collection or settlement.

Saved dashboard JSON is under `web/postgame-data/`; daily/weekly reports and calibration, near-miss and data-quality extracts are under `reports/postgame-diagnostics/`. Reports are versioned, reference diagnostic revisions, and skip dates without fully graded tickets. The existing database backup includes the new derived SQLite file. These files are private application data, not a public export.

Reproduce the verified offline snapshot (no provider requests or production writes):

```sh
# From the active source checkout; use its Python environment with project dependencies.
python reports/postgame-diagnostics/replay.py
python -m unittest discover -s tests -p test_postgame.py
python reports/mobile-market-redesign/run_python_tests.py
node --test tests/test_*.mjs
# Optional recorded browser replay, in separate terminals:
python reports/postgame-diagnostics/fixture_server.py
node reports/postgame-diagnostics/browser.cjs
```

For a separate fully populated fixture root, use `python postgame_runner.py --root /absolute/isolated/root --offline --batch 64 --budget 12`. The offline bypass is prohibited on the deployed application path. Replaying the same inputs creates no new revisions. Source SHA changes deliberately enqueue a one-time diagnostic revision and preserve old conclusions. The deployment manifest records the exact implementation and protected runtime hashes. See `reports/postgame-diagnostics/completion.md` for findings, tests, safeguards and remaining gaps.

NBA player research using [swar/nba_api](https://github.com/swar/nba_api) and NBA Stats game logs, with FanDuel US X+ prices from The Odds API, bet365 prices from MoviOdds, and supplemental ESPN current-game totals.

## Development and production

The permanent operating policy is [AGENTS.md](AGENTS.md): **develop and compute on Black-Box; deploy and serve on hoxbox.** This section supersedes historical instructions below to keep a Mac collector running or use the Linux server for heavy research.

| Host | Location | Role |
| --- | --- | --- |
| Black-Box · M4 MacBook Air, macOS | `/Users/jameslyons/projects/nba-parlay-builder` | Implementation, isolated tests, browser QA, historical research and training |
| hoxbox · Linux Mint | `/home/lyonsjx/apps/courtside` | Private Tailscale hosting, market collection, shadow validation, settlement and authoritative databases |

Connect with `ssh lyonsjx@hoxbox` (`ssh hoxbox` is the existing alias). Start future Codex tasks at the Black-Box project root so its policy is discovered. Preserve dirty/untracked changes and compare the deployed manifest before editing. Synchronization initially created no remote; reviewed source now lives in the private GitHub repository described below.

**Source authority:** this folder is now the reconciled Git development source on branch `main`. The dated staging tree remains preserved as historical source/artifact storage. [Synchronization evidence](reports/deployment-sync/source-comparison.md) records the checksum-based decisions and verified source backups. Production remains a non-Git runtime target with release manifests.

For an authorized release:

1. Inspect local work and the deployed release; resolve source drift explicitly. Implement and run tests/research on Black-Box with isolated environments and databases. Verify Linux paths and dependency/CPU compatibility.
2. Prepare the exact changed-file/hash manifest and code rollback copy. Exclude local databases, caches, credentials and Mac environments. Review historical deploy scripts before adapting them.
3. For data-affecting or restart-requiring work, verify a recent completed production backup and off-host recovery coverage. Wait for collection and settlement/maintenance to be idle; recheck the queue and scheduler ownership before any necessary restart.
4. Deploy only tested, required files. Run lightweight private-route, scheduler and settlement smoke checks on hoxbox; record results, migrations and actual restarts. Documentation-only tasks need neither application deployment nor a restart.

Production SQLite databases on hoxbox are authoritative. Research uses consistent SQLite online-backup snapshots transferred to an isolated Black-Box directory, with hash/integrity checks before use. Never copy active database files directly, replace production data with local copies, or rewrite immutable forecasts. hoxbox owns scheduled backups; Black-Box retains verified off-host generations through the existing pull workflow. Check real copy freshness when the Mac has been asleep/offline. Preserve backups and avoid unnecessary disk-heavy operations on hoxbox, which has previously reported a bad disk sector.

Backup retention is **the two newest verified generations on each machine**.
The production service runs `ops/run_backup.py` around the existing native online
backup utility. It checks free space, serializes creation, and removes older
generations only after the replacement passes the native integrity checks.
Black-Box verifies transferred hashes, SQLite integrity and inventories before
rotating its copies. Transfers use compression and one bounded partial directory;
abandoned transfers and leftover rsync scratch files are cleaned under the
transfer lock. A failed backup never replaces a verified recovery point. A new
backup temporarily needs space for a third generation before rotation completes.
Historical migration scripts describe their original keep-all behavior; use the
current service and pull workflow instead. Rotation never touches live databases,
original research artifacts, or application code rollback directories.

For **code rollback**, restore only that release's changed files from its verified rollback copy, preserve all newer production data, and restart only if required. Database recovery is a separate authorized operation with all writers stopped and an integrity-checked consistent backup; do not blindly execute the original migration restore notes or their old database inventory. Never enable a second authoritative collector.

Policy verification and the documented source discrepancy are in [reports/development-policy/](reports/development-policy/).

### Reusable synchronization and deployment commands

Run from this project root on Black-Box:

```sh
.venv/bin/python tools/courtside_release.py audit
.venv/bin/python tools/verify_artifacts.py       # --restore uses the named local artifact store
.venv/bin/python tools/courtside_release.py test
# Review and commit the tested changes; deployment refuses a dirty worktree.
.venv/bin/python tools/courtside_release.py prepare --files web_assets.py release_state.py web/release-version.mjs --backup-manifest /home/lyonsjx/backups/courtside/GENERATION/manifest.json
# Review the exact files and hashes in the generated manifest before activation.
.venv/bin/python tools/courtside_release.py deploy .deploy-state/RELEASE/manifest.json
.venv/bin/python tools/courtside_release.py verify
.venv/bin/python tools/courtside_release.py rollback RELEASE --backup-manifest /home/lyonsjx/backups/courtside/GENERATION/manifest.json
```

The example file list is illustrative; supply only the reviewed files for each task. Backend changes require a recent completed backup already verified off-host; static releases need no backup argument or restart. Source deployment refuses database migrations, frozen-model replacements and dependency upgrades. Handle those separately with explicit scope and validation. Runtime data, actual quotes/forecasts, secrets, caches, logs, backups and generated exports are excluded. Never use unrestricted `rsync --delete`.

Version metadata is available at the private `/api/version` endpoint and in HTML response headers/hidden boot metadata. It distinguishes installed commit, loaded backend hash, frontend graph revision, stale browser assets and an incomplete deployment. No new UI controls or automatic slip changes are introduced. [Architecture and rollback details](reports/deployment-sync/deployment-architecture.md) describe the staged in-place approach and its limits. Research outputs stay outside Git; checksum-pinned support can be restored from `/Users/jameslyons/courtside-artifacts/sha256` without overwriting conflicts.

## Pregame availability and role intelligence

The private `/api/pregame` endpoint and compact player warnings add timestamped availability, confirmed/projected lineup context, and descriptive minutes uncertainty. The NBA's public injury PDFs are primary; ESPN's injury API is a cross-check. Only current game-scoped official **Out** evidence with a unique, fresh NBA roster identity excludes actionable interactive picks. Questionable, doubtful, probable, missing and stale data do not silently change the other eligibility screens. Conflicting reports are visible; a current official Out remains conservative until its evidence expires or a newer report changes it. Every valid market remains visible and manually selectable.

The existing scheduler triggers a bounded, single-flight refresh (five minutes within two hours of tip; fifteen minutes earlier). All categories/books share it. Public NBA daily lineups require explicit Confirmed and pre-tip retrieval; naive provider timestamps are retained as raw text, never assumed to be UTC. Missing lineups remain Unknown. Requests do not use sportsbook quotas. One published injury URL is attempted per interval; access errors are recorded, without evasion. Public-source failures preserve prior evidence with its original timestamps, never relabeling it fresh.

Role flags use only earlier completed appearances: last-five/ten minutes, variability, observed quantiles, recent shifts, known team changes, support with the current team and verified previous-day team rest. They are descriptive, not a minutes forecast or probability correction. The experimental minutes model, Bayesian probabilities, four-model shadow selection, historical predictions and settlement stay unchanged. General markets, Suggested Legs, both Parlay Lab views, Advisor and Slate Boost expose the context; generation and copying recheck late scratches.

Evidence snapshots live separately under `data/pregame-intelligence/`; no existing SQLite schema changes. Each new ticket includes its assessment/retrieval time and snapshot identity. [Source/freshness/role policy](reports/pregame-intelligence/source-audit.md), [completion](reports/pregame-intelligence/completion.md) and [verification](reports/pregame-intelligence/verification.json) describe coverage and limitations. Tests: `python -m unittest discover -s tests -p test_pregame_intelligence.py`, `node --test tests/test_pregame_intelligence.mjs`, then the isolated complete regression workflow above.

## Historical local setup (development only)

The commands below are setup notes, not production operating instructions. Before starting a local server, reconcile source and configure isolated databases and disabled collection as required by [AGENTS.md](AGENTS.md). Use the existing temporary-database browser fixtures for UI testing.

```sh
cd /Users/jameslyons/projects/nba-parlay-builder
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python server.py
```

Open http://127.0.0.1:8766. Once dependencies are installed, double-click `start.command` to run it again. For an isolated development instance, the backend runs on your Mac. The authoritative deployed backend runs on hoxbox.

HTML, styles, and the full JavaScript module graph share an automatic content revision and are served with `Cache-Control: no-store`. An ordinary reload picks up sportsbook changes without mixing new controls with cached application code.

## Research

- FanDuel player stat X+ matrices with category tabs, target filtering, American/decimal display, and progressive, season-blended individual-leg estimates for each matchup.
- History, target, and odds-format controls share the stat-tab toolbar on wider screens. Suggested legs and the price grid follow that toolbar directly. A compact game-status summary beside the sportsbook opens the full date, stats/price check times, feed status, and current box score; feed warnings still appear above the toolbar when attention is needed.
- The builder shows matchups and markets without a persistent research toolbar. Click a player in the grid, suggested legs, matchup roster, or betslip to open their research view. Back to builder returns to the same market and scroll position, with the ticket preserved. Navigation, browser Back/Forward, and shareable `view=research` URLs also open research. Season and competition filters live in that view; the history label above the grid opens them. Player analysis loads when research is opened.
- Scan tonight’s unfinished games for the selected stat category to compare candidate legs across the slate; build a browser-local parlay shortlist in the fixed right-hand betslip. Its header aligns with the site banner and the sidebar fills the window height. Selected legs expand without a nested list scroller; the controls sit below them, and the sidebar body scrolls only when its contents exceed the available window height.
- Enter a profit boost percentage in the betslip to see boosted odds, total return, and extra profit. The boost applies once to the full ticket’s profit: `boosted decimal = 1 + (base decimal − 1) × (1 + boost / 100)`. A $20 stake at +400 with a 25% boost returns $120, including $20 extra profit. Optional FanDuel ticket quotes must be entered before the boost. Clear resets the boost to 0%; changing legs or refreshing prices preserves it.
- Browse tonight’s NBA games in a compact horizontal strip at the top of the builder. It scrolls on busy nights, with previous/next controls when games overflow; the strip also supports arrow keys and Home/End when focused. Games use Eastern time, and either team’s current-season roster is available below. Refresh games is always available; visible pages refresh the schedule every five minutes and retry failures or a new Toronto date after one minute. Refreshing preserves the selected sportsbook, matchup, player, and schedule scroll position when they remain available.
- See tonight’s opponent in the comparison table and apply opponent/venue filters with one click.
- Search active or historical NBA players.
- Select a season and regular season or playoffs.
- Points, rebounds, assists, threes, steals, blocks, turnovers, minutes, PRA, PR, PA, and RA.
- Last 5, 10, 20, and season samples, filtered by venue and opponent.
- Averages, median, range, minutes, and sample size.
- Compare season, home, away, recent, and opponent splits.
- Explore a manually entered prop line with over/under/push counts.
- Export the selected game log as CSV with source and fetch time.
- Save research filters to a browser-local watchlist; filters also appear in the URL.

Recent windows are applied **after** venue and opponent filters. The Season/Home/Away comparison rows use the full chosen competition and season; the opponent row uses all games against that opponent in that season. DNPs and invalid data rows are excluded. Games played with zero points are retained. Combo metrics are calculated per game. Over/under percentages use every game in the sample as denominator; pushes remain visible. These are historical hit rates, not forecasts.

The default is the previous season so there is an established sample at the start of a new NBA season. Seasons and competitions are never mixed automatically. The player directory is bundled in nba_api; active flags can lag roster changes. Game-log team names reflect the team at the time of each game.

Tonight’s slate comes from `nba_api.stats.endpoints.scoreboardv3.ScoreboardV3`; matchup rosters come from `CommonTeamRoster` for the **current** season, independent of the season selected for historical research. Supplemental roster records are excluded. Roster membership does not establish game availability or confirm starters. Choosing a matchup player keeps a broad recent-form sample and adds a separate opponent comparison; the Opponent split and Venue split buttons explicitly narrow the sample. The slate uses the `America/Toronto` calendar date, including late games after UTC midnight. Schedule caches are date-specific (5-minute TTL); an expired same-day snapshot is served while one background refresh runs, with a one-minute retry cooldown after refresh attempts. Progress polls use job snapshots and never wait behind an NBA network refresh. Rosters have a 1-hour TTL. A schedule or roster failure is shown without switching providers.

NBA requests run server-side and are serialized. Successful responses are cached under `.cache/nba/` for 15 minutes in the current season, 24 hours for earlier seasons. Manual refresh has a 60-second cooldown. Failed fetches can show an explicitly marked stale saved snapshot. Without a snapshot, the UI reports the upstream failure; it does not fabricate data or switch providers.

## Test

```sh
.venv/bin/python -m unittest discover -s tests -v
```

`NBA_API_TIMEOUT` controls the upstream timeout (default 15 seconds). Bind address is loopback only.

## FanDuel stat milestones

Set `THE_ODDS_API_KEY` on the Python server. By default, the app reuses that variable from the sibling `mlb-model/.env` without copying the key. Override that location with `NBA_ODDS_ENV_PATH`. Credentials stay server-side. Only `bookmakers=fanduel` is requested. The stat tabs support points, rebounds, assists, threes, PRA, PR, PA, RA, steals, blocks, and turnovers using their corresponding `player_*_alternate` markets. Minutes remain available for NBA research but have no milestone market in this feed. One category is fetched per selected matchup; Scan tonight scans the selected category or the four core categories across unfinished games, according to the recommendation scope. Category-specific caches prevent prices and histories from mixing, and switching back can reuse cached data. A category with no offered prices shows an explicit empty state. Pregame odds and event lookups have a 5-minute cache; after-tip-off odds use a 60-second cache. Forced refresh has a 60-second minimum interval. The shared provider quota is used. Stats-only research still works without a key.

Only half-integer Over contracts from the alternate feed are converted to equivalent integer X+ milestones (19.5 → 20+). Points are restricted to multiples of five (5+, 10+, 15+…). Rebounds are restricted to 2/4/6/8/10/12/14/16+, assists to 2/4/6/8/10/12/14+, and threes to 1–8+. These categories use those fixed grid columns; unavailable quotes remain blank. Other categories retain their actual offered integer targets. The same restrictions apply to feed normalization, saved price snapshots, ranked signals, and restored shortlist legs. Under outcomes, integer lines that can push, unrelated markets, and other books are excluded. Player matching uses exact accent/punctuation/suffix-normalized names within the current game’s NBA rosters; ambiguous names are left unmatched.

The grid continues to show exact hit samples for the selected research season and competition. Recommendation inputs are independent: the slate date determines the current and immediately previous season, and NBA game IDs determine regular season versus playoffs. Each completed current-season appearance contributes once; last season supplies at most **20 equivalent games**, capped by the number of actual prior appearances. With a full prior, current-season weights are 0/20/33/50/67% after 0/5/10/20/40 appearances. No team schedule count is used. No overlapping last-5/10/20, venue, or opponent samples are added to the evidence. Those splits remain available as context.

The per-milestone beta prior has mean `(prior hits + 0.5) / (prior games + 1)` and strength `min(20, prior games)`. Each current hit adds one to alpha and each miss one to beta. With no prior-season appearances, use a neutral Beta(0.5, 0.5) prior plus the current results; with neither season, there is no estimate. This smooths finite samples away from certainty. Duplicate game IDs and games on or after the slate date are excluded from model inputs; NBA logs provide dates rather than final timestamps. Missing or failed requests are distinguished from legitimate empty seasons. Stale NBA model inputs prevent suggestions; an unavailable selected research season does not block otherwise valid model inputs.

A prior-to-current team change, another team in the current-season sample, or a substantial minutes change caps prior strength at **5 games**. Minutes compare the last five current appearances with all prior appearances, require at least three appearances in both seasons, and trigger only if the absolute change is at least five minutes **and** 20%. This reduces old-season influence and widens model uncertainty; it does not model a new role’s production. Starter/injury data is not available to this model. **Limited** evidence means fewer than five current appearances, fewer than 20 effective games, or a detected change with fewer than ten current appearances. **Stronger** requires 20 current appearances and 40 effective games without a detected change; other cases are **Moderate**. These are evidence labels, not measured accuracy ratings.

Cards default to a minimum **70% estimated hit chance**, independent of the full grid. The estimate is compared with the actual book break-even `1 / decimal odds`; estimated return is `probability * decimal odds - 1`. Suggestions also default to **−500 or better** (decimal 1.20, at least 20% individual-leg profit), adjustable independently of the hit-chance floor. Both filters apply before choosing one target per player/game/stat, so a useful higher milestone can replace a negligible-return favorite. With a valid ticket goal, rank by `estimated probability × min(individual decimal price, remaining per-leg payout pace)`, then lower-bound estimated return and mean return. Capping payout credit at the remaining pace rewards reliability once a candidate contributes enough, rather than chasing larger prices. The balance score is an explicit payout preference, not a probability or a backtested profitability score. A higher target still needs a positive model edge: a better payout alone does not establish value. The **90% beta model interval** remains available as uncertainty context. “Model edge” additionally needs the lower estimate above break-even, at least Moderate evidence, fresh odds and NBA inputs, and an unstarted game. Other positive margins show Review. Cards show the estimated hit chance, book break-even, season weights, evidence strength, underlying samples, model range, and flags. After tip-off or with an aged/suspended quote, cards remain clearly labeled **references**, below fresh pregame suggestions; live totals remain separate and do not update the model. The actual grid and betslip remain usable. The 20/5-game strengths and minutes thresholds are initial heuristics. The first chronological probability backtest is documented below; they are **not fitted calibration or proof of profitable bets**. Model intervals reflect those assumptions, not verified forecast coverage. Matchup effects, availability, starters, in-game conditional probabilities, and dependency-aware joint parlay probability are not modeled. Game logs load progressively using the existing NBA cache and serialized upstream connection.

The shortlist allows up to eight legs and replaces overlapping targets for the same player and stat. Different stats for one player can coexist. Older saved point legs migrate to the new IDs; intermediate point targets are removed. All ticket prices calculate automatically by multiplying the individual decimal prices. Same-game and SGP+ tickets are labeled as independent-legs estimates, with estimated returns, because individual prices do not determine the correlation adjustment. An optional full FanDuel ticket quote overrides the calculation; clearing it restores the calculated estimate. The slip shows the resulting decimal product and uses full precision for the return. For example, two −110 legs produce decimal (21/11)² ≈ 3.6446, about +264, and $72.89 total return on a $20 stake. The app does not infer a calibrated joint win forecast from historical hit rates. Grid prices use the last successful feed-check timestamp and become stale after 15 minutes; a cache read or failed refresh never resets that timestamp. Saved legs reconcile by game, player, stat, and target whenever their market refreshes, including after a grid refresh or scan. The visible page checks only selected markets after 10 minutes, with five-minute retry backoff after a failure; the betslip also has a manual Refresh odds action. Prices no longer being offered and games that have started are labeled separately. Saved-price estimates stay available while prices cannot be confirmed, and saved contracts remain selectable for reference and logging after tip-off. An entered ticket quote is preserved when individual odds change, with a reminder to check the quote. Nothing places bets.

Test the shortlist pricing rules with `node --test tests/test_points_math.mjs`.



The default ticket goal is **six legs, $25 stake, at least $200 total return including stake**. Six is a target rather than the ticket cap; the Return goal disclosure supports one through eight target legs, and the actual slip/journal preserve up to eight selections. Each book saves its own stake, boost, target return, target leg count and draft. Existing nonempty or custom-stake drafts are preserved; empty old-default $20 drafts move to the requested $25 default. The minimum-suggestion-price preference is browser-local and does not remove manually selectable grid prices.

The goal uses required unboosted decimal odds `1 + (target_return / stake - 1) / (1 + boost / 100)`. Remaining payout pace divides that requirement by the selected individual decimal product, then takes the root for remaining target slots. With no boost, $25 to $200 over six legs needs decimal 8.00 overall, approximately 1.414/−241 per leg. A 70% profit boost reduces the required base price to about 5.118. Progress uses an entered full-ticket quote when supplied, with the boost applied once; remaining-slot suggestions still use an independent-price estimate. Seven legs at a full-ticket quote of +1778 with a 70% profit boost return **$780.65** on $25. The goal does not promise that available high-probability or positive-edge legs can reach the chosen payout, and same-game correlation can change the book's quote.

Collapsed suggestion cards have equal heights; odds occupy a fixed text slot and shrink to fit, including four-digit American odds and decimal display. Expanding evidence opens the selected card normally. This keeps a long odds string from wrapping the chance/break-even text onto another row.

## Walk-forward backtest

Run `.venv/bin/python backtest.py`. The fixed experiment uses full NBA LeagueGameLog player inputs for 2023–24, 2024–25 and 2025–26 (1,230 games each), archived in `data/backtests/*.json.gz` outside the disposable cache. Source timestamps, SHA-256 input/code hashes and declared settings are saved with each report. The script rejects partial league responses. It never selects players using today's roster or today's minutes.

2024–25 is the development season, with 2023–24 as its prior. A preset 5/10/20/40/80-game prior grid is compared using Brier error on each player's first 20 appearances. The choice is frozen before replaying 2025–26 with 2024–25 as its prior. Predictions use the same posterior and team/minutes rules as production, with strictly earlier dates only. Every date's forecasts precede adding any of that date's results. The cohort needs at least ten historical appearances and at least 20 average minutes over the latest ten; outcomes are conditional on appearing. Retired/departed players remain in the input universe.

The fixed 101-target grid spans all 11 categories, including both books' rebound/assist milestones. These are **hypothetical contracts**, because we do not have the books' offered markets and prices for those historical seasons. The held-out cohort contains **16,269 player appearances and 1,643,169 nested milestone forecasts**; these forecasts are correlated and are not independent bets.

| Model | Held-out Brier (lower is better) |
| --- | ---: |
| Live 20-game blend | 0.085986 |
| Development-selected 10-game blend | 0.085977 |
| Last 10 appearances | 0.089870 |
| Current season only | 0.091371 |
| Last season only | 0.107823 |

The blend also beats these baselines on the held-out first-20 subset. The 10-game versus 20-game difference is very small: a paired calendar-week bootstrap's approximate 95% interval crosses zero, so the live setting remains **20**. Other comparisons, log loss, by-category and by-phase results, per-target scores, evidence groups and ten-bin calibration tables are included in `reports/backtest-2025-26/results.json` and `scores.csv`. The human-readable report is `report.html`, also served at `/backtest.html` and linked from **How the price screen works**. In the held-out 70–80% bin, the live model averaged 75.0% and outcomes hit 75.1%; the 80–90% bin averaged 85.1% and hit 84.5%. These are descriptive calibration checks, not an individual forecast guarantee.

Uncertainty comparisons resample whole calendar weeks to retain dependence between nested targets and nearby games; these approximate intervals do not cover all selection or model uncertainty. NBA data is final/revised history fetched now, rather than historical as-published snapshots. This is one development and one held-out regular season. Injuries, historical availability, actual offered-market selection, value-ranking performance, profits, boosts and parlay correlation have **not** been validated. No synthetic odds or ROI are reported.

New fresh **pregame** forecasts are now archived with their actual sportsbook quotes, original feed-check and archive timestamps, model version/code hash, and feature/estimate snapshot in `data/forecasts.sqlite3` (`COURTSIDE_FORECAST_DB` overrides the location). Repeated identical snapshots deduplicate; changed quotes append without replacing earlier evidence. Stale data, saved/suspended quotes and started games are excluded. This is separate from the bet journal, and archives forecasts whether or not the user places a bet. It provides evidence for a later forward price/value study; it does not grade bets or establish profitability yet. Archive errors appear in the game/data details and do not disable the pricing grid.

## Sportsbook selector and bet365

Choose **FanDuel** or **bet365** above the stat tabs. The matchup, research filters, and selected stat stay in place; each book has independent prices, candidates, target rules, and a saved ticket draft (including stake, boost, and entered quote). Existing FanDuel shortlist selections migrate without changing targets or prices. Tickets cannot mix books, and refreshing one book cannot update the other book's selections. The bet journal labels each ticket's book; existing records retain their original prices and settlement data.

bet365 uses MoviOdds' public basketball feed, without an API key. Rebounds and assists use **3/5/7/10/13/15/17/20+**; points retain five-point steps, and threes and combination stats use supported offered integer milestones. Only exact full-game milestone groups are mapped. Quarter/half markets, O/U strings, ambiguous duplicates, and invalid prices are excluded. Turnovers have no mapped milestone group in this feed and show an explicit unavailable state.

NBA games match both teams and a start time within one hour. Player names match within the feed's team and the current NBA roster. bet365 selections retain their full decimal prices for calculations and journal snapshots; rounded American prices are for display. Break-even and boost calculations use the original decimal value. The public feed is filtered to supported prop groups and shared across games/categories, with a two-minute pregame / 30-second in-play cache and a 15-second manual-refresh minimum.

Price freshness uses each market group's `polled_at`, not its last price-change timestamp or the fixture's overall update time. Missing, stale, and suspended prices are marked accordingly; failed refreshes preserve saved prices and their original confirmation times. The source is labeled **bet365 via MoviOdds**. Regional prices may differ from your Canadian book quote; the full-ticket quote field can override the estimate. Profit boosts still apply once to unboosted ticket profit. MoviOdds' authenticated pregame Bet Builder pricing is not integrated; SGP estimates and manual quotes work as before. NBA history, ESPN live context, and final-only NBA grading are unchanged.

Run all checks with `.venv/bin/python -m unittest discover -s tests` and `node --test tests/test_*.mjs`.

## Bet journal and results

Use **Log this bet** in the slip to save a ticket, then open **Bet log** for its history. Each record keeps its original selections, individual prices, full-ticket quote (if entered), stake, boost, and potential return. Data lives in `data/bets.sqlite3`, outside the disposable feed cache. SQLite transactions and a request ID prevent duplicate saves after retries; an event table records grading, manual settlements, and archive/restore actions.

The server checks due, unresolved tickets every three minutes while running, using `nba_api.stats.endpoints.boxscoresummaryv3` to confirm the game is final and `boxscoretraditionalv3` for the player's totals, including overtime. Calls are shared by game and cached. No result is inferred from history or an in-progress game. Every game in a multi-game ticket must finish before it is graded won/lost. DNPs, missing players, unknown participation, or missing final statistics are flagged **Needs review**. NBA outages leave tickets pending and retry automatically. Checks resume after the app server restarts; **Check results** checks on demand and can refresh recent settled tickets for stat corrections.

Returns and profit/loss use the immutable logged price; calculated SGP prices remain labeled estimates. **Bookmaker settlement** lets you record an actual win return, loss, or void/refund, pausing automatic ticket grading until **Resume automatic grading** is selected. This covers void rules, revised SGP prices, boost restrictions, and other bookmaker adjustments. Archive hides a record without deleting it; choose **Archived** to restore it. The live draft stays in the slip after saving, and the same draft is marked Logged for the current browser session. Change the ticket to log another.

Development can set `COURTSIDE_BET_DB` to a separate SQLite path so test records do not enter the real journal.

## Halftime and current-game context

The prop grid shows the player's current total, minutes, and personal fouls alongside each offered full-game X+ target. Each price cell shows the remaining amount (for example, 12 points now → needs 8 more for 20+), or **Target reached**. The same context appears on suggested legs and the betslip. All stat tabs are supported, including threes made and component-summed PRA/PR/PA/RA. This is current-game context; the historical hit rates and rankings still describe past full games and are not live probabilities.

A score banner identifies the quarter, clock, explicit halftime state, or final status. Expand **Current box score** to see player totals even when FanDuel has no prices or suspends the market. **Refresh stats** checks totals independently of odds. Visible pages check every 30 seconds; one shared game snapshot serves every stat tab, with a 25-second live cache and a 15-second minimum for manual retries. Pregame snapshots cache for two minutes and final snapshots for five. The displayed timestamp is the app's retrieval time; upstream score updates can lag.

ESPN's public NBA scoreboard and summary APIs supply only this supplemental current-game view because the NBA live feed is unavailable here. Both teams, home/away assignment, and start time must match the NBA game. Players map to current NBA rosters by unique normalized name within the correct team; ESPN IDs are never treated as NBA IDs. Missing values and DNPs show **—**, not fabricated zeroes. Failed refreshes retain the original timestamp and label the snapshot **Saved**. Live snapshots older than 90 seconds are also marked saved. Historical research and automatic bet settlement continue to use NBA Stats exclusively; reaching a live target does not settle a ticket.

Test current-game parsing and progress with `.venv/bin/python -m unittest discover -s tests -v` and `node --test tests/test_*.mjs`.

After-tip-off behavior: there is no time-based selection lock. Fresh quotes updated after scheduled tip-off are labeled live; in-game freshness is two minutes, with one-minute feed checks for the visible matchup and selected markets. Scan tonight includes ongoing games. Old, suspended, unavailable, and final-game prices remain selectable as labeled saved references; use the full FanDuel ticket quote to record an actual payout price. Empty live responses do not erase the last saved offered contracts. Historical candidates stay available, explicitly labeled as full-game history without an in-game state model.


## Experimental Parlay Lab and unified recommendations

Choose **All four stats** beside Suggested legs to rank PTS, REB, AST and FG3M together. The individual stat tabs and grid remain independent of this recommendation scope. The target dropdown still filters the selected stat grid; it does not apply a numeric threshold across unrelated stats in unified mode. Hit-chance and minimum-price filters still apply, as does the existing positive individual estimated-edge requirement. Evidence, model intervals and research drilldowns remain available. `rankLegs()` remains the baseline individual ranking, including explicitly labeled saved/live references in category mode. Unified recommendations and the Lab accept only fresh, offered, pregame prices with eligible model estimates.

`candidate-pool.mjs` aggregates completed boards only for the selected book, research season/competition and currently available slate games. Contracts deduplicate by book/game/player/stat/threshold, with the newest observation preferred before filtering. Different stats for one player remain separate candidates; alternate thresholds stay in the search pool as mutually exclusive alternatives. Missing markets are **unknown**, loading and failed markets are **incomplete**, and a completed market without offers is explicitly empty. An incomplete scan never establishes that the full slate has no eligible selections.

**Scan tonight** follows the selected recommendation scope. **Scan all four stats** inside the Lab always loads all four core categories, across unfinished games, through the existing `/api/prop-board` endpoint. `scan-markets.mjs` retains two concurrent market workers, progressive polling and a 90-second deadline per market. A timeout remains incomplete and can be retried. Book/history/slate changes cancel incompatible scans; changing the visible stat does not cancel a four-stat scan. Existing provider caches, refresh cooldowns, shared feed locks, and the server's per-player/season log locks remain in charge of upstream calls. The same NBA history is reused across categories. Live boards still load for manual use, while their prices cannot become pregame recommendations.

Open **Parlay Lab** below Suggested legs. Set sportsbook, stake, return target, exact leg count (1–8), minimum individual hit estimate, boost, candidate cap, and optional existing-slip locks. Its per-book preferences are stored separately in `courtside-parlay-lab-v1`; the existing per-book draft and journal formats remain intact. Lab values are copied to the manual slip only when **Copy legs to slip** is clicked. Nothing submits a wager. `ticket-selections.mjs` handles quote binding when copying: a changed selection set clears the old full-ticket quote and explains why; an identical selection set retains its quote. Price refreshes retain the existing quote-check reminder. The manual sportsbook quote input is unchanged.

### Search and separate objectives

`parlay-optimizer.mjs` is a pure, separately tested module. `parlay-worker.mjs` runs it off the main UI thread. It filters actual candidates, resolves locks to their newest available observations, rejects stale/in-play/unsupported/filtered locks, removes locked player/stat alternatives, and caps the remaining candidate pool (default 80; configurable 1–240). A lock is additional to that unlocked-candidate cap. No price or player probability is generated to fill missing data.

The deterministic **multi-objective beam search** expands combinations in canonical contract order, so selection permutations cannot create duplicate tickets. Each intermediate layer retains at most 160 states by round-robin selection from four independent orderings: estimated hit product, product of individual lower estimates, partial hypothetical return times hit product, and decimal-price product. The same diversity rule caps the input pool. These are bounded search retention heuristics, not a blended final recommendation score. Conflicting thresholds for a player/stat/game cannot coexist; different stats and multiple selections within a game or across games can. Exact locked selections are retained. With N capped candidates, B beam width and K remaining slots, expansion is bounded by roughly K×B×N states (plus sorting); this avoids enumerating an entire sportsbook board. Small pools with no discarded states are exhaustive within that filtered pool. Larger results are **best found**, never a claim of global optimality or proven infeasibility.

Complete tickets are evaluated and reported separately:

1. Highest estimated hit probability **among tickets meeting the target return**.
2. Highest **hypothetical expected profit**, including clear below-goal status when applicable.
3. Largest product of individual lower model bounds **among tickets meeting the target**, explicitly a conservative heuristic, not a joint credible interval.

Up to three distinct tickets per objective are retained and deduplicated for comparison. The three objective winners appear first. If no generated ticket reaches the goal, the Lab reports the closest found shortfall without relaxing the exact leg count or filters. Insufficient compatible candidates are reported separately. Caps and discarded beam states are included in search metadata. The algorithm evaluates full-ticket payout and probability cost: a larger headline payout does not by itself mean a better expected return.

### Probabilities, quotes and hypothetical return

`joint-probability.mjs` exposes `estimateJointProbability(legs, context)`, returning probability, individual probabilities, model identifier, assumptions, warnings and validation status. The initial identifier is **independence-baseline-v1**, with **unvalidated** status. It multiplies the existing Bayesian individual estimates. It flags repeated games and players but applies no correlation multiplier or pairwise-lift adjustment. Individually calibrated forecasts would not establish calibrated joint probabilities. The unchanged production estimator, its 20/5-game prior strengths, and all current feature/date-cutoff rules remain in `recommendations.py`.

Pricing reuses `parlayPrice()`, `legDecimal()`, `applyProfitBoost()` and `ticketGoal()`. bet365's original decimal precision is preserved. With no exact-ticket quote:

* Combined decimal = product of individual decimal prices.
* Boosted decimal = `1 + (combined decimal - 1) * (1 + boost / 100)`.
* Hypothetical total return = stake × boosted decimal, including the stake.
* Hypothetical expected profit = independent hit estimate × hypothetical return − stake.

The boost applies once to profit. Expected profit is a money-weighted expectation, distinct from hit probability: a more likely ticket can have lower expected profit and vice versa. These calculations do **not** establish verified positive EV or historical profitability. Same-game dependency affects both actual joint outcomes and the book's quote.

An entered actual quote is used only when its book and exact contract set match the evaluated ticket, regardless of selection order, and the slip has not marked that quote for rechecking. Otherwise the result stays hypothetical. An exact quoted result displays its quoted return and probability-based expected profit separately from the multiplied-price hypothetical return; the highest-hypothetical-profit objective continues comparing multiplied-price estimates consistently. Even an actual quote does not validate the baseline joint probability or establish positive EV. No SGP quote API has been added.

Each comparison shows all legs and their individual price, estimate, lower bound and evidence; independent hit product; return and expected profit with pricing basis; correlation warnings; and the oldest price check. Settings, source observations, freshness, quotes or locked-slip changes invalidate generated results. Copying an unlocked comparison without a quote keeps the other alternatives available. Copying rechecks the selected contracts against the current eligible pool and refuses expired, started, changed or missing offers. Refresh/scan again after a price expires. Feed outages leave missing markets incomplete rather than fabricating alternatives.

### Validation and next dependency models

Run `.venv/bin/python -m unittest discover -s tests` and `node --test tests/test_*.mjs`. New suites cover four-stat aggregation, distinct missing/empty states, stale/live exclusion, deduplication, bounded scans/cancellation, all exact leg counts, locks/conflicts, same-player and same-game combinations, precision/boost/profit math, exact-quote binding, infeasible goals, deterministic bounded output, and a brute-force oracle on a small synthetic pool. Existing Bayesian, walk-forward, provider, manual pricing, journal and final-settlement tests remain applicable. Synthetic inputs are used only in automated tests, never as displayed sportsbook offers.

Known limits: the same individual season blend is used, so injuries, availability, rotation changes and within-game conditional estimates are still absent. Searches over capped pools are approximate. Lower-bound multiplication is not calibrated joint uncertainty. Actual SGP prices may differ materially from individual-price multiplication. Neither the historical probability backtest nor these synthetic optimizer tests establish historical parlay returns.

Next, build a chronological game-level evaluation dataset from the existing archived **pregame** forecasts/prices and final NBA results, retaining source timestamps and the exact ticket-selection policy. Freeze development/holdout periods and account for market/availability selection. Compare the independence baseline with shrinkage-based historical dependency models and game-level simulations that share minutes, usage, pace and team outcomes. Treat pairwise association as exploratory evidence, not a sufficient multi-leg joint distribution. Validate joint calibration and proper scores by leg count, repeated player, repeated game and season phase, using game/date blocks for uncertainty. Evaluate monetary results only where actual archived offered prices or exact SGP quotes exist. A future model can implement the joint-estimator interface (also injectable into the pure optimizer); it must retain assumptions/validation metadata and pass chronological holdout checks before production promotion.

Implementation files for this extension:

* Created: `web/candidate-pool.mjs`, `web/scan-markets.mjs`, `web/joint-probability.mjs`, `web/parlay-optimizer.mjs`, `web/parlay-worker.mjs`, `web/parlay-lab.js`, `web/ticket-selections.mjs`.
* Modified: `web/points.js`, `web/index.html`, `web/style.css`, `README.md`.
* Added tests: `tests/parlay-fixtures.mjs`, `tests/test_candidate_pool.mjs`, `tests/test_scan_markets.mjs`, `tests/test_parlay_optimizer.mjs`, `tests/test_ticket_selections.mjs`, `tests/test_parlay_lab.mjs`.
* No backend/API/production Bayesian parameter changes. The archived 2024–25 development and 2025–26 holdout replay reproduced the existing settings, model selection, forecasts, scores and comparison results exactly (`.cache/parlay-regression-backtest/results.json`).

Validation on 2026-10-22: **109 Python + 80 JavaScript tests passed (189 total)**. The full cached historical replay reproduced holdout blend Brier **0.0859864181100275** and all prior report comparisons exactly. Real-feed browser checks covered an eight-market complete scan, six-leg generation/comparison/copy, per-book draft separation, locked exact-ticket quotes, 70% profit boosts, and explicit quote invalidation after changing selections. Browser QA used the isolated `localhost` draft and did not log wagers.

## Historical joint-probability research (offline)

The completed study is in `reports/joint-probability-2025-26/report.html`, with `results.json`, `scores.csv`, `calibration.csv`, `dependency-analysis.csv`, static calibration/comparison figures, frozen model JSON files, deterministic compressed ticket/residual/prediction archives, and `verification.json`. **Production remains `independence-baseline-v1`.** No sportsbook integration, Bayesian production parameter, recommendation, or Parlay Lab control changed.

The held-out 2025–26 sample contains **43,606 generated unique hypothetical combinations**, of which **14,811** were gradable across **1,229 games, 164 dates and 379 players**. The other **28,795** remain ungradable in the archive; they were not counted as losses. Historical active rosters and injury reports are unavailable. Candidate membership uses the last strictly earlier known team, at least 10 earlier appearances, at least 20 mean minutes over the latest 10, history no older than 240 days, and a 30-day in-season inactivity proxy with offseason grace. Today's actual participant list does not choose candidates. Consequently these complete-case scores are conditional on every selected player appearing, and availability-related selection remains a major limitation.

Ticket generation is fixed before holdout evaluation. Use the union of the supported PTS/REB/AST/FG3M milestones. At each 60/70/80% minimum, choose the highest threshold per player/stat meeting the floor with estimated probability at most 95%. No historical price, edge, payout target or eventual outcome chooses a contract. Each date samples 2–8 legs in five strata: same-player stats, distinct teammates, distinct opponents, one selection from each of distinct games, and mixed-category/multi-game tickets. There are two deterministic draws per date/floor/size/stratum, increased to six for six/seven legs, using seed **20261022** and stable condition-specific hashes. Mixed tickets use `min(legs, 4)` categories and repeat a player when size permits. Impossible strata are skipped, never filled with fabricated contracts. Identical tickets merge across floors/strata and keep their memberships. All forecasts for a date precede every outcome update for that date.

The unchanged production `posterior_parameters()` and `role_context()` supply individual estimates, preserving the 20-game prior and 5-game changed-role cap. 2023–24 supplies context. Within 2024–25, dates before **2025-01-15** fit models and later dates choose regularization using equal-weight six/seven-leg Brier. Full-development refits and their source/artifact hashes are saved before evaluating 2025–26. The CLI rejects changed computation or model artifacts after freezing and refuses another development fit after a holdout result exists.

Four approaches are compared on exactly the same tickets:

* **Independence:** unchanged individual probability multiplication.
* **Historical dependency (`historical-dependency-v1`):** ridge-regularized offset logistic regression with 23 pregame features, including player/game relationships, category mix, individual probabilities, relative threshold difficulty, earlier minutes, and an earlier shot-opportunity proxy. This proxy is `(FGA + 0.44 × FTA + TOV) / minutes`, not official usage percentage. Training dates receive equal total weight. Selected ridge: **0.001**.
* **Calibration-only control (`calibrated-independence-v1`):** the same method with only baseline logit and leg count, so an overall bias correction is not mistaken for dependency modelling. Selected ridge: **0.0001**.
* **Game simulation (`game-simulation-v1`):** hierarchical player/team/game Gaussian latent performance, estimated from earlier randomized rank residuals. Positive-semidefinite covariance components and development-selected shrinkage define a valid copula; 8,192 antithetic draws estimate milestone joint outcomes while retaining the individual marginals. Selected shrinkage: **0.25**. It produces milestone outcomes, not validated full box scores or injury/minutes simulations. Rank scores use local differences of smoothed milestone survival estimates, not a separately validated complete count distribution. Shared positive-variance factors restrict negative same-stat opponent dependence.

| Held-out group | Tickets | Independence Brier | Historical logistic | Game simulation |
| --- | ---: | ---: | ---: | ---: |
| Overall | 14,811 | 0.199258 | **0.196725** | 0.199188 |
| Six legs | 2,799 | 0.175726 | **0.173370** | 0.175696 |
| Seven legs | 2,064 | 0.142835 | **0.140991** | 0.143161 |

Historical-logistic Brier differences versus independence are **−0.002533 overall**, **−0.002357 for six legs**, and **−0.001844 for seven**. Their paired 95% two-week block intervals are respectively **[−0.003440, −0.001705]**, **[−0.004326, −0.000240]**, and **[−0.003136, −0.000348]**. Log loss also improves. The six/seven combined improvement survives the four-week block sensitivity check. Against the calibration-only control, the historical model improves overall and for six legs, while the separate seven-leg interval includes zero. Overall binned calibration error is **0.012456 versus 0.009933** for independence, so better proper scores do not imply uniformly better calibration. Eight-leg and pure cross-game gains are uncertain. The game simulation has no clear overall benefit and is worse for seven legs in the primary run; finite-draw numerical error further limits small-effect interpretation.

Dependency analysis deduplicates observed contract pairs and reports smoothed P(A), P(B), P(A∩B), P(A)P(B), lift, P(B|A), Bayesian mean marginal products, and week-block uncertainty. Groupings cover player/team/opponent/game relationships, stat pairs, minimum probability, relative difficulty, earlier minutes and opportunity proxy. Same-player pooled lift is approximately **1.049 in development and 1.050 in holdout**; broad teammate/opponent/cross-game associations are small relative to the predeclared ±1 percentage-point joint-association band. Pooled lift can reflect heterogeneous probabilities and selection as well as dependence. It never directly determines multi-leg forecasts. Cells lacking 100 pairs, 10 dates or 6 observed weeks are not classified.

Uncertainty resamples **two consecutive calendar weeks**, keeping shared-date/game/player tickets together; four-week sensitivity is included. These approximate intervals condition on fitted models and do not cover all fitting or availability uncertainty. Subgroups overlap and are exploratory without multiple-comparison correction. One held-out season, final/revised historical data, missing availability and synthetic selection prevent claims of live optimizer performance or betting profitability. The doubled-draw/second-seed check changes simulation probabilities by about **0.00329 on average**, underscoring its experimental status.

**Decision:** keep the live independence baseline. The historical logistic model merits a separately frozen follow-up and forward shadow evaluation, especially on same-player/same-game tickets; the current simulation does not justify promotion. Next, test another untouched season/forward sample and actual offered-market availability, validate conditional joint calibration by ticket type, and archive exact SGP quotes before monetary evaluation. Neither model is silently enabled in the app.

Reproduction (the app's existing environment already includes NumPy; Matplotlib is for static plots only):

```sh
.venv/bin/python -m pip install -r requirements-research.txt
.venv/bin/python joint_backtest.py --stage development
.venv/bin/python joint_backtest.py --stage holdout
.venv/bin/python verify_individual_backtest.py
.venv/bin/python -m unittest discover -s tests
node --test tests/test_*.mjs
```

On an already completed output directory, rerun only `--stage holdout` to reproduce its frozen evaluation. To reproduce the full development/holdout process afresh, use the same new destination for both stages, for example `--output .cache/joint-reproduction`. No outcome-based tuning is performed by a repeat run. A later tuned investigation must use a separate output and be labeled exploratory relative to this holdout. Plotting can alternatively use an isolated `matplotlib` installation under `.cache/joint-plot-deps`; model fitting uses the existing NumPy installation.

The full holdout rerun reproduced all forecasts, scores, calibration-control comparisons, block sensitivity and the prediction archive SHA-256 exactly. The existing individual backtest also reproduced its prior model selection, forecasts, scores and comparisons exactly; holdout Brier remains **0.0859864181100275**. Its served web report was restored byte-for-byte afterward. All 12 protected production/source files match the initial hashes.

Research files created: `joint_data.py`, `joint_models.py`, `joint_evaluation.py`, `joint_backtest.py`, `joint_report.py`, `verify_individual_backtest.py`, `requirements-research.txt`, and `tests/test_joint_research.py`. Only this README is modified outside the new research files and report artifacts. The explicit offline interface is `joint_models.estimate_joint_probability(legs, {'model': load_model(path)})`, returning probability, individual estimates, version, validation status, assumptions and warnings. It is not imported by the server or production frontend.

Final validation: **127 Python tests + 80 JavaScript tests = 207 passed**. The report audit also verifies every held-out joint outcome against its constituent results, every feature cutoff against its forecast date, probability bounds, and matching score/calibration denominators. `completion.json` lists new/modified source files, hashes, test totals and report artifacts; `verification.json` records exact reproduction and protected-production checks.

## Automated forward shadow validation

The research pipeline now collects during **normal Parlay Lab generation**. Open [the local dashboard](http://127.0.0.1:8766/shadow-validation.html), or use **Shadow validation** in the top navigation. Reload the builder once after upgrading. Collection needs a running server; background grading then continues without an open browser and resumes after restart. A generation with no complete tickets has nothing to archive.

The active estimator remains `season-blend-v1` with its existing 20/5 pseudo-game settings. Live optimization still uses `independence-baseline-v1`. `historical-dependency-v1` is a frozen research prediction only; it neither filters nor ranks live suggestions. The fitted artifact SHA-256 is `5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18`. The loader pins the artifact and original feature/model/estimator source hashes. No current outcomes retrain it.

Architecture and the limitations declared before implementation are in [docs/shadow-validation-architecture.md](docs/shadow-validation-architecture.md). `shadow_history.py` recovers auxiliary fields from already archived official NBA history with exact player/game/date/team/stat/minute agreement and source hashes, without network calls or production-cache mutation. `shadow_service.py` connects existing server boards and NBA caches to `shadow_models.py`, `shadow_forecasts.py`, `shadow_settlement.py`, and `shadow_evaluation.py`. The server uses the existing final NBA loader, cache locks and rate serialization. There is no second statistics ingestion service. The existing PlayerGameLog response additionally retains FGA/FTA/TOV auxiliary metadata; normalized games and all production model inputs are unchanged.

### Collection and schema

`data/shadow_forecasts.sqlite3` is separate from individual forecasts and actual bets. Override with `COURTSIDE_SHADOW_DB`. WAL mode, busy timeouts and immediate write transactions support simultaneous collection requests. Tables:

| Table | Purpose |
| --- | --- |
| `contexts` | Immutable server-captured price/marginal/history provenance and full feature inputs, coverage, source hashes and UTC capture time |
| `forecasts` | Content-addressed immutable ticket snapshots, eligibility reasons, independent/dependency estimates, payout provenance and current grading state |
| `memberships` | Generation, displayed/objective/sample/quoted-slip membership and objective names; multiple memberships are retained |
| `generations` | Durable collection receipts, duplicate counts and cap exclusions |
| `quotes` | Immutable user-entered exact-contract/book quotes, server receipt time, odds, stake, boost and source |
| `final_games` | Durable cached NBA final box scores, shared across shadow tickets and restarts |
| `settlement_events` | Append-only original grades and outcome/statistic corrections |

Groups A/B/C archive every displayed complete alternative, each of the three objective winners, and up to 12 additional complete evaluated combinations. Sampling is deterministic bottom-hash selection **after** production results are fixed; intermediate beam states are never archived. It is a sample of the bounded optimizer search, not a random sample of every possible parlay. The exact production outputs were compared against a captured pre-instrumentation run. Group and objective membership is reported by the local browser worker; numerical inputs, eligibility and prediction timing are verified by the server against its captured trusted boards and cached histories.

Stable canonical identities use sorted book/game/player/stat/target contracts, matching the frontend byte for byte. Equal prediction snapshots suppress duplicates and merge memberships. Changed prices, probabilities, features, settings or code produce distinct snapshots. Earliest valid pregame forecast per canonical ticket/book/slate is primary; later snapshots are retained separately. The snapshot hash excludes receipt time and membership. Full feature references, source timestamps/hashes and model/code hashes make each record reproducible. UTC prediction time is the actual server scoring completion time. All predictions must finish before earliest tipoff. Browser timestamps or flags alone never establish eligibility.

The server checks offered fresh prices, game state, model readiness, exact client/server snapshot agreement and the original posterior reconstructed from strictly earlier NBA history. Invalid attempts remain diagnostic and do not enter primary metrics. Both server market coverage and browser-visible coverage are stored; a scan is complete only when both agree all scheduled core markets are loaded. Collection failures leave the live Lab usable and show a research warning; the client reports success only after a durable receipt. Generation/capture is asynchronous in the browser. Collection itself completes transactionally within the archive request so there is no falsely acknowledged volatile archive queue.

### Model coverage and quotes

The frozen logistic model reproduces the original 23 feature transforms, standardization, baseline-logit offset and Frechet bounds. It supports 2–8 core-stat legs and needs recent minutes, difficulty and shooting-opportunity inputs from ten strictly earlier appearances. Old NBA cache files lack FGA/FTA. Exact matches in the already existing official NBA research archives can supply those missing fields, with file hash and fetch time recorded. When neither source supplies matching inputs, dependency predictions remain explicitly unavailable until normal history refresh supplies them. No zero proxy or independence fallback is labelled as a dependency prediction. Missing-history reasons, domain warnings and failures are archived. Single-leg tickets have only model A. Tickets with fewer than ten earlier appearances, recent minutes below 20, probabilities outside .60–.95 or a changed latest historical team are outside the original generator domain; if features exist, their dependency predictions are retained descriptively but excluded from the primary paired comparison. Historical roster/injury/lineup coverage and new-season distribution shift remain limitations.

Entering a manual full-ticket quote captures an exact-book/contract quote event after a short input debounce, using the server's receipt time. It also attempts a separate pregame quoted-slip forecast. Existing quote/selection-clearing behaviour is preserved; quotes never migrate to changed contracts. Changing stake or boost requires re-entering the quote for a new research quote; it does not silently advance the old quote's timestamp. Legacy saved quote text is not assigned a fabricated original entry time after reload.

Products of individual prices and their boosted returns remain explicitly hypothetical. Break-even and estimated expected profits are calculated **only** when an exact fresh pregame quote matches stake, boost and contracts. The quote-value cohort uses the earliest eligible *quoted* snapshot per ticket/book/slate, separately from the primary probability cohort. Later quotes never backdate or overwrite earlier predictions. Quotes are user-entered, not provider-verified; boost eligibility/caps remain the user's responsibility. The dashboard's confirmed realized returns use manually recorded settlements from actual logged wagers; automatic calculated payouts and all shadow tickets are excluded from confirmed returns.

### Grading and evaluation

Every 180 seconds, unresolved eligible forecasts are checked through the existing NBA final-result loader. Final boxes are retained in SQLite; cached finals are rechecked every six hours for seven days after prediction for corrections. Pending records resume from the database on restart. States are `pending`, `won`, `lost`, `ungradable`, `awaiting_data`, and `review_required`. All games must finish before assigning a complete outcome. Confirmed misses are losses only when all participation and required data are known. DNP/missing appearance is ungradable; absent boxes or missing final statistics await data; identification mismatch needs review; explicit cancelled/postponed games are ungradable. This research policy is conditional on participation and is separate from sportsbook void/settlement rules. NBA failures retry, and the dashboard exposes service errors and settlement delays.

Primary paired metrics use exactly the same primary, eligible, in-domain, fully graded tickets with both predictions. Reports include Brier, clipped log loss, fixed decile calibration with counts, mean predictions, actual hit rates, games/dates/successes and the requested size/book/dependency/objective/group/marginal-threshold/scan cohorts. Six/seven-leg results are separate. Confidence intervals resample **paired two-week calendar blocks merged by shared games and multi-date tickets**. At least 30 tickets and six independent merged blocks are required; many overlapping tickets cannot manufacture sample size. Cohorts overlap and are descriptive; no automatic superiority declaration, model promotion or profitability claim is made from lower Brier alone.

Four distinct questions remain separate: individual milestone calibration; joint-ticket calibration; estimated betting value at an actual sportsbook quote; realized profit on an actually placed and settled wager.

### Controls, verification, backups and recovery

Set environment variables before starting `server.py` (defaults shown):

```
COURTSIDE_SHADOW_SAMPLE=12              # 0–100 additional complete tickets per generation
COURTSIDE_SHADOW_DAILY_LIMIT=10000      # 1–100000 new snapshots per UTC day
COURTSIDE_SHADOW_SETTLEMENT_SECONDS=180 # 60–86400
COURTSIDE_SHADOW_EVALUATION_SECONDS=60  # 10–86400; report cache interval
COURTSIDE_SHADOW_RETENTION_DAYS=0       # disabled; no automatic deletion
```

Opt-in retention removes only old nonprimary ineligible diagnostics with no settlement audit events. Primary forecasts, valid movement snapshots, contexts, quotes and event history are preserved. Contexts are intentionally retained for reproduction, so disk use should be monitored. Cap exclusions are visible in receipts/dashboard; raising caps is an explicit operator choice.

To verify collection, scan the four core markets, open Parlay Lab and generate. Its research status gives new/duplicate/eligible/unavailable counts. Open `/shadow-validation.html` to see receipts and model coverage. Poll `GET /api/shadow/report` or inspect SQLite read-only. A repeat with identical inputs should increase duplicate suppression without adding a primary ticket. Actual quote entry creates quote events and, when eligible, a quoted snapshot. No backfilled historical forecast is counted as prospective evidence. Future outcomes are not fabricated to populate the dashboard.

Run `.venv/bin/python -m unittest discover -s tests` and `node --test tests/test_*.mjs`. Frozen computation protection is recorded in `docs/shadow-protected-sources.json`. Reproduce the individual experiment with `.venv/bin/python verify_individual_backtest.py`; reproduce the frozen joint holdout with `.venv/bin/python joint_backtest.py --stage holdout`. This does not refit the artifact. Research plot generation needs the optional research dependencies described above.

Use SQLite's online backup API while the server is running, rather than copying only the `.sqlite3` file and omitting WAL transactions:

```
.venv/bin/python - <<'PY'
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
Path('backups').mkdir(exist_ok=True)
destination = 'backups/shadow-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.sqlite3'
with sqlite3.connect('data/shadow_forecasts.sqlite3') as source:
    with sqlite3.connect(destination) as target:
        source.backup(target)
print(destination)
PY
```

Back up frozen model/research source artifacts alongside the database. To recover, stop the local server, restore a verified database backup (preserve any damaged DB/WAL/SHM files for diagnosis), then restart with the same `COURTSIDE_SHADOW_DB`. Run `PRAGMA integrity_check` on the restored copy. Pending grading resumes; immutable source/model hashes identify the original implementation. Never erase the archive to fix a transient NBA error. The existing `data/bets.sqlite3` remains a separate journal and is not modified by this system.

### Backdated bets

Already-placed tickets can be imported through `POST /api/bets/import` using `JournalStore` in `historical_bets.py`. Supply a UUID `requestId`, `placedOn` as a past/local date, book, stake, boost, actual full-ticket quote, exact game/player/milestone selections and, when known, the result and actual return. This records a historical journal entry only: it creates no prospective forecast and places no wager. Individual odds may remain unknown when the full-ticket quote is supplied; they display as “Individual odds not recorded.” Do not substitute later market prices for the original prices.

The journal shows the original date with a backdated label and retains the actual insertion timestamp and an audit event. Unknown placement/settlement times are not invented. User-reported settled returns override the calculated potential return without rewriting the original quote or boost. Pending imports can use existing automatic NBA grading; user-entered settlements remain protected. Repeating the same import request ID is idempotent. This adds an import API; the regular live-slip logging flow is unchanged.

### Dependency coverage diagnostics and audit

The [diagnostic audit](reports/shadow-validation/audit/report.md) explains the original 54-snapshot exclusions, exact feature parity and conservative support corrections. Reproduce its frozen-input JSON/CSV results with `.venv/bin/python shadow_audit.py`; its consistent `input-snapshot.sqlite3` is read-only to the audit. Original predictions and primary flags are not rewritten.

The dashboard's **Dependency Model Coverage** section distinguishes numerical availability from checked research support, and snapshots from earliest primary tickets. Six/seven-leg and book coverage always include numerators/denominators; 0/0 means unobserved. Reason counts and relationship cohorts overlap. Download `/api/shadow/diagnostics.csv` for current identifier/structure/reason details without actual betting amounts or journal data.

`historical-generator-support-v2` enforces original sizes/stats/target grids, cohort thresholds, known history age/activity restrictions and original sampling families. It is a conservative audit-time correction derived from pre-holdout research source, not permission to broaden the model. Missing season-opening information leaves prior-only inactivity support unverified when necessary. All such cases are excluded from paired comparisons; the model can still return a numerical research prediction. Missing data, feature transform errors, model integrity/loading failures, model-evaluation failures, unsupported research structures and pending settlement are separate categories. A later feature recovery does not replace an unavailable earliest primary forecast. Ordinary production rankings continue to use the unchanged Bayesian marginals and independence estimator.

### Separate expanded dependency experiment

[Expanded research report](reports/joint-probability-expanded/report.html) and [reproduction instructions](reports/joint-probability-expanded/completion.md) describe `historical-dependency-expanded-v1`. The isolated `expanded_*.py` modules reuse unchanged Bayesian marginals, earlier minute/team history, explicit missing-season indicators, broader deterministic synthetic sampling and selected dated official transactions. The original model and support policy remain unchanged.

The candidate was selected only within 2024–25 and frozen before its expanded 2025–26 comparison. That historical season was already inspected and is not new independent validation. Existing-archive C scores are separate retrospective diagnostics. The server, optimizer and forward dashboard do not import or activate this candidate. Any prospective phase requires review and new captures after separate activation.

Reproduce with `.venv/bin/python expanded_research.py --stage all`, then follow `completion.md` for original replay, tests and `.venv/bin/python verify_expanded_research.py`. The existing frozen artifact is reused; development refuses to retune it. No historical odds, missing appearances or original shadow predictions are fabricated.

### Three-model prospective shadow pilot

The authorized research-only pilot adds newly captured `historical-dependency-expanded-v1` (C) and the deterministic `hybrid-dependency-v1` (H), alongside unchanged independence (A) and original dependency (B). The earlier expanded study remains a separate, frozen retrospective experiment. Its activation flags describe that study; the new pilot's versioned activation record controls forward collection. Production recommendations, Bayesian parameters, Parlay Lab selection/sampling, odds, betslip and grading are unchanged.

See [pilot completion](reports/shadow-validation/three-model-pilot/completion.md), [model manifest](reports/shadow-validation/three-model-pilot/model-manifest.json), [immutable hybrid policy](reports/shadow-validation/three-model-pilot/hybrid-policy.json), and [verification](reports/shadow-validation/three-model-pilot/verification.json). The actual collection start in UTC is recorded in `activation.json` in the same directory; only contexts captured after that start can produce pilot forecasts. None of the 54 older snapshots are populated with C/H or treated as prospective pilot evidence.

B's frozen artifact SHA-256 is `5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18`; C's is `3bf9713c2a2d0f808d76eb4d2a40d7c29f190e5702c2efc330226fa55e8318e0`. H uses `support-first-v1`, policy SHA-256 `005f442025358e51d7471c618bf5a5c8f33f18d6737e3b7b591911cfe68a4d50`. H selects B when B is supported and valid, otherwise C when C is supported and valid, otherwise A. It never averages or chooses the highest probability. No parameters were refitted or chosen using shadow outcomes. Hash/schema/loading failures disable that dependency model and record the cause, while the other model and explicit H fallback remain available.

New v2 contexts preserve C's full-history role/count/minute summaries through the existing `expanded_features.context_leg` adapter, using the same timestamped cached inputs and original marginals as B. New v2 forecast payloads contain `models.A/B/C/H`, common snapshot SHA-256/context ID/prediction time, model/expected hashes, feature references, support statuses, exact exclusion reasons and hybrid selection metadata. B/C are withheld outside their respective frozen support. The legacy B adapter is untouched for existing v1 contexts. Original support policy remains `historical-generator-support-v2`, including the 20-minute/ten-appearance/.60–.95/grid/history/activity/structure restrictions. C retains the separate five-minute/five-appearance/365-day/.60–.95/core-grid rules and exact missing-season indicators from its frozen experiment; missing source data is never assumed to be an empty season.

The additive `pilot_commits` table records a durable post-forecast-transaction acknowledgement with the earliest tipoff and pregame eligibility. A forecast must have both its prediction and verified durable commit before earliest tipoff. Only then can it be primary. Missing receipts after a crash are excluded permanently; retries cannot manufacture a historical commit timestamp. Earliest canonical ticket/book/slate primacy is retained across the pilot boundary, so a later C/H capture never replaces an older primary. Historical payloads, timestamps, memberships, quotes and settlement audit events are retained. Existing old read-only audit databases remain readable without migration.

The existing [shadow dashboard](http://127.0.0.1:8766/shadow-validation.html#pilot-title) now has **Prospective Model Comparison**: numerical/support/eligible/settled coverage with explicit denominators; four-model scores; all six exact paired comparisons; probability-bin calibration; original-supported/common-four, expanded-only/common-A/C/H, outside-both/A/H, all eligible and unknown/unavailable cohorts; sizes 2–8; six/seven emphasis; book, stat mix, sampling, player/game count and role/team-change breakdowns. Per-model n may differ in the all-ticket table; only paired rows compare identical outcomes and populations. Exact full-ticket quotes yield expected profit for every available model using the same boosted return; these estimates remain separate from calibration and verified actual wager returns.

Pilot uncertainty conservatively unions two-week blocks across **all shared players, games and dates**, including tickets spanning multiple dates. These full-population blocks are retained when reporting subsets. The old minimum of 30 tickets and six effective blocks remains. Repeated NBA players may connect the entire season into one block, in which case confidence intervals remain unavailable. There is no automatic superiority label or model promotion. Known support means a frozen research domain, not demonstrated live calibration.

To confirm normal collection: scan the core markets for a future game, generate a complete Parlay Lab ticket and check the research receipt. Refresh the dashboard. Its new pilot snapshot/primary counts should increase for new identities, with B/C availability and H selection shown. Repeating identical inputs should be suppressed. `/api/shadow/report` exposes `prospectiveComparison` and integrity warnings. A read-only SQL check is:

```sql
SELECT f.id, f.predicted_at, f.is_primary, c.committed_at, c.earliest_tipoff, c.eligible,
       json_extract(f.payload,'$.models.H.selectedModel') AS hybrid_selected
FROM forecasts AS f JOIN pilot_commits AS c ON c.forecast_id=f.id
ORDER BY f.predicted_at DESC LIMIT 10;
```

The normal existing background settler supplies one shared outcome, never a model-specific result. All relevant games must finish; missing/DNP appearances remain ungradable, missing totals await data, and review/correction events are preserved. Keep the local server running. New pilot coverage can legitimately be 0/0 until normal future-game generation occurs; synthetic verification is isolated in temporary databases.

Reproduce full checks with `.venv/bin/python -m unittest discover -s tests`, `node --test tests/test_*.mjs`, and the replay commands in the pilot completion report, then `.venv/bin/python verify_shadow_pilot.py`. The earlier expanded verifier's all-shadow-source baseline describes its original completion; authorized pilot-only source changes are documented and verified against a new baseline without changing frozen math or production hashes.

### Fully automated pregame shadow collection

The backend now discovers the current America/Toronto slate, scans FanDuel and bet365 PTS/REB/AST/FG3M through the existing feeds, calls the unchanged JavaScript optimizer through Node, and archives/settles research without opening a browser. [Automated Research Collection](http://127.0.0.1:8766/shadow-validation.html#automation-title) shows health, coverage, execution history and controls. [Completion](reports/automated-shadow-research/completion.md), [architecture/operations](reports/automated-shadow-research/architecture.md), [persisted configuration](reports/automated-shadow-research/scheduler-config.json) and [verification](reports/automated-shadow-research/verification.json) document the rollout.

Defaults are 4h/2h/30m before each game's tipoff, a 20-minute grace, 90-second minimum lead, two market workers, at most three attempts with exponential backoff, and 240 distinct automatic snapshots per Eastern slate day. Research settings are $25 CAD/$200 target, six and seven legs, minimum hit 70%, minimum individual decimal 1.20, positive individual estimated edge, 0% boost, pool 80 and beam 160. They are independent of your manual betslip. Scheduled late games remain eligible after earlier games begin. Missing/stale/unmatched markets are visibly incomplete and no sportsbook prices are substituted or fabricated.

A persistent SQLite lease prevents competing backend processes from executing the same research. Immutable configuration versions, per-window runs, market progress, attempt receipts and errors survive restarts. Four-model forecasts use the existing pre-tipoff durable-commit gate and unchanged frozen support/hybrid policy. Automatic, manual-builder and legacy origins are evaluated separately before an explicitly descriptive combined view; trigger/sample/diversity metadata is retained. Existing NBA settlement runs without a browser. No automated wager, betslip change or sportsbook full-ticket quote is created.

The installed macOS login service `com.courtside.nba-research` starts this backend at login and restarts it after failure. It requires an **awake, logged-in Mac with network access**; it does not collect while asleep/offline and does not reconstruct missed pregame windows. The API credential still comes from the existing server lookup, without a key in the LaunchAgent or reports. Disable collection, change research JSON or queue a test in the dashboard. To stop the entire service, follow architecture.md; disabling research leaves normal app access and settlement running.

The isolated full dry-run produced 12 synthetic temporary-DB forecasts and verified both books, all four categories, six/seven optimization, four-model archiving, duplicate suppression, settlement and dashboard counts. The real pregame operator check then loaded all eight DEN–OKC book/category markets and committed 40 real six/seven-leg forecasts before tipoff, with no browser interaction. Original B was correctly withheld outside its frozen support; A/C/H were available. The 54 earlier snapshots and nine existing journal payloads remain untouched. All returns remain hypothetical without an exact full-ticket sportsbook quote and verified actual wager settlement.

Reproduce the isolated verification using `.venv/bin/python verify_automated_research.py --stage dry-run`; it never writes synthetic forecasts to the real archive. Run `.venv/bin/python -m unittest discover -s tests` and `node --test tests/test_*.mjs`, the historical replays documented in completion.md, then `.venv/bin/python verify_automated_research.py --stage verify`. Installation defaults disabled; this authorized rollout enabled the persisted scheduler after successful checks. Keep the SQLite database, scheduler configuration, frozen artifacts and source hashes together in consistent backups.

### Model Learning & Health

Open `/model-health.html` (linked from Builder and Shadow validation). `GET /api/model-health` serves a persisted cached evaluation; requests never run an evaluation or retrain a model. The dashboard shows production and frozen model integrity, individual calibration, identical-ticket A/B/C/H comparisons, separate manual exact/minutes cohorts, drift diagnostics, research readiness and exact quote/compatibility evidence. Research candidates never become production automatically.

`model_registry.py` records eight pinned versions from `docs/model-health-models.json`. Registry entries are append-only and distinguish production, frozen-shadow, research-candidate and retired status. Missing/corrupted files report integrity failure; neither artifacts nor status are silently replaced. Unknown model creation/training fields stay unknown.

The existing `data/forecasts.sqlite3` receives additive `mh_*` tables and `model_registry`; its immutable `forecasts` rows remain intact. A restart-safe rowid cursor ingests at most 10,000 source rows per idle invocation, checking a soft two-second budget after each 2,000-row batch. Each canonical book/player/game/stat/threshold/model-policy uses the earliest pregame snapshot. One deterministic threshold nearest 80% is selected per player/game/stat/book/policy for headline scores, independently of results. Other thresholds and books overlap and remain descriptive. Future model policies are retained separately; production headline monitoring uses its pinned source/version only.

Individual grading reuses the existing NBA final-box grader and cached results, with at most one missing-game NBA fallback request per idle invocation, no earlier than three hours after tipoff and at most hourly per game. DNP/missing appearances are ungradable; missing statistics await data. Corrected cached finals update monitoring outcomes without changing archived forecasts. Four-model evaluation retains the original durable pre-tipoff receipt, frozen support/hybrid gate and paired cohort/uncertainty functions; no old predictions are backfilled.

The existing research scheduler's single worker runs monitoring only when due research work has drained and the next planned market window is more than three minutes away. No new daemon, timer or worker pool is added. Evaluation refreshes at most every 15 minutes, plus initial/catch-up refresh, using bounded compact populations (20,000 contracts and 5,000 primary joint tickets). If capped or still catching up, strong alerts are withheld and the limitation is visible. Daily immutable JSON reports run at the first safe idle update after 06:00 America/Toronto; the first daily update each ISO week also emits a weekly summary. Initial/catch-up reports use their real generation time; missing days are not reconstructed. Files live under `reports/model-health/`; `/api/model-health/report?period=<recorded-period>` returns a recorded, allowlisted report. No historical report is overwritten.

Joint-model intervals keep the existing two-week blocks merged by shared players, games and dates. Drift compares disjoint 7/14/30-day prospective windows with their preceding equal-length windows using shared-player/game/date components. Strong detection needs 30 records and 12 effective components per window, plus a one-sided grouped-bootstrap lower limit exceeding a declared material margin: Brier +0.01, log loss +0.02 or absolute calibration gap +0.05. The three endpoints use family alpha 0.05. Floors are conservative investigation policies, not power guarantees. With 12 dates per window, point deterioration may trigger Watch even when shared players prevent a strong conclusion. Historical synthetic scores are context only. Feature PSI uses fixed probability bins/categories and is descriptive; it cannot independently establish predictive drift. The strict dependence policy may prevent strong conclusions for an entire NBA season.

Readiness is informational: insufficient evidence, continue collecting, investigate performance or candidate retraining justified. More records alone do not justify fitting. Human review and a separate versioned study remain necessary. Valid historical quotes are distinct from fresh executable quotes now; pricing ratios are never generalized across tickets. Model-implied EV and manually confirmed actual wager returns are reported separately.

Reproduce with `python -m unittest discover -s tests -p test_model_health.py`, the complete Python/Node suites and `reports/model-health/historical_replay.py`. The two legacy fixed-date scheduler tests can use the existing clock harness `reports/mobile-market-redesign/run_python_tests.py`. See `reports/model-health/completion.md` for schemas, tests, deployment/rollback and statistical limitations. No destructive disk tests, automatic retraining or wagers are part of this system.

## Matchup-adjusted individual milestone research

[Contextual milestone report](reports/contextual-milestones/report.html), [feature definitions](reports/contextual-milestones/feature-definitions.md) and [reproduction instructions](reports/contextual-milestones/reproducibility.md) document an isolated comparison of six regularized logistic corrections against unchanged `season-blend-v1`. Opponent defense/pace/allowed statistics, home/away, rest and recent team form use only dates before each forecast. One baseline-nearest-80% milestone per player/game/stat avoids counting nested thresholds as separate headline evidence; the primary range is baseline ≥70% and <90%.

Two chronological 2024–25 folds select settings before a frozen 2025–26 evaluation. That season was already inspected in earlier research and is explicitly not a fresh holdout. Assists show the most consistent small proper-score improvement beyond calibration-only; points are inconclusive, rebounds are inconsistent in development, and threes worsen on evaluation. Calibration is not uniformly improved. Paired two/four-week and player-cluster intervals are approximate; strict shared-player/game/date overlap leaves one component. This is evidence for further research, not deployment or profitability.

The new `contextual_*.py` modules are offline only. Versioned development parameters and the assists research candidate remain under `reports/contextual-milestones/`; `artifact-review.json` records the mixed evaluation without changing frozen parameters. No production probability, model registry entry, existing shadow experiment, optimizer, scheduler or runtime source is changed. The original historical replay and all four-category Bayesian contract probabilities/outcomes match exactly. Run `contextual_research.py --stage evaluation` to reproduce from the frozen lock; see the reproduction instructions for a clean separate-copy rerun and the full regression suite.

## Pregame expected-minutes and player-role research

[Expected-minutes report](reports/expected-minutes/report.html), [pregame feature audit](reports/expected-minutes/feature-audit.md) and [reproduction instructions](reports/expected-minutes/reproducibility.md) separately evaluate minutes projections and their contribution to PTS/REB/AST/FG3M probabilities. Thirty earlier-history features cover previous/current season minutes, recent averages, variability, team continuity, role changes and available rest. No target-game minutes, final-box injury labels or future lineups enter a forecast. Results are conditional on appearing; DNP risk is not modeled.

Chronological 2023–24 method selection chose a recent-weighted ten-appearance average over simple and ridge/Huber alternatives. It achieved 4.587-minute MAE and 6.044-minute RMSE on the reused 2025–26 evaluation; empirical 80% intervals covered 80.08% of appearances, with mean width 14.92 minutes. Later fixed regression diagnostics performed better than the locked choice, which was not changed after evaluation. Earlier-history minutes forecasts and empirical error distributions feed separately fitted nonlinear milestone corrections, with role-only, calibration-only, point-only, frozen-matchup and context-only controls.

Minutes/role information improves points, rebounds and assists in the fixed baseline 70–90% range, with larger gains for historical role changes. Incremental projection information beyond role-only is smaller and category-dependent. Combined points/assists calibration improves; rebound and threes calibration do not. Threes remain inconclusive against the original Bayesian baseline. Chronological development, grouped paired intervals, per-appearance errors, role results and the previously inspected evaluation limitation are documented in the report.

The `expected_minutes_*.py` modules and frozen research artifacts are offline only. No production probabilities, previous contextual/minutes artifacts, model registry entries or ongoing prospective shadow-validation experiment were activated or changed. Reproduce frozen results with `expected_minutes_research.py --stage evaluation`, then run the study verification and complete regression suite described in the reproduction instructions.

## Sportsbook SGP pricing intelligence

[Pricing research report](reports/sgp-pricing-intelligence/report.html), [methodology](reports/sgp-pricing-intelligence/methodology.md) and [reproduction instructions](reports/sgp-pricing-intelligence/reproducibility.md) describe the saved-quote analysis. Open `/sgp-pricing.html` from Builder or Parlay Lab. It separates individual milestone prices, hypothetical multiplied ticket prices, manually observed exact pre-boost quotes and promotional payouts. It does not change production optimizer payout calculations or estimate executable sportsbook prices.

Parlay Lab now exposes an inline quote field and **Save checked quote**: entering the pre-boost American odds and saving confirms every listed selection was included and checked now. Server-generated book/game/contracts, captured individual prices, timestamp and available model context are attached automatically. The existing feedback/correction workflow remains available. Retries are idempotent, and pending responses cannot overwrite draft edits or attach to a different book. Quotes remain in the append-only compatibility database; new probability/context metadata lives separately in `data/sgp_pricing_context.sqlite3`. Existing wager and shadow payloads are preserved.

The real research snapshot contains three time-aligned, provenance-backed comparisons across two games and one Toronto observation date, with decimal ratios about 0.715, 1.020 and 1.359. Other historical entries retain explicit exclusions. The report groups sportsbook, leg count, player/stat relationships, archived independent probability ranges, compatibility and scheduled phase. Two qualified FanDuel quotes match earlier exact-contract archived probabilities; the bet365 comparison remains unknown. Missing timestamps/probabilities remain unknown; no current model is backfilled into an older quote. Logical implications and observed price contribution are separate, and no universal book rule is inferred. There are no comparable smaller/full-ticket quote pairs yet, so no actual zero-contribution leg is established. Training is deferred for insufficient real data.

The API review found a separately authorized MoviOdds Bet Builder pricing endpoint, but no key is configured and NBA/region support remains unverified. No exact-ticket pricing endpoint was found in the reviewed FanLine Wire or The Odds API v4 references. Manual collection remains active; existing feed quotas/caches are unchanged. No provider authentication bypass, new sportsbook account, automated wager or pricing-model promotion is introduced.

`GET /api/parlay/pricing-intelligence` reads saved records only. `POST /api/parlay/quote` binds a checked-now quote to a completed server-generated ticket. The analysis module is separate from optimization and is never used as an optimizer price source. Run the complete Python/JavaScript/browser regressions and historical replay described in the report to verify the collection workflow and unchanged mathematical models.

## Controlled model challengers

[Challenger report](reports/model-challengers/report.html), [architecture](reports/model-challengers/architecture.md), [eligibility rules](reports/model-challengers/data-eligibility.md), [methodology](reports/model-challengers/methodology.md) and [reproduction instructions](reports/model-challengers/reproducibility.md) document a separate, versioned research CLI. It verifies raw/logical dataset and frozen-baseline hashes, enforces chronological training/selection/evaluation periods, freezes parameters before evaluation, archives paired predictions, and registers completed artifacts through `ModelRegistry` in a separate `reports/model-challengers/registry.sqlite3`. No production registry or app inference path is changed.

The first local run trained five individual/joint candidates and reproduced 97,852 forecasts exactly. Points, assists and joint SGP show lower primary errors in both reused historical evaluation periods; rebounds and threes are mixed. None meets the shadow-review evidence gate: the strict shared-player/game/date graph has one component, so confidence intervals are withheld. Registered research status does not imply demonstrated superiority or approval. All historical periods were previously inspected. Actual sportsbook prices, returns and DNP risk are outside this study.

The entire current prospective season from July 1, 2026 remains reserved indefinitely; there is no automatic release into training. Historical allowlists, identical evaluation cohorts, seeds, source/input/cohort hashes and immutable artifacts make each run auditable. Insufficient training evidence produces readiness output without fitting. A passing evidence gate would only recommend human review. [Manual approval instructions](reports/model-challengers/manual-approval.md) require an explicitly approved new shadow experiment, with separate later approval for any production promotion; there is no activation command and the existing A/B/C/H hybrid remains untouched.

`challenger_runner.py` enforces a single job, one BLAS thread, nice 19, CPU/wall/file limits, and Linux address-space limits. On hoxbox it also requires a verified 25%-CPU/1-GiB systemd scope, healthy idle collection, no due work or near market window, and available host resources. It monitors and interrupts if conditions change. The recorded hoxbox preflight refused work because the existing collector was degraded and idle/resource checks failed. No remote training, scheduler installation, app restart or model activation occurred. Use the reproduction instructions for a future separate research checkout and guarded invocation.


## NBA visual identity and compact presentation

The [visual redesign completion report](reports/visual-redesign/completion.md), [asset source review](reports/visual-redesign/asset-sources.md), [verification](reports/visual-redesign/verification.json) and [screenshots](reports/visual-redesign/screenshots/) document the frontend-only release. Shared vanilla utilities in `web/sports-identity.mjs` provide team marks, exact-ID player portraits, matchup labels, team badges, milestone and odds presentation. Schedule, markets, suggested legs, Parlay Lab, slip, journal and research reuse these identities. The compact mobile accordion/grid, internal milestone scrolling, bottom navigation and desktop sidebar remain in place.

All 30 NBA team IDs resolve, with current aliases, historical references and unknown fallbacks handled explicitly. All 30 current teams use ESPN-hosted logos selected by the user, with neutral badges on failure; 36 licensed historical player portraits remain bundled locally and missing players use initials. This is not an official current-headshot catalogue. [In-app image credits](https://hoxbox.tail2f7cb5.ts.net:9443/media-credits.html) retain authors, licences and source/ID links. ESPN-hosted logos are not described as openly licensed. No NBA CDN assets or server image proxy are introduced.

Local portrait filenames contain their content hash. ESPN logos use cached 128 px image variants. Matchup logos load eagerly, portraits load lazily, image dimensions are reserved and decoded image nodes survive normal view rerenders. Failed assets fall back without retry loops. Existing app-asset versioning and Last-Modified/304 handling are preserved. Run `node --test tests/test_sports_identity.mjs`, the complete Python/Node suites, then the isolated browser checks documented in the completion report. Browser automation covers the iPhone 12 mini viewport and five additional sizes; it does not substitute for a physical iPhone Safari test.

Only presentation files are deployed by this release. Probability models, optimizer and payout mathematics, feed adapters, compatibility rules, research jobs and existing journal/shadow records remain protected by before/after hashes. A saved frontend rollback and unchanged backend PID verify the no-restart deployment.


### ESPN team-logo follow-up

The user selected the MLB app’s ESPN-hosted approach for NBA logos. `web/espn-team-logos.mjs` now maps all 30 stable NBA IDs to the image URLs returned by ESPN’s NBA team feed, delivered through ESPN’s 128 px image resizing service, including GS/NY/NO/SA/UTAH/WSH abbreviation differences. Every logo was checked successfully. The shared identity renderer uses these logos everywhere, with neutral fallbacks on failure or unknown/historical references. The 36 locally credited player portraits are unchanged. ESPN-hosted logos are not described as openly licensed. See [implementation and verification](reports/espn-team-logos/completion.md); this supersedes the earlier four-logo coverage limit and local-only team-image delivery.

### BetSlip Advisor

The expanded slip's **Analyze My Slip** action assesses the existing ticket without changing its selections or exact quote. It loads the selected game's PTS, REB, AST and FG3M markets for the slip's sportsbook through the existing cache/discovery service, then reuses the unchanged exact optimizer for one-leg changes, bounded two-leg searches, and explicit unlocked/full rebuilds. The replacement hit floor does not disqualify existing manually selected legs; fixed originals retain their actual probabilities.

Advisor preferences include the minimum joint-probability improvement, hypothetical return target, replacement floor, available boost and rebuild leg count. Locks remain fixed even in an explicit rebuild; unlock them to replace the entire ticket. A changed boost requires confirmation that the offer is available. Stake never increases automatically. Proposals show the original and proposed probability, hypothetical payout, weakest leg, evidence and compatibility. **Apply This Change** checks the current snapshot, fresh contracts, game and compatibility before changing selections and clearing the old exact quote. Editing the slip or preferences invalidates the analysis. After tipoff, only verified archived pregame evidence is displayed, without replacement recommendations.

The advisor uses `season-blend-v1` marginal estimates and `independence-baseline-v1` only. Multiplied individual prices are hypothetical; an original exact quote never transfers to a changed ticket. Individual posterior intervals are not joint confidence intervals. Accepted, dismissed and no-change interactions are stored separately in `data/betslip_advisor.sqlite3`; feedback is not training data or evidence of improved outcomes. Existing non-core originals such as PRA stay fixed through a conditional adapter: it factors their prices and probabilities outside the unchanged core solver and checks full-ticket compatibility using bounded search partitions. Replacement discovery remains the four core categories. Coverage and timeout messages limit every proof to its evaluated candidate universe.

Details, tests, deployment verification and reproduction instructions: [BetSlip Advisor](reports/betslip-advisor/completion.md), [architecture](reports/betslip-advisor/architecture.md).

## Slate Boost Intelligence

**Boost settings**, beside Tonight’s Games, stores only promotions you explicitly confirm. Enter the sportsbook, named offer, percentage, stake/bonus limits, qualifying **decimal ticket odds**, eligible dates and markets, expiry (Eastern time), usage count, and leg restrictions. The strategy defaults to $25, a $200 minimum total return, 80% individual mean hit probability, and searches of six and seven legs. These are editable strategy settings, not assumed offer terms. No promotions are seeded or renewed automatically.

With an available promotion, a background worker checks remaining pregame matchups without an open browser. It joins scheduled/UI market snapshots, refreshes only missing/stale markets through the existing adapters, and reuses the unchanged exact SGP optimizer. Boosts and bonus caps enter the payout constraint before searching. A green FanDuel or red 365 banner sits immediately above the leading matchup tile. Opening it shows the complete ticket, independence estimate, evidence/compatibility limits, freshness and hypothetical payouts. Missing markets and search time limits prevent full-slate proof claims.

**Copy to Slip** rechecks schedule, prices, model evidence and compatibility before explicitly replacing the selected book’s draft; previous quotes clear. A capped promotion uses an effective percentage for the copied ticket so the unchanged slip/log arithmetic respects its cap. That effective percentage recalculates with stake/quote changes; changing the contracts or funding removes the capped-promotion association. Promotion eligibility must still be checked at the book. **Save Actual Quote** records pre-boost American odds for that exact accepted ticket only. Quotes expire after 15 minutes or invalidate with changed selections, prices, terms or game conditions. A quote below the required odds/return suppresses its actionable banner. It never verifies other games’ hypothetical pricing. **Mark Boost Used** requires a second explicit confirmation and is idempotent; copying/quoting never consumes a use.

Data lives in `data/slate_boost.sqlite3`, separate from wagers and forecasts. Promotion versions, evaluation revisions, actual quotes and explicit usage actions are retained. The existing scheduler, models, hybrid policy and shadow pilot are unchanged. New work yields to scheduled collection and interactive searches; one low-priority, single-CPU Node worker uses a 192-MiB V8 heap, CPU/wall limits and bounded exact-search partitions. See [completion and evidence](reports/slate-boost-intelligence/completion.md), [architecture](reports/slate-boost-intelligence/architecture.md) and [schema](reports/slate-boost-intelligence/promotion-schema.md).

## Market coverage audit and diagnostics (24 October 2026)

The player-prop builder now has a compact, expandable coverage indicator beneath the stat toolbar. It distinguishes distinct players with current prices, saved-only references, loaded core categories, unverified NBA identities and last source observation. A successful response is **not** proof of complete sportsbook coverage: the current FanLine Wire and MoviOdds feeds are labelled Unknown unless explicit completeness evidence exists; failed/partial responses and unavailable current prices are identified separately. All valid market rows remain visible regardless of recommendation probability, price, edge or history screens. Mobile shows all supplied players without a five-row preview.

An ingestion-only resolver preserves the original sportsbook name and uses exact roster matching plus the verified Alexandre Sarr → Alex Sarr NBA ID 1642259 alias. The alias requires the correct roster ID and feed team; ambiguous/unmatched offers stay visible with “Model estimate unavailable — identity not verified,” and remain excluded from model-dependent recommendations. Frozen `points.py`, probability models, optimizer objectives and historical forecasts are unchanged.

`market_coverage.py` records compressed safe source entries, per-book/game/stat coverage profiles, suspicious count/identity/partial-response changes and bounded recheck results in additive `data/market_coverage.sqlite3`. Existing backup discovery includes this database. Rechecks obey the existing FanDuel shared quota and provider retry delays; they never resurrect withdrawn prices. Backward provider sequences/timestamps are rejected. `/api/market-coverage?game=<NBA ID>&book=fanduel|bet365` reads existing profiles/jobs only and makes no provider or history requests. New derived jobs carry an identity version. MarketScanner and the shared Parlay Lab/Advisor/Boost board validation reject explicitly old identity versions and affected legacy unmatched boards, reloading through the resolver; archived predictions themselves remain immutable. The original revisioned, no-store frontend asset graph includes the coverage components.

The [coverage audit](reports/market-coverage-audit/root-cause.md) reconciles both Oct 24 target games from raw provider responses through browser rendering, including exact per-team/category tables, a 47-player CSV, eligibility exclusions, a separate Sarr ingestion replay, provider transport counts and remaining completeness limitations. [The readable report](reports/market-coverage-audit/report.html) links the evidence. Both feeds supplied the same four Philadelphia REB/AST players; FanDuel supplied six PHI PTS/FG3M players. No valid native player disappeared in those target pipelines. The separate Sarr fix resolves 21 core bet365 contracts; one passes the unchanged 70% interactive screen in the preserved counterfactual replay, zero at 80%.

Reproduce offline with `reports/market-coverage-audit/analyze.py`, then `node reports/market-coverage-audit/eligibility.mjs` and `reports/market-coverage-audit/report.py`. These replay retained pregame evidence and never rewrite forecasts. Run the full Python and JavaScript suites as described above; browser replay uses the isolated `fixture_server.py` and `browser.cjs` in that report directory. The operational ingestion changes are explicitly pinned in `approved-ingestion-hashes.json`; original frozen model and historical manifest hashes remain intact.

### Automatic Parlay Lab (SGP optimization v2)

Parlay Lab now reads automatic, cached recommendations for the globally selected sportsbook across remaining pregame matchups. One search compares 3–8 compatible legs. The $200 return on $25 and 80% individual hit preferences are soft; a valid below-target ticket can win. Strategy Settings persist per book and include optional hard floors, locks, cash/bonus stakes, target strength and confirmed promotions. Copy-to-slip remains explicit and revalidates current contracts and compatibility.

The new interactive engine uses support-function suffix bounds after comparison with the adapted original branch-and-bound and real OR-Tools CP-SAT on retained hoxbox markets. It consumes existing market/model caches through the sole research scheduler's idle maintenance, after collection, settlement, Model Health and backups. It does not train/activate a model, alter frozen shadow selection, fetch additional provider prices, or place bets. Feed gaps remain visible as incomplete/unavailable coverage; multiplication is hypothetical SGP pricing. Checked exact-ticket quotes remain separate.

See [completion](reports/sgp-optimization-v2/completion.md), [scoring and proof](reports/sgp-optimization-v2/scoring-methodology.md), [architecture](reports/sgp-optimization-v2/architecture.md), [hoxbox benchmarks](reports/sgp-optimization-v2/algorithm-benchmarks.csv), [performance](reports/sgp-optimization-v2/performance-results.json), and [verification](reports/sgp-optimization-v2/verification.json).

Reproduce small-pool exhaustive correctness with `node --test tests/test_automatic_optimizer.mjs` and backend/cache tests with `.venv/bin/python -m unittest discover -s tests -p test_automatic_parlay.py`. Full checks use `.venv/bin/python reports/mobile-market-redesign/run_python_tests.py` and `node --test tests/test_*.mjs`. The Python wrapper preserves two legacy fixture clocks without skipping assertions. The isolated browser harness is `reports/sgp-optimization-v2/fixture_server.py` plus `browser.cjs` (desktop Chromium and 375px Chromium/WebKit).

Benchmark reproduction uses the retained, hashed `markets.json` and `benchmark-cases.json` in that report directory, `build_cases.mjs`, `run_benchmarks.py`, `integer_correctness.py` and `performance_probe.py`. OR-Tools 9.14.6206, NumPy 2.2.6 and pandas 2.2.3 are benchmark-only temporary dependencies on hoxbox, not app requirements. The research-only probe uses temporary databases and as-of native snapshots; it neither requests prices nor rewrites forecasts. Production promotion is not part of this work.

## Courtside Insights & Explainability

[Courtside Intelligence](/model-health.html) leads with plain-language player/model, minutes, matchup, compatibility, pricing and collection evidence. [Results](/postgame-diagnostics.html) shows last night’s analyzed actual wagers and supported observations; all existing diagnostics and calibration tables remain under expandable Advanced Research. The existing mobile navigation now groups Tonight, Parlays, My Slip, Results and Intelligence; player research, watchlist, bet log, shadow and pricing routes remain accessible.

`GET /api/insights` is private and read-only. It reuses cached evaluations and settled-wager diagnostic exports with source/date/sample/overlap/uncertainty metadata and explicit active/shadow/research distinctions. It adds no model inference, provider calls, training or scheduler. Generated tickets explain their actual objective, proof scope, payout basis and probability model. The Bayesian estimator, independence objectives, frozen hybrid and shadow pilot remain unchanged.

See [influence audit](reports/courtside-insights/influence-audit.md), [machine-readable map](reports/courtside-insights/influence-map.json), [methodology and reproduction](reports/courtside-insights/insight-methodology.md), [verification](reports/courtside-insights/verification.json) and [completion](reports/courtside-insights/completion.md). Historical minutes signals for PTS/REB/AST and matchup AST remain experimental; historical results are not fresh prospective validation. Postgame and drift monitoring do not automatically alter recommendations. Exact quotes stay separate from multiplied odds and potential boosts.

Automatic boost recovery: schedule boost checks refresh stale/missing prop boards in the existing background worker, using the automatic provider allowance. Partial loading jobs no longer override completed snapshots. The schedule groups pending offers by sportsbook and names price, history, provider-delay, or request-limit conditions; it polls progress without asking for a manual refresh. See `reports/automatic-boost-refresh/` for the scoped change and regression evidence.

## Model disagreement and prediction uncertainty research

[Research dashboard](reports/model-disagreement/report.html), [model inventory](reports/model-disagreement/inventory.md), [methodology](reports/model-disagreement/methodology.md), [historical and prospective findings](reports/model-disagreement/findings.md) and [reproduction instructions](reports/model-disagreement/reproducibility.md) compare saved same-event predictions at the same pregame cutoff. Individual Bayesian/matchup/minutes/combined/controlled-challenger estimates are separate from complete-ticket independence/original/expanded/hybrid probabilities. Unsupported models, pending outcomes and different snapshots are never filled in or pooled.

The study analyzes 65,076 historical representative milestones, with 42,282 in the original Bayesian 70–90% band, and 3,231 graded historical same-game tickets. Larger disagreements accompany role/minutes instability, but their association with forecast error depends on category and baseline probability. The reused 2025–26 benchmark and connected overlap graph do not establish a validated warning policy. The fixed prospective backup contains 28 graded unique individual milestones from one date and no graded ticket supported by all four pilot models. See [coverage](reports/model-disagreement/data-quality.md) and the separate paired support cohorts.

`model_disagreement.py`, `disagreement_research.py` and `disagreement_report.py` are offline analysis tools. The dashboard and exports live under `reports/model-disagreement/`. No models are fitted or re-scored, production probabilities/recommendations stay unchanged, and no shadow model, registry status, scheduler, wager or settlement is modified. The [proposed warning protocol](reports/model-disagreement/warning-policy.md) is deferred, not activated. This research is computed and tested on Black-Box and is not deployed to hoxbox.

## Player role and rotation monitoring

[Role-change study](reports/role-change-detection/report.html), [methodology](reports/role-change-detection/methodology.md), [historical evaluation](reports/role-change-detection/findings.md) and [prospective design](reports/role-change-detection/prospective-monitoring.md) document a descriptive detector for stable roles, possible changes, sustained changes and insufficient evidence. It compares recent minutes and observed shooting-attempt rates with earlier same-team windows, requires material effects and persistence, and applies a fixed repeated-look budget. A one-game outlier is not a permanent change.

The Intelligence page includes an automatic **Pregame Intelligence · Roles & rotation** panel. Existing market/recommendation details reuse the classifications. Official availability and lineup announcements remain separate from statistical evidence. Unknown or stale identity/history stays insufficient. Missing starting-history, rebound-chance and potential-assist series remain unavailable rather than inferred from final box scores.

The existing PlayerGameLog request retains FGA/FG3A in a separate optional `roleAuxiliary` cache field; normalized games and frozen shadow auxiliary fields are unchanged. The existing pregame worker records immutable pre-tip role revisions and commit receipts under `data/pregame-intelligence/rotations/`, using cached history without an additional provider call or scheduler. A record lacking a timely receipt is excluded from future prospective evaluation.

Only monitoring components are deployed. The Bayesian role rule and five-game prior cap, milestone probabilities, recommendation eligibility, optimization, frozen shadow models and settlement remain unchanged. Historical analysis found no consistent incremental predictive benefit beyond existing role handling; conservative monitoring deliberately trades speed/sensitivity for fewer false alerts. The original exploratory detector and reused historical benchmark remain preserved. See [tests and deployment verification](reports/role-change-detection/completion.md).

## Same-game parlay portfolio risk

Results now includes a compact **Portfolio Risk** section that reads actual user-recorded wagers from the existing private bet log. Choose an NBA slate to see cash stakes, free-bet face exposure, logged quote/hypothetical payout subtotals, maximum original cash loss, repeated players/contracts, shared games/teams and category concentration. Archived records default out with an explicit include option; research captures never enter actual money. Confirmed returns require a valid user-confirmed bookmaker settlement; automatic NBA grades and potential payouts do not verify payments.

Nested thresholds and supported nonnegative-stat implications stay separate from unquantified same-player/game associations. A final-stat scenario shows which recorded tickets it rules out without modifying settlement. Existing shadow models do not identify a coherent joint portfolio distribution, so portfolio win/loss probabilities and correlations remain unavailable. Optional daily/weekly CAD cash limits use first-game dates in ET and Monday–Sunday weeks; they persist in this browser/device, warn on recorded exposure, and never change stakes or trigger wagers.

See [portfolio report](reports/sgp-portfolio-risk/report.html), [data model](reports/sgp-portfolio-risk/data-model.md), [exposure calculations](reports/sgp-portfolio-risk/exposure-calculations.md), [dependency/model audit](reports/sgp-portfolio-risk/dependency-methodology.md), [scenarios](reports/sgp-portfolio-risk/scenario-analysis.md), [reproduction](reports/sgp-portfolio-risk/reproducibility.md) and [tests/deployment](reports/sgp-portfolio-risk/completion.md). Pure static analysis uses no additional provider call, backend service, database migration, probability adjustment or frozen-model change. Focused tests: `node --test tests/test_portfolio_risk.mjs`; complete isolated regression: `.venv/bin/python tools/courtside_release.py test`.

## Historical recommendation replay research

[Recommendation replay report](reports/recommendation-replay/report.html), [eligibility audit](reports/recommendation-replay/eligibility-audit.json), [methodology](reports/recommendation-replay/reproducibility-methodology.md), [policy comparisons](reports/recommendation-replay/historical-policy-comparisons.md), [leakage checks](reports/recommendation-replay/data-leakage-checks.md), [uncertainty](reports/recommendation-replay/statistical-uncertainty.md) and [collection plan](reports/recommendation-replay/collection-plan.md) separate faithful original decisions from partial reconstructions and unreplayable records. Archived prices/probabilities are never replaced with later information. Every counterfactual stays within one game/book and the same input snapshot.

The existing whole-season reservation from 2026-07-01 remains intact. Current sportsbook archives cover only that protected season, while older model studies have synthetic milestones without actual historical odds. The study therefore runs outcome-blind engineering comparisons only: 12 fixed policies across 16 common snapshots, with no protected outcome queries, tuning, calibration/hit-rate claim or profitability conclusion. Missing original call clocks, scopes or source graphs remain explicit. No fully faithful original decision or validated policy improvement is claimed.

`replay_core.py`, `replay_audit.py`, `replay_policies.mjs`, `replay_research.py` and `replay_report.py` are offline tools on Black-Box. Node 26 permissions isolate generation from external labels, network and file writes. Recorded code is used only when its transitive graph is recoverable; an explicit temporary compatibility shim supports a research comparator without changing production files. See [reproduction](reports/recommendation-replay/reproducibility.md) and [tests/completion](reports/recommendation-replay/completion.md). Production optimization/probability settings, frozen models, original forecasts, the prospective pilot and settlement remain unchanged. Nothing is deployed or scheduled by this research.


## Automated data quality and reliability

The compact **Data** indicator opens automatic operational checks and expandable stage-specific diagnostics through the private, read-only `/api/data-quality` route. Healthy, degraded, incomplete, unavailable and unknown remain distinct; unknown coverage is never certified healthy. No manual refresh is required. The server checks memory every minute, existing archive/backup metadata every five minutes, and one SQLite file per idle minute with a 120ms read-only quick-check budget, revisiting files at most every six hours. Busy/aborted checks remain unknown; no repair is attempted.

Live intake validates sportsbook/game/team identities, prices, timestamps and duplicate contracts before inference. Confirmed invalid rows cannot enter model-dependent recommendations. Valid offered prices remain browsable when player history or inference is unavailable; withdrawn offers never return from old history. A failed player/category or scan-archive callback does not cancel unrelated market work. Existing provider rate limits, retry-after waits, market retry budgets and scheduler ownership remain authoritative; NBA-history failures have a one-minute per-key cooldown. Structured state transitions go to `journalctl --user -u courtside.service` with `COURTSIDE_DATA_QUALITY`; source hashes and existing raw market coverage snapshots remain debugging evidence. Invalid official NBA response rows are quarantined locally, never used as probabilities.

See [monitoring report](reports/data-quality/report.html), [architecture](reports/data-quality/architecture.md), [rules](reports/data-quality/rules.md), [recovery](reports/data-quality/recovery.md), [tests](reports/data-quality/test-results.json) and [deployment verification](reports/data-quality/completion.md). Existing probability models, optimizer objectives, frozen shadow identities, forecasts and settlement records are preserved. Backup monitoring uses completed integrity receipts and the last verified Black-Box off-host acknowledgement; it does not claim the Mac is currently reachable.


## Selected-game Parlay Lab comparison

Parlay Lab follows Tonight’s Games and the active sportsbook. It automatically reuses
fresh cached markets, fills missing categories through the existing guarded scanner,
and searches compatible 3–8-leg tickets on the scheduler’s single executor. No second
collector is started. Strategy settings retain editable leg counts, stake/free-bet
amount, soft payout target, soft individual hit preference, optional explicit floor,
minimum Higher Probability return and a bounded selected-game search budget.

The bounded payout-threshold frontier offers distinct Balanced, Higher Probability
and Higher Payout trade-offs when supported. Balanced uses log joint probability,
a mean individual-preference penalty and a below-target payout preference; there is
no above-target payout reward. Threshold search proofs are scoped to received offers;
the finite frontier and Balanced preference are not global optimization guarantees.

HYPOTHETICAL RETURN multiplies individual prices. SPORTSBOOK-QUOTED RETURN requires
a fresh exact-ticket observation for that sportsbook, contracts, prices and funding
terms. Quote discrepancies remain visible; configured profit boosts retain bonus caps.
Other tickets never inherit a pricing adjustment. Model-implied expected profit does
not establish positive sportsbook value. Enter a pre-boost exact quote in its ticket;
Explore Alternatives leaves each new ticket hypothetical until independently quoted.

Analyze This Ticket and Find Alternative Legs reuse BetSlip Advisor in an isolated
view with locks and one/two-leg substitutions. Analysis does not edit the slip. Copy
to Slip and Apply This Change are explicit, revalidated actions. Changed boosted
Advisor proposals require their own qualifying quote via the slip workflow.

See `reports/parlay-lab-redesign/` for scoring/pricing audits, archived-pool comparisons,
benchmarks, exhaustive checks, browser screenshots and guarded deployment receipts.
Reproduce locally with `node --test tests/test_lab_frontier.mjs`,
`PYTHONPATH=tests:. .venv/bin/python -m unittest test_selected_game_lab`,
`node reports/parlay-lab-redesign/benchmark.mjs`, and the fixture/browser scripts there.
Run the complete isolated source-bound regression with
`.venv/bin/python tools/courtside_release.py test` before a reviewed deployment.
The production Bayesian estimator, frozen shadow models, hybrid policy, existing
wagers and forecasts, feeds, research scheduler and settlement are preserved.


## Adaptive SGP pricing evidence and research

The private [SGP pricing page](/sgp-pricing.html) now shows append-only quote
collection, correction history, book coverage and offline training readiness.
Save a checked pre-boost quote in Parlay Lab or beside the slip quote field;
subsequent checked-quote edits for that confirmed slip append corrections. Cash
and bonus-bet quotes are supported. No wager is placed. Existing legacy quote
saves are recovered automatically with missing metadata preserved as unknown.

The separate `data/sgp_pricing_research.sqlite3` schema v1 retains all source
observations and correction versions. A derived comparison index excludes
invalid, stale, conflicting or unverified training inputs and deduplicates exact
references. Quotes from the same game/date remain grouped. The pricing target is
`log(actual pre-boost decimal) - sum(log(individual decimal))`; promotions stay
separate. The dashboard does not treat multiplied odds or model estimates as
executable quotes. Lightweight recovery reuses the existing idle maintenance
worker, batches at most 25 rows per source per pass with a 250ms work budget, and
keeps other source failures isolated. No new provider requests are introduced.

Training is deliberately deferred on the current evidence. Initial readiness
requires 120 qualified quotes, 40 games and 20 dates, with separate book floors
and additional chronological evaluation support. These are operating safeguards,
not proof of accuracy. Black-Box-only `pricing_research.py` compares independence,
book means, book/leg-count means, ridge regression and (only with enough evidence)
a small constrained tree. Immutable versioned artifacts register in a separate
pricing registry. No automatic retraining, promotion, or live pricing hook exists.
The initial untouched pricing period starts 2026-11-25; changing that policy needs
a new version before inspecting its labels. The probability shadow pilot is not
used as pricing-model training data.

See [completion](reports/adaptive-sgp-pricing/completion.md),
[schema](reports/adaptive-sgp-pricing/dataset-schema.md),
[features](reports/adaptive-sgp-pricing/feature-engineering.md),
[validation](reports/adaptive-sgp-pricing/validation-methodology.md), and
[readiness/reproduction](reports/adaptive-sgp-pricing/training-readiness.md).
Run `.venv/bin/python -m unittest discover -s tests -p test_adaptive_pricing.py`,
then the complete source-bound `.venv/bin/python tools/courtside_release.py test`.
The offline pricing-shadow harness requires explicit model-version/hash approval;
it is not wired to live recommendations or the existing frozen probability pilot.
Production optimizer, Advisor, Slate Boost, probability models, forecasts, wagers
and settlement remain unchanged.


## Bet log financial reconciliation

The Results / Bet log now separates actual user-confirmed sportsbook cash
settlements from NBA-calculated outcomes at logged prices. Total cash staked
includes all active recorded cash wagers; bonus credits have zero cash cost.
Whole-log cash returns, realized net P/L and cash-outlay ROI stay unreconciled
until every in-scope financial settlement is confirmed. A separately labelled
confirmed subtotal uses only the same confirmed stake/return cohort. Bonus-bet
cash winnings and face values are disclosed separately. Main ROI is total net
divided by cash stake; a separate cash-wager-only ROI excludes bonus winnings. Pending outcomes and pending cash confirmations are distinct.

The expandable calculated comparison is gross logged-outcome return minus cash
stakes, not verified realized money. The audited 33-entry snapshot gives
$1,627.56 − $803.66 = $823.90 calculated net (102.52% return/stake ROI). Only one
$780 historical payout on a $25 stake is user-confirmed: $755 confirmed subtotal.
The whole-log actual net remains unknown, rather than $20.24 or a verified
$823.90. User confirmation is not independently retrieved bookmaker evidence.

Bookmaker adjustments support won/lost, full voids, partial/full refunds and cash
outs. Enter the actual cash credited and explicitly confirm checking the book;
winning amounts are never prefilled from potential returns. Each correction
appends its previous settlement to the existing event audit trail; original
wager payloads, timestamps, selections, boosts and earlier events are preserved.
No schema migration or automatic historical settlement rewrite is performed.
Model Health, the shadow journal and postgame financial summaries use the same
confirmed-cash rules, including refunds/cash-outs and recomputed net amounts.
Archived duplicates are reported separately and never deleted automatically.

See [financial audit](reports/betlog-financial-audit/report.html),
[reconciliation](reports/betlog-financial-audit/reconciliation.md), and
[methodology / reproduction](reports/betlog-financial-audit/methodology.md).
Run `audit_bet_finances.py --snapshot /path/to/consistent/bets.sqlite3 --output
reports/betlog-financial-audit` against a read-only online-backup snapshot on
Black-Box. Focused checks: `PYTHONPATH=tests:. .venv/bin/python -m unittest
test_bet_accounting` and `node --test tests/test_bet_accounting.mjs`. Full
source-bound regression: `.venv/bin/python tools/courtside_release.py test`.


## SGP recommendation quality audit

The outcome-blind [recommendation quality audit](reports/recommendation-quality-audit/report.html)
replays the unchanged selected-game Lab on 16 archived pregame game/book pools.
It independently checks Bayesian sufficient-statistic arithmetic, ticket math,
compatibility, payout thresholds and exhaustive small-pool frontiers. Full-pool
time limits, weak-history eligibility, soft-preference incentives and real
user-confirmed quote discrepancies are reported separately. This is an engineering
audit, not a validated profitability study or a production policy change.

See [findings](reports/recommendation-quality-audit/findings.md),
[scoring](reports/recommendation-quality-audit/scoring-audit.md),
[candidate coverage](reports/recommendation-quality-audit/candidate-coverage.md),
and [reproduction](reports/recommendation-quality-audit/reproducibility.md).
Run the inventory against an integrity-verified off-host snapshot on Black-Box:
`.venv/bin/python quality_audit.py --snapshot /path/to/verified/generation`.
Then run `node reports/recommendation-quality-audit/run.mjs` and
`.venv/bin/python reports/recommendation-quality-audit/build_report.py`.
The solver runner should use the documented Node filesystem permission sandbox.
Focused regressions are `node --test tests/test_quality_audit.mjs` and
`PYTHONPATH=tests:. .venv/bin/python -m unittest test_quality_audit`; the complete
source-bound suite is `.venv/bin/python tools/courtside_release.py test`.
Production scoring, probability models, frozen shadow forecasts, journals,
settlement and scheduled collection remain unchanged. No deployment is authorized
by this audit. Timing-limited incumbents may differ on a rerun; deterministic
small-pool enumeration and its input hashes provide the mathematical reproduction.


## Historical SGP strategy simulation

The research-only [strategy simulator](reports/strategy-simulation/report.html)
compares nine fixed policies on every eligible earliest pregame game/book snapshot.
It supports six-leg/flexible selection, higher-probability and higher-payout roles,
explicit per-leg probability floors and different soft return targets. Every paper
ticket keeps a fixed $25 stake, one game and one sportsbook. No wager is placed.

The selector runs without labels/network in a temporary source-only Node sandbox.
Selections are hash-locked before the separate final-box grading stage. NBA event
grades are distinct from bookmaker cash settlements; DNP/missing/conflicting data
are ungradable. Exact quote references must match the original contracts, prices,
time and terms. Multiplied prices never establish profitability. Outcome metrics,
calibration, slate-level scenario drawdown and grouped uncertainty are unavailable
when labels, quotes or date coverage are insufficient.

The existing prospective-season reservation stays active by default. An explicit,
documented evaluation-only date exception may be supplied for this isolated study;
it never authorizes training, tuning, model promotion or frozen-pilot changes. The
initial real archive has three dates, insufficient for independent validation.
See [eligibility](reports/strategy-simulation/data-eligibility-audit.md),
[strategies](reports/strategy-simulation/strategy-definitions.md),
[outcomes](reports/strategy-simulation/outcome-comparisons.md), and
[reproduction](reports/strategy-simulation/reproducibility.md).
Use `strategy_simulation.py audit`, `generate`, then `evaluate` with the documented
read-only snapshot and fresh output directory. Focused tests: `PYTHONPATH=tests:.
.venv/bin/python -m unittest test_strategy_simulation` and
`node --test tests/test_strategy_policies.mjs`. Complete isolated regression:
`.venv/bin/python tools/courtside_release.py test`. All simulations run on Black-Box;
production strategies, stakes, models, forecasts and settlement remain unchanged.


## Automated Daily Briefing

Results now starts with a short saved Daily Briefing: recorded wagers and NBA
ticket/leg outcomes, reconciled cash results, current model evidence, operational
health and reviewed research findings. Cash returned/net/ROI remain Unreconciled
until every in-scope cash settlement is confirmed in the journal. A confirmed
subset is labelled separately; NBA outcomes, potential payouts, free-bet face
values and research tickets never become realized cash automatically.

The existing two-minute postgame timer invokes `DailyBriefing` after its guarded
diagnostics pass. Publication begins after 6 a.m. ET when saved schedule/final
cache evidence or verified postgame diagnoses confirm the previous slate. Completed
recorded-wager games can publish a Partial briefing while unbet games remain
unverified. After noon, other missing evidence may produce a labelled Partial brief.
It makes no provider requests and never blocks on manual cash confirmation.
The page only reads small saved JSON files; it does not run model evaluation.

Meaningful corrections append immutable revisions. Daily history is mirrored to
`web/daily-briefing-data/history/` and `reports/daily-briefing/history/`, with the
canonical revision and index stored under `daily-briefing:*` in the existing
derived database's `pg_meta`. No schema migration is required; normal SQLite
backups therefore preserve the full history. `DailyBriefing.recover()` restores
missing public snapshots from that archive in bounded batches. Previous dates
remain as-of snapshots; the authoritative Bet Log carries later cash corrections.

Saved Model Health and data-quality verdicts retain their own timestamps. Sparse
or dependent evidence cannot become a calibration/drift verdict. Reviewed research
notes state their actual production impact; the briefing never fits models, changes
probabilities/optimization, promotes shadow candidates, changes stakes or wagers.
See `reports/daily-briefing/` for architecture, methodology, sample output, mobile
screenshots, timer integration, tests and deployment verification. Develop/test on
Black-Box with `PYTHONPATH=tests:. .venv/bin/python -m unittest test_daily_briefing`,
`node --test tests/test_daily_briefing.mjs`, then the complete source-bound
`.venv/bin/python tools/courtside_release.py test`.


## Experimental Monte Carlo Game Lab

Open **Game Lab** beside the selected NBA matchup, or **Explore in Game Lab** on
a Parlay Lab ticket. Load a copy of the current sportsbook draft or recommendation,
run 1,000/5,000/10,000 seeded outcomes, compare hypothetical thresholds/tickets,
and inspect player distributions, leg counts and joint misses. No selections,
wagers, prices or production forecasts are written back. Licensed existing player
images/ESPN team logos keep their existing fallback and attribution behavior.

A cache-only private GET supplies verified current rosters and strictly earlier
current/prior-season appearances. Missing source seasons/players are explicit, not
zero statistics or silently reduced tickets. Runs and two cached result sets live
in a cancellable browser Web Worker; hoxbox performs no numerical simulation job
and spends no provider quota for Game Lab. Interactive limits are 16 players and
10,000 draws. Optional larger research runs remain on Black-Box.

The research count copula extends the existing hierarchical game/team/player
methodology to minutes, non-three points, rebounds, assists and threes. Points
equal non-three points plus three times threes. Combinations are exact sums;
there is no linear minutes scaling. It is conditional on appearances and does not
model injuries, lineups, team-minute conservation or a full possession process.
Empirical tails, pooled dependence, role changes and missing data limit inference.
Monte Carlo intervals measure numerical error only, not model accuracy.

Training/development use 2024–25 and earlier data; 2025–26 retrospective validation
has already been inspected. Shared players connect the sampled cohort, and only
nine complete six-leg tickets are gradable: no accuracy advantage is established.
No current prospective-period outcomes are trained/graded; the existing Bayesian
model, original/expanded dependency models, registry, four-model shadow pilot,
optimizer, quote/payout calculations and settlement remain unchanged.

See `reports/monte-carlo-lab/` for the architecture audit, fixed protocol, proper
scores/calibration, distribution fit, uncertainty, archived-forecast coverage,
resource benchmarks, screenshots, tests and deployment verification. Reproduce
on Black-Box with `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python
reports/monte-carlo-lab/run_research.py`; tests: `PYTHONPATH=tests:. .venv/bin/python
-m unittest test_game_lab`, `node --test tests/test_game_lab.mjs`, then the complete
source-bound `.venv/bin/python tools/courtside_release.py test`.


## Live SGP Tracker

Open **Live** from Tonight, the mobile navigation, Results or Intelligence. Actual
recorded wagers appear as expandable cards with shared live scores, period/clock,
PTS/REB/AST/FG3M progress, remaining totals and successful refresh timestamps.
The server automatically observes each active game once across tickets and pages.
No manual refresh is required; hidden pages pause their own status polling.

Live hits are provisional. Final misses require the existing official NBA final
grade; delayed feeds, unknown identities and participation stay unresolved. First
final snapshots, the last in-game snapshot and statistic revisions are retained
in a separate namespace of the existing backed-up diagnostics store. No wager,
bookmaker cash confirmation, probability, optimizer or shadow forecast is changed.

See `reports/live-sgp-tracker/` for source/freshness rules, status logic, polling,
resource benchmarks, synthetic mobile screenshots, tests and deployment evidence.
Reproduce on Black-Box with `PYTHONPATH=tests:. .venv/bin/python -m unittest
test_live_tracker test_live_stats`, `node --test tests/test_live_tracker.mjs`,
`node reports/live-sgp-tracker/browser-check.cjs`, and the complete isolated
`.venv/bin/python tools/courtside_release.py test`. No physical monitor settings
are changed by browser QA. The live feed can lag sportsbook displays and never
establishes a cash settlement.


## NBA Player Matchup Explorer

Click a player in prop markets or Suggested Legs, or use the player research links
in Parlay Lab, BetSlip Advisor and bet history. The explorer retains the exact
game, sportsbook, stat and return context. Search and compare two players side by
side, including at iPhone 12 mini size.

Profiles show current-season averages, last 5/10/20 appearances, separate current
and previous seasons, sample SD/median, X+ hit rates, minutes charts, descriptive
role flags, venue/H2H samples and available observed milestones with original
Bayesian evidence. Windows are independent and never pooled. Current roster teams
remain separate from historical labels; missing information stays unavailable.

Opponent pace/defence/allowed categories reuse audited complete historical
box-score proxies with season, n and through-date. The existing artifact ends in
2025–26, so 2026–27 opponent context is explicitly unavailable. Research findings
and expected-minutes validation are labelled inactive; no model is fitted or
activated and no probability, optimizer setting, wager or forecast is changed.

The private cache-only API and visible-page cache refresh spend no sportsbook API
quota. Missing NBA histories may use one bounded warm-up through the existing
player-history integration. Individual prices are timestamped and are not exact
SGP quotes. See `reports/player-matchup-explorer/` for architecture, definitions,
source hashes, reproducibility, mobile screenshots, tests and deployment evidence.


## Interactive What-If SGP Playground

Open **What-if Playground** from Builder, My Slip or Parlay Lab. Copy the current
slip, load a cached Lab recommendation, or start empty in the selected matchup.
Change offered player/stat thresholds, add/remove or lock legs, save up to twelve
local hypothetical scenarios, and compare counts, probabilities and payouts.

Ordinary edits reuse the existing Bayesian snapshots, independence calculations,
funding/boost math and compatibility evidence without any optimizer search.
Explicit Advisor searches run in a cancellable browser worker. No probability
model, production selection policy, forecast or wager is changed. Exact quotes
are tied to the complete game/book/contract set and timestamps, and are cleared
when selections, prices or financial terms change. Saved scenarios stay in this
browser and are never recorded as bets or shadow tickets.

Only **Copy Scenario to Slip** can change the actual slip, after current cache,
game/book, contract, price and compatibility checks. It uses the existing slip
copy primitive; no bet is placed. The cache API never requests new odds.
See `reports/sgp-playground/` for architecture, data model, isolated tests, mobile
screenshots, benchmarks, reproducibility and guarded deployment verification.


## SGP Game Replay & Milestone Timeline

Open **Game replay** on a recorded same-game ticket, or **Replay completed games**
in Live. Move through actual NBA play-by-play, jump to period ends or milestone
achievements, and inspect which selections were still outstanding. Overtime,
statistical revisions and the separate final NBA grade are supported. Period-only
coverage identifies milestones reached **by a period end**, never an invented clock.
Final-only coverage stays available when historical events cannot be reconciled.

The private `/api/game-replay` endpoint reads the existing journal and official
final cache. One shared background worker fetches documented `nba_api` Stats
history on demand, with bounded requests and durable backoff. Raw source vintages
are retained under their hashes in the existing backed-up diagnostics namespace.
Replay reuses Live Tracker grading and presentation. It never changes wagers,
settlements, historical forecasts, prices, probability models or the optimizer.
Bookmaker cash confirmation remains separate from NBA outcomes.

See `reports/courtside-replay/` for the source audit, methodology, historical
coverage, screenshots, isolated tests, reproducibility and deployment evidence.


## Player Milestone Heatmaps

Open **Milestone heatmaps** in Player Explorer, or the ▦ shortcut beside players
in Suggested Legs, Parlay Lab and BetSlip Advisor. Points, rebounds, assists and
made threes show observed hit counts and readable percentages for last 5/10/20,
current season and previous season. Windows remain separate overlapping samples.
DNPs, missing statistics, duplicate appearances and selected-game/future dates
are excluded through the existing verified history service and defensive UI checks.

Colour supplements numeric counts and accessible labels. Mobile defaults to one
window, with an optional scrollable all-window comparison. Aggregates are cached
in bounded browser/session storage and invalidate on source-statistic corrections;
market freshness and cached Bayesian comparisons are evaluated separately.

Only observed current offers receive an **Offered** marker and an exact game/book
market link. Other thresholds are descriptive research, not invented sportsbook
contracts. Opening a market highlights its current price for review without adding
a selection. Historical frequencies, unchanged Bayesian estimates and percentage-
point differences are labelled separately. See `reports/milestone-heatmaps/` for
implementation details, screenshots, tests, benchmarks and deployment verification.


## Time-to-Milestone research

Player Explorer now offers cached historical completion curves, checkpoint hit
frequencies, threshold comparisons and an experimental conditional Sweat Score.
Heatmaps link to timing, Replay marks the last completing leg, and Intelligence
links calibration/coverage. These describe historical outcomes; they do not alter
Bayesian probabilities, recommendations, the optimizer or frozen shadow models.

Research on Black-Box sampled 120 games with chronological development/evaluation.
It did not establish consistent final-hit improvement. PTS and threes selected
zero timing-loss weight; REB was worse in the main evaluation; AST lacked the
predeclared game minimum. Previously inspected holdouts are not new validation.
Three immutable experimental artifacts are in a separate research-only registry.

The existing idle-gated postgame timer queues one completed recorded game at a
time on Replay's shared worker. Derived timing records preserve source revisions
and reconcile final NBA totals; missing events remain unknown. Historical training
stays on Black-Box. No event clock, historical price or joint timing forecast is
invented. See `reports/time-to-milestone/README.md`, `verification.json` and the
private `/timing-research.html` dashboard for evidence, limitations and deployment.


## Application workflow recovery

Parlay Lab uses a bounded cached-market worker separate from the research queue;
Advisor analyses use cached markets and report progress, errors or a time limit.
Boost checks distinguish ready picks, no qualifying opportunity, missing markets,
unavailable promotions, failures and timeouts. Workflow health expands to show
recent request failures and worker states without storing ticket payloads.

Player research and heatmaps open in a contextual dialog, retaining the selected
game, sportsbook and scroll position. Completed wager reconciliation supports
explicit, user-verified batches; pending NBA outcomes are not cash settlements
due for confirmation. No cash return is inferred from a box score or logged price.
See [application stability verification](reports/application-stability/completion.md)
for the issue audit, financial reconciliation, browser checks and release evidence.

## Mobile performance diagnostics

Tonight loads its visible market experience first. Parlay Lab, Advisor and the
What-If Playground load on first use; a closed Bet Log and hidden player selector
are not rendered in advance. Their calculations and validation remain unchanged.
Versioned JavaScript/CSS use private immutable caching; HTML and APIs remain
`no-store`. Gzip preserves the original JSON values. API reads share simultaneous
requests with three foreground slots and independent caller cancellation. Only the
player directory has a bounded 60-second memory cache; odds, availability, game
status and live totals receive no new time cache. Existing source freshness rules
continue to control selection and recommendation actions.

Reviewed open-license portraits have 96/192-pixel WebP derivatives, preserving
original identity, credit and licence. Advanced research remains available on
its existing routes and navigation.

Expand **Workflow health → Download performance report** to export local timing
measurements after reproducing a delay. The report includes navigation, API
resource timing, tool-opening spans, long tasks and request coordination counts.
Worker timing/status remains under **Check workflows**. Reports exclude ticket
payloads and URL queries and are not uploaded automatically. Physical-device
verification must be recorded separately: desktop WebKit and CPU-throttled mobile
emulation do not establish iPhone Safari performance. See
`reports/application-stability/mobile-performance-after.md` for measured results,
network routes, reproducibility and remaining verification limits.

## Courtside Material 3 interface

The shared application shell now follows the approved charcoal reference, with
Tonight, My Slip, Results, Players and Insights. Wide screens retain the original
single slip in a right panel; narrower screens open the same slip in a keyboard
accessible drawer. Research tools remain available through contextual navigation
and **More**. Players has Overview, Splits, Matchup, Props and Timing tabs.

`web/md-tokens.css` defines colour, typography, shape, spacing, elevation and motion;
`web/md-components.css` defines shared controls; `web/md-layout.css` owns responsive
composition. `web/md-shell.js` owns navigation/theme/drawer presentation only.
Google Material Symbols are bundled with their Apache 2.0 attribution. Dark mode
is the default; workspace settings retain a coherent light mode.

The interface preserves existing market, probability, optimizer, quote, wager,
settlement and research controllers. Mockup figures and wager-placement actions
are not copied into the product. The schedule continues to show the real supported
NBA slate. See `reports/material3-redesign/completion.md` for screenshots,
verification, performance measurements and deployment evidence.


## Private GitHub source and CI

The authoritative source repository is [lyonsjx/nba-parlay-builder](https://github.com/lyonsjx/nba-parlay-builder) (private). Existing local history is retained. Black-Box is the development/test host; hoxbox is the private production/data host and remains a non-Git runtime checkout. GitHub Pages and automatic production deployments are disabled.

Use a descriptive feature branch, preserve local work, run relevant tests and push for the **Courtside CI** checks before merging verified code into `main`. Use isolated worktrees for concurrent jobs. Ordinary CI checks Python/JavaScript syntax, dependency installation, private-data exclusions, the declared portable Python and JavaScript fixtures. It receives no sportsbook credentials or production database artifacts. `tests/ci-suite.json` explicitly identifies the separate local full-suite modules and artifact-dependent cases; CI is not represented as the complete historical research regression suite.

Before production deployment, run the existing isolated full regression on Black-Box and verify frozen artifacts, then use:

```sh
python tools/courtside_release.py test
python tools/github_release.py preflight
python tools/github_release.py prepare --files <reviewed-files> --backup-manifest <verified-production-backup-if-required>
python tools/courtside_release.py deploy <prepared-manifest>
python tools/courtside_release.py verify
```

The GitHub preflight requires a clean verified `main`, its exact commit on the private origin, disabled Pages and successful Courtside CI for that commit. The existing deployment process still controls backups, guarded restarts, rollback and operational smoke tests. No CI job connects to hoxbox. Tag known-good deployments as `production/<release-id>` only after checking `/api/version`; that endpoint records source commit, frontend asset revision and loaded backend version; the installed release manifest records the deployment timestamp. `python tools/github_release.py version` reads both and returns one compact identity, without changing production. An undeployed local commit is never labelled as the running production release.

Keep actual `.env` files, API keys, cookies, sessions, private wagers, databases/WAL/SHM files, logs and backups outside Git. `.env.example` contains placeholders only. New source is checked by `tools/repository_guard.py` and full-history Gitleaks with provider-specific detection. The exact historical Gitleaks exceptions are source hashes, baseline commit IDs and a synthetic fixture cache identifier; they do not exempt future credentials. If real secrets enter history, stop publication and follow an explicit remediation plan; never silently rewrite history.

Setup evidence and remaining limitations: `reports/github-setup/`.

### Compact desktop and mobile interface

The shared Material shell keeps Tonight’s market tools under **Tools** (Scan,
Refresh prices and What-if Playground). Mobile matchups scroll by touch; all
statistical categories remain available in the horizontal chip row. The right
slip panel can collapse on desktop. Empty slips expose retained settings through
**Ticket preferences & quote**; populated slips prioritize selections, stake,
return, analysis and logging. Moving controls never clears a draft or its quote.
Saved-price warnings retain their complete source explanation under Details.
Results uses a single cash-reconciliation notice and unknown cash figures stay
blank; NBA outcomes and calculated returns do not establish realized profit.
Insights summarizes each finding and production influence, with methodology and
limitations in Details. See `reports/visual-refinement/` for the visual audit,
viewport comparisons, interaction, accessibility and performance evidence.

### Workspace UX intelligence

Courtside preserves selected game/book/stat, market filters, player research display
context and market position across navigation and refresh. Secondary tools use
contextual disclosures; recoverable market failures explain the next action.
Settings → Workspace density offers Compact, Standard and Research without changing
prices or calculations. Compact native charts distinguish model estimates,
historical observations, hypothetical returns and exact quotes. See
[workspace component notes](docs/ux-intelligence.md) and the local
[verification report](reports/ux-intelligence/completion.md).

### Automatic tracked P/L

The Bet Log and Daily Briefing now show settled NBA results at logged odds and
boosts automatically; recorded actual payouts override calculated returns.
Pending wagers are excluded from P/L. Payout corrections are optional and saving
one needs no redundant confirmation checkbox. Calculated and recorded cash remain
clearly distinguished. See [accounting behaviour](docs/automatic-pl.md) and the
local verification in `reports/automatic-pl/`.

### Finished games and schedule rollover

Finished slates and yesterday’s saved matchup now use one neutral session message
with Results and explicit matchup-selection actions. Closed markets stop automatic
price/coverage/recommendation retries; completed games retain an optional Saved
markets view. Expired selections automatically open the first upcoming game on the new schedule. See
[session lifecycle behaviour](docs/slate-rollover.md) and local verification in
`reports/slate-rollover/`.

### Compact player-market rows

Player milestones use compact identity rows with a team logo, full name, known
roster position or current confirmed starting role, and up to five actual
current-season stat totals. Read left to right from oldest to newest: the latest
appearance is nearest the odds. Fewer appearances produce fewer values; missing
history and DNPs are not zeroes and prior seasons are never padding. Actual zero
stat totals from played games remain valid. The display reuses the histories
already loaded for the board, excludes the selected game/date, and does not
change Bayesian estimates, offers, eligibility or optimization. Tap the player
for full model/availability evidence and player research. Unknown role labels and
initial-circle avatars are omitted from these rows; reliable availability concerns
remain compact text warnings. See `reports/compact-player-rows/` for visual QA,
regressions and deployment verification. Bet-log layout changes remain a preview.

The Material shell subscribes to the existing authoritative context-change event,
so automatic slate selection reveals its loaded markets without another game click.
The follow-up `docs/player-context-sync-source-hashes.json` audit preserves this
listener-only correction separately from the original compact-row release.
