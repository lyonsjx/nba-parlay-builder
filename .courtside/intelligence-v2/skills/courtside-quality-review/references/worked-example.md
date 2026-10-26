# Worked example: “78% confidence” is ready for review

Synthetic change: a developer adds a green badge beside a player forecast. The badge reads “78% confidence”, and a screenshot looks coherent at desktop width. The implementation passes a type check and component render test.

## Claim map

The PR description claims the badge makes forecasts easier to trust and represents model confidence. Inspect the output contract. The number is actually `P(points >= 20 | available inputs)` for the next scheduled game. The probability comes from a separate model version from the point estimate. Its latest evaluation uses a random split of same-game snapshots. The screen has no meaningful stale state at 390px because its timestamp is hidden behind hover.

| Claim | Evidence | Assessment |
| --- | --- | --- |
| Badge renders | Component test and screenshot | Supported for the inspected state |
| Number is generic confidence | Event-probability contract | Contradicted |
| Probability is validated | Random snapshot evaluation | Invalid for future-use claim until leakage is resolved |
| Mobile communicates status | Hover-only timestamp | Fails touch access for essential age information |
| Values form one coherent result | Mixed model/input versions | Requires explicit reconciliation or separate labeling |

## Findings

**Blocker — misleading statistical claim:** Under the current label, a user may interpret 78% as confidence in the point forecast. Name the event and horizon, and establish a valid evaluation before making reliability claims. Rewording cannot fix an invalid model evaluation.

**Major — essential status lacks touch/keyboard access:** On a narrow window, a user cannot inspect data age through the available interaction. Provide visible status or an explicit accessible control; verify the intended path with touch and keyboard.

**Major or blocker depending on use — mixed versions:** The response combines outputs that may refer to different input states. Trace their provenance. Return one coherent snapshot or distinguish outputs so the user is not led to compare incompatible assumptions.

## Corrective route

Science owns event semantics and chronological grouped validation. Data engineering verifies point-in-time inputs. Software carries coherent versions and status. Design uses a label such as “Chance of 20+ points next game” only when the number supports that meaning, and places the age where it affects the decision. Review rechecks the complete result.

If the user requested review only, report these findings without editing. If fixes were authorized, carry them through the relevant checks. Do not silently delete the feature to avoid the statistical work unless the scoped product decision supports that change.

## Qualified conclusion

The initial checks establish that the badge renders; they do not establish its meaning, predictive validity, or mobile usability. The readiness decision is FAIL for the claimed feature until those boundaries are resolved. If the final evaluation cannot be reconstructed, a truthful unavailable state or a clearly limited experimental result may be the supported outcome, subject to the user's requirements.
