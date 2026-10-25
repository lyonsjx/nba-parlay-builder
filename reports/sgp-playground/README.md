# Interactive What-If SGP Playground

Development, tests, benchmarks and browser QA run on Black-Box. hoxbox serves the
cache adapter and static UI only. No training, historical simulation, new
probability engine, market adapter or production policy is introduced.

## Architecture

`web/sgp-playground.js` opens a native modal from Builder, My Slip or Parlay Lab;
existing mobile navigation is untouched. `sgp-playground.mjs` owns deep-cloned
scenarios. It calls the existing `analyzeSlip(..., readOnly: true)` for ordinary
recalculation: no solver runs. That function reuses the production Bayesian row
snapshot, independence baseline, funding/boost math and compatibility evidence.
It does not fit or alter a probability. Missing estimates remain unavailable.

An aging same-day scheduler schedule remains available as labelled research
context. Explicit copy validation calls the existing shared NBA schedule loader
(not a sportsbook adapter) and requires a current pregame schedule twice around
compatibility checking. This can refresh NBA schedule data once through its
existing cache/backoff; it never requests new odds.

The private `GET /api/playground?book=...&game=...` reads the existing
SelectedGameLab `selected_pool`, candidate aggregation, NBA schedule cache,
compatibility observations and availability annotations. It never calls select,
maintain, a scanner, a provider, forecast capture or a model estimator. Newer
empty/withdrawn boards remain authoritative under the existing aggregation rules.
Unknown market completeness stays unknown; the general browser is not filtered.

One/two-leg, unlocked and rebuild searches explicitly run the existing Advisor and
exact/conditional solver in a browser Web Worker (3-second search / 5-second hard
worker limit). Edits, close and cancellation terminate the worker. A narrow
optional `neighborhood` flag exposes one or two substitutions; default `auto`
retains the original one-then-two policy. Rebuilds retain locks and use the chosen
count. Advisor proposals are improvements under its existing constraints; a
feasible but lower-probability different-count ticket is not promised as an
improvement. Manual adding/removing always supports comparing counts 1–8.
No expensive search is installed or scheduled on hoxbox.

## Scenario data model and isolation

Version `sgp-playground-v1`: one `gameId`, one `book`, name, 0–8 contract snapshots,
canonical lock keys, funding/stake/boost/return-target/min-hit settings, current
exact quote, up to ten invalidated quote observations and timestamps.

Each contract carries stable NBA player ID, offered metric/threshold, exact book,
game, individual price/time and original Bayesian evidence. PTS, REB, AST and
FG3M are editable, matching existing candidate discovery/copy primitives. Copied
non-core originals remain reference-only when the core cache cannot support them;
no replacement probabilities or prices are synthesized.

Changes are immutable deep copies. Locked legs cannot be changed/removed, even by
proposal application. A player/stat group has one threshold. Game/book are fixed
within a scenario. Starting empty uses the selected schedule context; copying a
slip or loading a Lab recommendation uses its own exact scope. Lab promotions
are not inferred as new offers; verify the sandbox's editable funding/boost terms.

Only `courtside-sgp-playground-v1` localStorage is used. Up to twelve saved
scenarios plus a draft, bounded to 1.5M string code units. Invalid/oversized storage
is preserved and not silently overwritten. No actual slip, book drafts, bet log,
feedback database or shadow record is used for persistence. Saved scenarios are
browser-local and are not synchronized across devices. Cross-tab storage changes
warn without changing the open ticket. The comparison table uses same-game/book
scenarios and identical currently cached observations; other scopes can be loaded
explicitly without merging tickets.

## Probability, prices and quotes

The displayed joint probability is the unchanged independence product, explicitly
unvalidated for SGP dependence. Same-player and logical implication warnings use
the existing compatibility module. The weakest metric is the smallest individual
estimate; it is unknown if any required probability is missing. Hypothetical odds
multiply individual decimal prices; returns and net-if-won reuse cash/free-bet and
profit-only boost math. Preferred-target status is a comparison, not an executable
price or proof of value. No payout discrepancy correction is invented.

An actual exact-ticket quote requires explicit acceptance of the complete ticket
and financial terms. The existing quoteSnapshot/checkExactQuote bind it to book,
contracts, individual price signature, funding/stake/boost and observation time.
The unboosted quote is entered separately from the profit boost. Selections,
individual price or financial changes clear it and retain its old identity/time
in the local quote history. Undoing a change cannot reactivate it. A fresh exact
quote is never silently recovered from another ticket's evidence. A copied
current-slip quote can remain only for an identical, current contract set.
Stale/withdrawn prices can be inspected as labelled references, never copied as
current prices. Ordinary view refresh is once per visible open modal per minute,
cache-only, with aborts and generation checks.

## Explicit copy boundary

Only a click on **Copy Scenario to Slip** can call the existing slip mutation
primitive. It first reads a fresh cache snapshot, checks the selected Builder
scope, pregame status, exact offered contracts, unchanged individual prices and
compatibility. Private POST `/api/playground/verify` validates 1–8 same-game/book
contracts, fresh prices, original identities/terms, confirmed data problems and
availability, invokes the existing bounded compatibility engine (not optimizer),
and re-reads the cache fingerprint after that check. Changed/empty/withdrawn,
started/moved games, conflicting observations or invalid odds fail closed.

The browser checks that neither scenario nor actual slip changed during this
round trip, repeats its scope check, and calls the **same existing Lab copy
callback**, extracted byte-for-byte. Existing quote validation runs again; only an
exact still-valid scenario quote can transfer. No wager is placed or logged. Code
and HTTP verification write no database. Background collection and settlement
remain owned by their original scheduler/services.

## Tests and reproduction

On Black-Box:

```sh
PYTHONPATH=tests:. .venv/bin/python -m unittest test_sgp_playground
node --test tests/test_sgp_playground.mjs
node reports/sgp-playground/browser-check.cjs
node reports/sgp-playground/benchmark.mjs
.venv/bin/python tools/courtside_release.py test
```

Fixtures contain synthetic odds/probabilities and no provider credentials. Browser
QA covers Chromium/WebKit at 375×812, desktop, slip isolation, threshold/player/stat
changes, add/remove/locks, quote invalidation, cancellation, saved comparison,
persistence, rejected and explicit successful copy. No physical monitor settings
are changed. Complete suite logs and receipt are in `test-results.json` and test
logs. Scoped reversible patches preserve old protection hashes and all frozen
models/forecasts; historical manifests are not rewritten.

Benchmarks separately measure eight-leg cached calculation and synthetic DOM
interaction. They are not accuracy or production capacity claims. Deployment
uses the existing exact-file/clean-commit/test-attestation helper, recent completed
backup plus off-host verification and an idle guarded restart window. See
`deployment-verification.json`, screenshots and `report.html` for executed results.
No schema migration is needed. Production smoke checks never copy a real scenario
into the user's slip or trigger a paid feed.
