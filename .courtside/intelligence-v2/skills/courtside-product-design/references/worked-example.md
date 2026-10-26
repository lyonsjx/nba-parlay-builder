# Worked example: compare two players without losing context

Synthetic product case. Player names and values are invented. The widths are web test fixtures, not universal Material breakpoints.

## Problem

The current page has twelve equal-size cards, ambiguous “confidence” percentages, icon-only actions, and a desktop table squeezed into a 390px window. The primary task is: “Compare two players' next-game points forecasts and recent performance, then keep or change my selection.”

The existing fields provide a points estimate, an 80% prediction interval, last-five-game mean, forecast generation time, model version, and input status. Science must confirm the interval's meaning and empirical coverage before its description is finalized.

## Information and interaction

The page begins with slate/date and selected players, followed by a comparison of next-game points, interval, recent mean, and input status. Secondary details include minutes assumptions and historical game log. “Add player” is explicit. Each selected player has a named remove action. Two slots are shown because the task currently supports two; this is a product choice to confirm, not an algorithmic limit.

Use “Next-game points estimate: 24.6” and “80% prediction interval: 18–32 points” only after scientific confirmation. Use “Last 5 completed games: 22.4 points per game” with sample count if fewer games exist. Do not rename an interval “80% confidence in scoring 24.6.” Show “Generated 6 minutes ago” and a specific stale-input notice when relevant.

## Layout specification

| Test fixture | Composition | Interaction |
| --- | --- | --- |
| 390×844 | One comparison workspace; selected players in two compact columns; picker on a separate view or accessible dialog; details below | Explicit Add/Remove; Back restores picker query and list position |
| 768×1024 | Compare workspace with more descriptive metric rows; picker can use a larger overlay | Keep selection and query when overlay closes |
| 1440×900 | Search/results pane beside comparison workspace; shared metric rows aligned across players; details in supporting area | Keyboard moves through results; Add announces updated selection without stealing focus |
| 844×390 | Short-height layout; avoid oversized header; ensure action and result remain reachable | No modal whose content or close action becomes unreachable |

Do not hide the second player's uncertainty on narrow windows. If metric rows cannot fit legibly, stack metric groups with both players adjacent within each group rather than forcing the user to remember values from separate screens.

## State specification

| State | Display | Recovery |
| --- | --- | --- |
| Loading new selection | Preserve selected names; label pending values | Allow cancellation/change; ignore late old response |
| No search results | Query repeated in message; useful filter context | Clear filters or edit query |
| Forecast missing | “Forecast unavailable”; historical values remain | Explain available reason; retry if transient |
| Input stale | Last valid estimate with explicit stale notice if use is allowed | Refresh or inspect input status; do not imply freshness |
| One player fails | Keep the other player's data and all selection | Retry affected player |
| Zero points estimate | Numeric zero with normal units | Do not render as missing via truthiness |

## Reviewable acceptance

Check selection, removal, query restoration, resize persistence, keyboard order, accessible names, announcements, and partial-error recovery. Stress with long names, 3-digit values, absent interval, and large text. Compare rendered screenshots at the four fixtures, then exercise interactions; screenshots alone cannot close the focus and race-condition checks.

A successful design review explains how the hierarchy supports comparison and records actual observations. An implementation handoff specifies the request identity rule, interval semantics, and status contract. If these remain unresolved, label them as dependencies rather than inventing working behavior.
