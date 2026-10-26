---
name: courtside-quality-review
description: Review Courtside changes and readiness by mapping product, model, data, code, optimization, and operational claims to evidence. Use for cross-discipline review or release assessment; do not add release actions to a review-only request.
---

# Review the evidence and integrated result

Evaluate the requested scope and changed boundaries. Prioritize defects that affect correctness, usability, validity, security, and recoverability. Do not substitute a large checklist for examining the actual artifacts.

Read [references/standards.md](references/standards.md) for claim/evidence matching and severity. Read [references/worked-example.md](references/worked-example.md) for a probability-label review that crosses design, science, and data timing.

## Establish review scope

Read the request and applicable repository guidance. Identify the diff, artifacts, intended behavior, stated evidence, and authorization. A review-only request authorizes inspection and reporting; do not silently fix, commit, publish, or deploy. An implementation request may include review and repair within its scope.

List changed surfaces and their important boundaries. Select specialist checks based on consequences, not file extensions. A one-line change to feature timing may require a serious validation review; a CSS alignment change usually does not require retraining.

## Build a claim map

For each material claim, identify its supporting artifact, actual check, result, and limit. Separate implemented behavior, local verification, historical validation, operational observation, and proposed work. A passing syntax check supports parseability; it does not prove model validity or task usability.

Inspect source evidence when available. Do not accept a summary that says “all tests pass” as proof of unrun UI, model, or restore checks. Avoid rerunning expensive or unrelated checks if existing trustworthy evidence is sufficient and current.

## Trace the critical path

Follow one representative entity from source identity/time through features/model, decision logic, API state, interface meaning, and failure handling for the surfaces affected. Check that versions, horizon, units, eligibility, and missingness agree. For narrow tasks, trace only the changed boundary and its consumers.

Use adversarial but realistic cases: zero versus unavailable, repeated snapshots, out-of-order responses, late corrections, infeasible constraints, stale data with a successful response, and unauthorized object access. Choose the cases justified by the change.

## Report actionable findings

State the concrete defect, trigger, consequence, evidence/location, and correction direction. Rank severity by user harm and validity, not personal preference. Distinguish confirmed findings from questions or untested risks. Do not invent findings to fill a quota.

If fixes are authorized, resolve them and verify the relevant behavior. If review-only, provide the findings and readiness decision without modifying artifacts. If the evidence is incomplete, say what cannot be concluded and name the smallest check needed.

## Readiness decision

Use PASS, FAIL, NOT RUN, and NOT APPLICABLE with reasons for selected gates. A blocker prevents an unqualified readiness claim. A bounded exception needs a named owner, consequence, compensating control, and recheck/expiry; it cannot override authorization or justify invalid science.

Return findings first when defects exist, followed by the overall evidence and limits. When no actionable finding exists, state that and describe the relevant checks and residual uncertainty. Do not claim absence of all defects or certify the whole application from a scoped review.

### Gate

The review is complete when material claims have evidence, changed boundaries have been traced, findings are actionable, and the conclusion matches the scope actually examined. Publishing a release is a separate action requiring existing authorization; a successful review does not create that authority.
