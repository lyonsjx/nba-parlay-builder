# Worked example: a late response shows the wrong player

Synthetic application behavior; pseudocode is illustrative and must be adapted to the actual framework.

## Reproduction

Select player A, then immediately select B. Request B completes first and displays B's forecast. Request A completes later and overwrites the numbers while the heading still says B. A successful request and valid numeric values hide a wrong-entity defect.

The invariant is: displayed result identity equals the active selection identity, and result metadata belongs to the same accepted response. Aborting A is useful but does not fully establish the invariant.

## Implementation shape

```typescript
let activeGeneration = 0;

async function selectPlayer(playerId: string) {
  const generation = ++activeGeneration;
  setSelection(playerId);
  setResult({ kind: "loading", playerId });
  try {
    const response = await fetchForecast(playerId);
    const result = validateForecast(response);
    if (generation !== activeGeneration) return;
    if (result.playerId !== playerId) throw new Error("identity mismatch");
    setResult({ kind: "ready", ...result });
  } catch (error) {
    if (generation !== activeGeneration) return;
    setResult({ kind: "error", playerId, message: safeMessage(error) });
  }
}
```

In a component, bind this ownership to its lifecycle and query library rather than copying a global variable. Include game/horizon and input version in the acceptance rule if those can change. Invalidate pending generations on disposal as appropriate. A query cache may already provide most behavior, but verify its keys and subscriber semantics.

Do not preserve A's numbers under B's heading while B loads. If retaining a last result is useful, keep it clearly associated with A and visually distinguish it from B's pending state. Never spread unvalidated payload fields over controlled state; the illustrative spread above assumes the validator's exact return shape.

## Meaningful checks

Use controllable promises: initiate A, initiate B, resolve B, assert B identity and values, resolve A, assert B remains. Repeat with A rejecting after B succeeds. Test B failing while A later succeeds; the visible state must still belong to B. Dispose before completion and confirm no state commit occurs. Add zero-valued forecasts and a response with a mismatched player ID.

A test that only selects A and awaits its response misses the defect. A screenshot of B after a slow manual click misses the critical ordering. The check must control completion order or reproduce it reliably.

## Integration handoff

Design verifies that loading/error copy names the selected entity and retry retains the selection. Data engineering verifies canonical provider mapping if identity validation fails. Science is involved only if target or uncertainty semantics change; fixing request ownership does not require retraining a model.

Completion evidence consists of the controlled-order regression, relevant contract checks, actual repository checks, and an observed user path if available. State any untested lifecycle or cross-tab behavior that materially limits the result.
