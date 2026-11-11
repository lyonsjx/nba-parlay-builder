# Courtside UX patterns

## Hierarchy
Current game/book/status → decision content → primary action → evidence → advanced diagnostics.

## State persistence
One authoritative selected game ID, sportsbook, category, filters and scroll position. Validate saved context and ignore stale async responses. Never silently switch game or book.

## Empty/error states
- Empty: nothing selected; offer next action.
- Loading: real operation with bounded wait; progress only if measured.
- Unavailable: provider has no current offer.
- Incomplete: missing categories/pages.
- Stale: historical snapshot, nonactionable where appropriate.
- Failed: explain error and provide working retry.
- Unsupported: explain provider/model limitation.
No indefinite spinners, repeated warnings or fake controls.

## Data truth
Separate live quotes, saved historical prices, multiplied hypothetical prices, experimental estimates and confirmed cash settlements. Changing a ticket invalidates its quote. Unconfirmed bookmaker cash must not be shown as realized P/L.

## Interaction
Immediate visible feedback for every click; duplicate submission protection; clear errors; preserve scroll and selection. No automatic bet placement.

## Density
Compact, Standard and Research alter spacing and optional detail, never probability, price, eligibility or calculations.
