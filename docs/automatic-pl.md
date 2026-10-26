# Automatic bet-log P/L

The Bet Log and saved Daily Briefing display tracked cash return, net P/L and ROI
from the existing server-normalized outcome calculations. An NBA-graded win or
loss no longer needs manual confirmation to count toward these totals.

Returns use the original logged stake, price, funding and profit boost. Recorded
actual payouts take precedence, preserving exact credited cents. Net P/L subtracts
only the cash stakes matched to resolved returns. Pending/review tickets are not
losses; unpriced final outcomes remain unknown. Bonus bets have zero cash outlay.
Archived and research/hypothetical tickets remain excluded.

The tracked total is a mixture of calculated results and recorded payouts. It is
not relabelled as independently verified sportsbook cash. The optional accounting
details preserve the separately recorded payout subtotal. No existing ticket is
silently marked confirmed or rewritten. Historical briefing snapshots remain
unchanged; their existing comparison fields now render in the main financial row.
An old snapshot without usable amounts links to the current journal.

“Record payout / correction” saves an explicit user-entered amount and retains the
existing server correction history. Save itself is the explicit action; there is
no second mandatory acknowledgement checkbox. The optional bulk tool still
requires selecting particular records and entering actual amounts. Opening either
form never writes records. Automatic NBA grading and its scheduler are unchanged.

Development, fixture/browser tests and full regression run on Black-Box. This is a
four-file static frontend release, with no schema migration, database rewrite or
service restart. Generated verification and screenshots: `reports/automatic-pl/`.
