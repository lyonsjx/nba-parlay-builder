# Workspace UX integration

The six additions extend the verified Material shell. `app.js`, `points.js`, the
existing Explorer and Lab controllers still own game, book, selections, feeds and
calculations. No backend, model, optimizer, settlement or wager schema changes.

## Context

`workspace-context.mjs` is a persistence adapter, not a second runtime store.
It whitelists stable game/player IDs, book/stat, contextual tab, display filters,
player sample/venue/tab and at most 24 bounded scroll positions. URL selections
win, including an explicitly cleared game. Ticket contents, stakes, quotes,
financial returns and credentials are excluded. Existing separate draft and
Playground storage is retained unchanged. There are no accounts; preferences are
scoped to the browser profile. Shared browser profiles share those preferences.

`ux-workspace.mjs` connects that adapter to the existing shell. It restores market
scroll only after visible content is ready and cancels pending restoration on
user interaction. A saved game outside the current slate is retained and explained;
it is never substituted. Started/final games keep reference labels and existing
pregame restrictions. Existing generation/abort guards reject superseded requests.
Market-history polling stops after 12 loading responses or 45 elapsed seconds;
each request has a 15-second ceiling. Collection remains independent.

## Actions and states

Market selection, book and game controls remain directly available. Scan, refresh
and Playground use the existing single Tools menu. Balanced Copy to Slip and slip
analysis retain primary emphasis. Quotes, stake/boost preferences and diagnostic
controls stay one disclosure away. Results exposes its existing ticket review above
advanced diagnostics. Primary Players navigation opens the workspace; contextual
player links retain their existing accessible dialog.

`ux-states.mjs` supplies escaped empty/loading/unavailable/incomplete/stale/failed/
unsupported/unknown patterns with a restricted recovery-action vocabulary. Provider
messages and source details remain expandable. Requests use real counts or job
states, not inferred percentages. Existing saved-price and cash-reconciliation
labels remain authoritative. Live network failures back off to 120 seconds;
normal live polling stays at the existing 15-second interval while visible.

## Evidence charts

Small native SVG/HTML charts use current cached fields. Market evidence compares
model probability to `1 / decimal odds`, with percentage-point differences and
supplied marginal uncertainty. Prices include bookmaker margin; a difference is
not verified profit. Historical TTM curves and successful completion histograms
use verified saved events, with misses kept separate. Explorer minutes histograms
are observations, not projections. Missing expected minutes remain unavailable.
Lab comparisons distinguish outlined hypothetical returns from exact quoted
markers validated by existing quote logic. Insights calibration and joint-model
scores load on disclosure; joint comparisons use the original-supported common
four-model population. Missing historical calibration bins are not reconstructed.
Accessible values/tables accompany charts. No chart changes inference.

## Density and feedback

Settings offers Compact, Standard (default) and Research. One stylesheet changes
spacing tokens, metadata and supporting-detail visibility; Research expands
existing evidence. Contracts, odds, model selection, prices and calculations are
identical. Mobile controls retain 44px targets. The local density key contains only
the selected preset.

Motion uses short opacity/transform or colour transitions. Only newly added slip
rows animate; unchanged market/slip markup is retained. Changed prices receive a
brief labeled outline. Removal restores focus and uses the existing toast. Reduced
motion disables nonessential animation. Existing native dialogs retain their
focus, Escape and scroll-lock behaviour. No command palette, notification centre
or keyboard-shortcut system is added.

## Reproduce

Run `node --test tests/test_ux_intelligence.mjs` and the complete regression commands
in AGENTS.md. `tools/ux_intelligence_audit.py` records this release's scoped source
delta against e750991 without overwriting earlier protection manifests. The guard
chain reverses reviewed deltas before running historical byte-level assertions.
Generated browser, screenshot and timing evidence is retained on Black-Box in
`reports/ux-intelligence/`; it must not include credentials or actual wager details.
