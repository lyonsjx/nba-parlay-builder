# Evidence and summary methodology

## Cash

Use the existing audited `bet_accounting` implementation, integer cents and its
actual-wager scope. Archived records and research/hypothetical tickets are
excluded. Cash stake is the recorded cash outlay; free-bet face value is separate,
with zero cash stake. Automatic NBA wins/losses and multiplied/quoted/boosted
potential returns do not establish an actual payment. Only valid dated manual
sportsbook settlement metadata establishes user-reported confirmed cash. Courtside
does not independently retrieve a bookmaker payment ledger.

Whole-slate cash returned, net P/L and ROI are Unreconciled unless every included
wager is confirmed. A confirmed subset is explicitly labelled and matched to its
own stake. No missing return becomes zero. Invalid stake/funding/currency requires
review. Valid refund, void, cash-out and free-bet handling is inherited, not
reimplemented. A known empty cohort shows zero cash, with ROI undefined.

## NBA tickets and milestones

Match wager ID and exact game/player/stat/threshold contracts. Only existing final
NBA diagnoses with all legs gradable count as complete wins/losses; missing stats
and DNPs are unresolved. Near miss means exactly one failed leg on a fully graded
ticket. Individual hit rate deduplicates exact milestone events across wager and
book references, but nested targets/shared players remain dependent. Conflicting
final outcomes are excluded and completion is withheld. A high-confidence miss
requires an exact archived forecast generated before tipoff and at least 90%
probability; it is an observed miss, never a causal explanation or model defect.

## Models

Read saved Model Health only, maximum age 36 hours. Verify the production identity
and integrity. Calibration statements require the saved grouped interval plus a
complete report, at least 30 representative forecasts, 12 game dates and six
independent overlap blocks. Without that interval/evidence, say insufficient or
monitoring. Shadow readiness requires actual paired same-cohort intervals, at
least 30 tickets and six blocks; no ranking or promotion occurs. Drift uses only
saved supported production-window verdicts, with Watch separate from confirmed
drift. One slate is not an efficacy study. No reserved strategy outcomes are newly
graded and no prospective training reservation is released.

## Operations and learning

Quality receipt must be at most 180 seconds old. Aggregate market coverage, NBA
and market freshness, collection/archive, settlement and local/off-host backup
checks. Unknown is never healthy; backup health requires both receipts. Missing
markets/withdrawals are not automatically software defects. Confirmed problem
statements require an explicit confirmed flag in the saved check. Every snapshot
retains evidence times; it describes that check, not perpetual live health.

Research notes are reviewed, dated, source-hashed findings from existing reports,
shown for seven days with explicit research-only status. No automated discovery
of causal stories or production influence is claimed. Every brief says that this
monitor changes no model, optimization, recommendations or stakes. Technical
links lead to cash reconciliation, ticket diagnostics, Model Health and the
frozen shadow dashboard. Original reports and hashes remain untouched.
