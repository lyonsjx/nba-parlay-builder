# Selected-game Lab cache observations

Live PR #13 verification completed a five-leg FanDuel result in 6.2 seconds,
then exposed a separate refresh failure: `Generated SGP differs from its
discovered market snapshot`. The decision cache intentionally excludes changing
observation timestamps and descriptive availability context. Its saved tickets
still contained the older full rows, which failed the strict current-snapshot
validator on reuse. The prior context-refresh test checked retained display
data but omitted the failure state.

The repair rebinds cached selections to actual current source rows only when
all decision fields still match. Full contract, identity, lock and snapshot
validation then runs unchanged. New source timestamps are used as received;
the app does not restamp old prices. Changed prices, models, eligibility or
confirmed unavailability still invalidate the decision fingerprint. No model,
solver objective, scheduler, feed, wager, preference or database schema changes.

Focused regressions cover context refresh without duplicate run records,
renewed observations after the prior timestamps expire, unchanged probability
and ticket identities, rejection of a corrupted cached model, and rejection of
expired prices without a new observation. Two refresh regressions fail on the
deployed source and pass with the repair.

Historical audits and frozen authorities remain unchanged. The new scoped
record is `docs/lab-cache-source-hashes.json`. This document describes the
source change; deployment and live acceptance must be reported separately.
