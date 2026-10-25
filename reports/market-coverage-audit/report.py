"""Generate readable evidence summary from offline audit outputs."""
from pathlib import Path
import html,json
R=Path(__file__).resolve().parent
read=lambda n:json.loads((R/n).read_text())
p=read('pipeline-counts.json');s=read('sarr-replay.json');rows=p['rows']
text='''# Player-prop coverage investigation — 24 October 2026

## Findings

The retained native full-game milestone feeds explain the Philadelphia counts. Both providers supplied Jaylen Brown, Joel Embiid, Tyrese Maxey and VJ Edgecombe for rebounds and assists. FanDuel also supplied Anfernee Simons and Kentavious Caldwell-Pope for points and threes. bet365 supplied the same four Philadelphia players across all four core categories. Every valid native player in these two matchups survived parsing, identity resolution, cache, API and browser rendering. This proves fidelity to the retained provider responses, not completeness relative to the sportsbooks themselves.

Two separate defects were verified: mobile initially displayed only five rows behind “See all”; bet365’s Alexandre Sarr did not resolve to the verified NBA identity Alex Sarr (1642259) in WAS @ CHI. The mobile preview is removed, and an explicit roster/team-checked alias now resolves Sarr. No roster-only offers were invented.

## Scope and provenance

NBA MIA @ CHA: **0022600104**; FanLine event **36224419**; Movi fixture **203362010**. NBA MIL @ PHI: **0022600106**; FanLine **36224424**; Movi **203362016**. Teams, date and unique kickoff tolerance were checked independently. Provider times differ from NBA times by ten minutes in these records and remain inside the existing one-hour matching tolerance.

Raw/cache evidence was preserved before explicit refreshes, around 21:20 UTC; API responses around 21:26–21:27 UTC. Browser comparisons replay those API responses at 21:27 UTC. Player sets agree across these phases; prices and freshness can differ. Pregame snapshots are retained rather than reconstructed after tipoff. Evidence manifests and source hashes identify each phase.

The following tables count unique people in each exact full-game native X+ family. Wider player props, periods, over/unders and exotics are separately represented in the 47-player reconciliation CSV. Selection IDs are contract IDs, not sportsbook player IDs; the latter are not supplied. Raw name, canonical identity, raw selection labels, categories and thresholds are retained. The two target matchups contain no unresolved native identities.

## Required pipeline tables

Recommendation eligibility below uses the unchanged interactive policy: fresh pregame price, supported history (10 effective appearances), positive estimated edge, decimal odds at least 1.20, and a 70% or 80% mean estimate. Counts denote players with at least one qualifying contract; milestone counts and overlapping exclusion reasons are in candidate-comparison.json. bet365’s retained API prices were already unconfirmed/stale at this phase, so zero fresh eligible candidates is correct. It does not mean its market rows were hidden.

'''
stages=[('Raw provider players','rawProviderPlayers'),('Valid milestone players','validMilestonePlayers'),('Parsed players','parsedPlayers'),('Canonical identities resolved','canonicalPlayers'),('Cached players','cachedPlayers'),('API response players','apiPlayers'),('Rendered players — desktop','renderedPlayersDesktop'),('Rendered players — mobile after correction','renderedPlayersMobile'),('Recommendation eligible — 70%','recommendationEligible70'),('Recommendation eligible — 80%','recommendationEligible80')]
for gid,home,away in [('0022600106','PHI','MIL'),('0022600104','CHA','MIA')]:
 for metric in ('PTS','REB','AST','FG3M'):
  subset={(x['book'],x['team']):x for x in rows if x['gameId']==gid and x['metric']==metric};order=[('fanduel',home),('bet365',home),('fanduel',away),('bet365',away)]
  text+=f'### {away} @ {home} — {metric}\n\n| Stage | FanDuel {home} | bet365 {home} | FanDuel {away} | bet365 {away} |\n|---|---:|---:|---:|---:|\n'
  for label,key in stages:text+='| '+label+' | '+' | '.join(str(subset[k]['stages'][key]) for k in order)+' |\n'
  text+='\n'
text+='''## Explicit answers

1. **Why four Philadelphia players?** Four were actually supplied in both native REB/AST feeds. FanDuel’s PTS/FG3M feed supplied six, which all reached the API and browser; bet365’s supplied four. The exact user-session moment was not retained, so an earlier universal four-player observation cannot be independently reconstructed.
2. **Same four?** Yes: Jaylen Brown, Joel Embiid, Tyrese Maxey, VJ Edgecombe in both REB/AST families and all four bet365 core families. FanDuel’s PTS/FG3M families add Anfernee Simons and Kentavious Caldwell-Pope.
3. **Which raw Philadelphia players?** The native lists above. Wider raw FanDuel player_prop records additionally contain Dean Wade (first-basket-related) and LeBron James (first-three-minute specials); neither has a native core X+ contract in this retained snapshot. Their canonical team assignment comes from the preserved official roster, not a fabricated offer. All broader raw names/selection labels are in the CSV.
4. **Parsing loss?** Zero unique valid native players lost in either target matchup. Repeated identical transport records now deduplicate once; contradictory duplicate contracts remain excluded and diagnosed rather than arbitrarily selecting a price.
5. **Identity loss?** Zero for the target matchups. Across the preserved eight-game slate, one unmatched name was found: Alexandre Sarr in bet365. The explicit alias verifies NBA ID 1642259 against the relevant roster and feed team. Full names/suffixes, accents and punctuation already canonicalize correctly. No starter, bench or two-way gate exists in identity matching.
6. **Did recommendation filters hide markets?** No. The grid groups all board rows. Probability, odds, edge and history screens belong to candidate policies; rejected or unavailable estimates remain visible. Browser tests changed recommendation filters without changing market-player counts. Unresolved identities now explicitly show “Model estimate unavailable — identity not verified.”
7. **Unintended cap?** No parser/API/desktop-grid cap was found. Mobile’s five-row preview hid rows until “See all”; all rows were already in the DOM and are now visible by default. Suggested-leg top-eight ranking, compact suggestion previews, optimizer resource budgets and frozen research sampling are separate from market visibility and are unchanged.
8. **Incomplete/stale cache?** Raw and cached player sets agreed in the retained evidence. bet365’s group polling timestamp was stale by the API audit phase, and the API correctly retained selectable saved references with ineligible fresh recommendations. There is no evidence deployment activity caused the four-player source list. Both deployed code and pre-correction API rendering were verified. Existing revisioned no-store assets remain; the new modules join the same asset graph.
9. **What changed?** An explicit ingestion-only verified alias resolver; all market rows visible on mobile; original sportsbook names/identity status preserved; compact expandable coverage metadata; source snapshot/anomaly journal; one bounded anomaly refresh per five-minute scope through existing quota/cooldown controls; rejection of backward source sequences/times; exact duplicate transport deduplication; persistent Movi error backoff and provider Retry-After handling. Suspensions and withdrawals never restore older offers as current.
10. **How many now?** In the pinned pregame replay: MIL @ PHI FanDuel PTS 12, REB 10, AST 7, FG3M 11; bet365 9 for each. MIA @ CHA FanDuel 13, 13, 12, 10; bet365 10, 10, 10, 9. These are per-category totals across both teams. The release live checks record their own later timestamps and may differ as books change or suspend markets.
11. **Candidate increase?** No identity/candidate-count increase for the two target matchups; eligible native offers already survived. Sarr is a separate ingestion repair, detailed below. Eligibility thresholds, model probabilities and optimizer objectives were not relaxed.
12. **Remaining provider limits?** Neither endpoint proves all sportsbook players were supplied. The documented Movi full snapshot independently confirms the same four Philadelphia core players, but cannot prove the book itself offers only those players. FanDuel NJ and bet365 feed coverage can differ from the user’s regional app. Suspensions, stale polling, unmapped categories, rate limits and source outages remain explicit limitations. Coverage defaults to Unknown, never Complete just because HTTP succeeded.

## Candidate propagation and unchanged computation

`points_feed.run_board` supplies the shared ingestion path. `research_markets.MarketScanner` uses that path, then `trusted_rows` excludes unresolved identities only from model research. `parlay_service.py`, `betslip_advisor.py` and `slate_boost.py` consume its trusted boards; interactive eligibility lives in `web/exact-candidates.mjs` / `web/interactive-evidence.mjs`, and frozen research selection uses its unchanged worker. All four categories and all thresholds enter these consumers before their respective existing policy/search limits. A verified Sarr identity therefore reaches the same candidate inputs without changing a solver. The source-to-consumer tests and full regression cover this wiring; no background pilot was replaced or reconfigured.

The 21-contract Sarr counterfactual uses the preserved raw bet365 board at 21:15 UTC and completed pregame NBA logs. It creates **one** newly eligible milestone at the 70%/1.20×/positive-edge/history screen: **10+ PTS, −170, 73.284% mean**. At 80%, it creates zero. These are offline ingestion-replay results, not new backdated prospective predictions. An exact count of newly feasible six/seven-leg payout-qualified combinations is **unavailable**: this audit did not retain a coherent fresh full WAS @ CHI counterfactual pool. One newly eligible player/stat group establishes an additional choice, not a certified optimal ticket or a fabricated combination count.

## Provider completeness and API evidence

[FanLine Wire’s documented NBA market snapshot](https://fanlinewire.com/docs) describes a full board; the retained response contains ok/state/sequence/markets, with no per-player expected total or pagination cursor. [MoviOdds documentation](https://moviodds.com/doc) describes the filtered odds feed and per-fixture snapshot. No documented pagination cursor applies to these inspected board endpoints, so no speculative pages were requested. Received transport counts match reported counts: /odds 212 matches and 5,900 quotes; MIA snapshot 1,567 quotes / 82 groups, MIL snapshot 1,533 quotes / 72 groups. These totals do not certify full sportsbook player coverage. Two read-only documented snapshot requests were used; no sportsbook scraping or restriction bypass occurred.

[NBA’s Alex Sarr player page](https://www.nba.com/player/1642259/alex-sarr) and the official cached roster verify ID 1642259. The alias only works when that ID exists on the relevant roster with a consistent feed team. Ambiguity stays unresolved; sportsbook selection IDs are never interpreted as NBA IDs.

## Cache and monitoring design

Existing board keys include book, date/game, research season/type and stat; provider normalized cache keys include book folder, date/game/stat. New derived jobs carry an identity version; restarting loads the new resolver and discards old in-memory jobs. The shared board validator used by Lab, Advisor and Boost rejects affected legacy unmatched caches and explicitly old identity versions. MarketScanner also rejects explicitly old identity versions instead of reusing their rows; this changes intake-cache validation only. All historical immutable predictions remain untouched.

`data/market_coverage.sqlite3` is an additive WAL journal with append-only compressed safe raw entries and profiles, per-book/game/category latest pointers, anomaly records and retry results. It records at least 50% total/team/available-player drops, disappearing categories, increased identity failures, explicit partial/page-failure signals and backward source times. Older profiles do not advance the latest pointer; newer suspensions remain authoritative. Disappearance alone never proves intentional withdrawal. A single recheck can be claimed every five minutes per scope and still obeys provider backoff and existing FanDuel budgets. Raw provider/price caches stay independent; the metadata route causes no additional provider/history calls.

Retained history contains 88 scans across 16 scoped series with **zero** observed 50%-drop/increased-identity triggers. This is not proof earlier incidents never occurred. Synthetic anomaly tests are explicitly separate from production observations. The new journal begins at release; historical anomalies are not invented.

The compact UI reports distinct current offers versus saved-only players, four core category load states, unverified identities, latest source observation and Unknown/Partial/Unavailable/Complete. Complete requires verified per-request expected counts and all pages; neither current provider supplies that evidence. Details expand into category counts and reasons. Completeness concerns the provider-supplied pool; optimality claims only concern the loaded eligible pool.

## Reproducibility and tests

From the authoritative source checkout `/Users/jameslyons/projects/courtside-fanduel-source-staging-20261023`, using the project Python environment (the `nba-parlay-builder/reports` copy is a report mirror):

```sh
../nba-parlay-builder/.venv/bin/python reports/market-coverage-audit/analyze.py
node reports/market-coverage-audit/eligibility.mjs
../nba-parlay-builder/.venv/bin/python reports/market-coverage-audit/report.py
../nba-parlay-builder/.venv/bin/python reports/mobile-market-redesign/run_python_tests.py
node --test tests/test_*.mjs
```

For browser replay, start `fixture_server.py` with that Python environment, then `node reports/market-coverage-audit/browser.cjs`. The script uses the installed Playwright Chromium and WebKit runtimes. It makes no production writes or provider requests. The regression wrapper supplies two pre-existing mocked historical clocks; no assertion is skipped. New tests cover 25/26-player multi-threshold ingestion, received partial-page metadata, suspensions, invalid contracts, timeouts/backoff, identity ambiguity/team constraints, original-name preservation, snapshot order, retry bounding and read-only private routing. Browser results cover 64 real-response cohorts plus filter/no-cap/unmatched/partial cases (76 checks).

Frozen computation files (including points.py, recommendations.py, frozen model artifacts/policies, optimizer mathematics/workers, advisor/boost computation, research scheduler, settlement and historical manifests) remain byte-identical. Existing broad source guards were updated only to pin exact approved operational ingestion hashes and the corresponding guard-test updates in approved-ingestion-hashes.json; original historical manifests and all model hash expectations remain intact. Full test logs and live immutable-prefix hashes are retained. Deployment/health/backup verification is in verification.json and deployment.json.
'''
(R/'root-cause.md').write_text(text)
# Minimal standalone readable report; the Markdown and JSON/CSV remain authoritative.
body='<article><h1>Courtside market coverage audit</h1><p>24 October 2026 · pregame evidence</p><h2>What the sources supplied</h2><p>Both feeds supplied four Philadelphia players for rebounds and assists. FanDuel supplied six for points and threes. Every valid native player reached the API and browser.</p><p>Mobile’s five-row preview is removed. Alexandre Sarr now resolves to Alex Sarr using verified NBA ID 1642259. Coverage diagnostics distinguish current prices, saved references and unknown provider completeness.</p><table><thead><tr><th>Matchup</th><th>Book</th><th>PTS</th><th>REB</th><th>AST</th><th>3PM</th></tr></thead><tbody>'
for gid in ('0022600106','0022600104'):
 for book in ('fanduel','bet365'):
  subset=[r for r in rows if r['gameId']==gid and r['book']==book];body+='<tr><td>'+subset[0]['gameLabel']+'</td><td>'+book+'</td>'+''.join('<td>'+str(sum(r['stages']['apiPlayers'] for r in subset if r['metric']==m))+'</td>' for m in ('PTS','REB','AST','FG3M'))+'</tr>'
body+='</tbody></table><h2>Validation</h2><p>592 Python and 257 JavaScript tests, 76 pinned browser checks, 32 live grid comparisons and 2 final summary/scroll checks passed. Existing wagers and forecast payloads retain their original hashes; 870 matching-contract Bayesian means are unchanged. Coverage remains unverified relative to the sportsbooks.</p><p>Preserved source/API phases around 21:20–21:27 UTC. Counts refer to native full-game X+ families; a later live board can change.</p><h2>Evidence and limitations</h2><p>Neither provider certifies all sportsbook player markets. Unknown coverage is shown explicitly. No offers, prices, quotes or wagers were fabricated. Production models and optimization mathematics were preserved.</p><ul>'+''.join(f'<li><a href="{name}">{html.escape(label)}</a></li>' for name,label in [('root-cause.md','Full findings and required stage tables'),('player-reconciliation.csv','47-player reconciliation CSV'),('pipeline-counts.json','Per-team and category pipeline counts'),('candidate-comparison.json','Candidate counts and exclusions'),('sarr-replay.json','Sarr ingestion replay'),('coverage-anomalies.json','Observed anomaly audit'),('verification.json','Regression, preservation and deployment verification')])+'</ul></article>'
(R/'report.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside — Market coverage audit</title><style>body{margin:0;background:#eff4f4;color:#183138;font:16px/1.6 system-ui}article{max-width:1000px;margin:40px auto;padding:36px;background:white;border-radius:14px}h1{line-height:1.2}h2{margin-top:32px}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:12px;border-bottom:1px solid #d7e2e4}a{color:#08745e}@media(max-width:600px){article{margin:0;padding:20px}table{font-size:12px}th,td{padding:6px}}</style>'+body+'</html>')
print('Wrote root-cause.md and report.html')
