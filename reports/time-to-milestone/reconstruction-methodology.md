## Timing estimands and missingness

`ttm.py` records game/player/team, category, threshold, final statistic/outcome,
first verified event period/raw clock/sequence, actual elapsed game-clock minutes,
regulation-clock elapsed, regulation-equivalent elapsed, fraction of the completed
game, time remaining, OT, quality, threshold margin and provenance. Game-clock
elapsed excludes real-world stoppages; the endpoint does not establish wall time.

Actual game duration is 48 + 5 per overtime. Regulation-equivalent elapsed is
48 × elapsed / completed-game duration. This normalization, completed-game fraction,
actual remaining time, OT and target-game minutes are **postgame descriptive fields**.
None is a pregame feature. Regulation remaining is max(0,48−elapsed), separate from
actual completed-game remaining. OT events keep their actual >48 elapsed time.

Final-confirmed hits have observed completion events. Played appearances that
never reach the threshold retain finalHit=0 and no invented completion time. They
have an explicit observed endpoint/censor record. Missing events are not misses;
DNPs and unverified participation are separate. Fixed-horizon final outcomes remain
available where verified even if timing is missing. Quarter-only sources retain
intervals and no precise completion clock. Counter reversals/revisions need review.

Empirical curves use **all exact-timing eligible appearances**, including misses.
They estimate P(final-confirmed threshold completed by t); terminal misses retain
mass at never-completed. Medians are labelled conditional on hitting. We do not
apply Kaplan–Meier as though game-end termination were independent random censoring.
Checkpoint rates use 12,24,36,43,46,47,48 elapsed regulation minutes. Late regulation
hits are 43–48; OT hits are separate. A completed-game last-five definition is
available from actual remaining time but never substituted for a pregame horizon.
Raw margins remain category-specific; points and assists margins are not pooled.

## Official-only corrections

The descriptive runtime cache identifies each revision by both the event archive hash and a hash of the official final identity/status/player totals used for reconciliation. A later official-only correction triggers a new cached reconciliation even if the archived event feed is unchanged. The previous derived revision remains immutable; changed retrieval timestamps alone do not create correction vintages. Official corrections can withhold timing without changing wager settlement or historical forecasts. A regression fixture verifies this path and that cached reconciliation needs no new provider request.
