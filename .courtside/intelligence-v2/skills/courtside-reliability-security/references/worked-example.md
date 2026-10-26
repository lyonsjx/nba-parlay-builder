# Worked examples: a freshness outage and an account boundary

Both cases are synthetic and independent.

## Case A — “The API is green, but projections are old”

At 18:10 UTC, users report a player still being available after an injury update. Endpoint availability is 99.9% in the synthetic dashboard, but the injury consumer stopped at 17:40. Responses have a recent retrieval timestamp and an old input snapshot. The primary impact is that recommendations may use invalid eligibility.

**Containment:** Within an authorized incident session, prevent new recommendations from being represented as current when the eligibility snapshot exceeds the defined task age. Preserve the last result with an explicit stale/invalidated state if the product permits it. Do not update the input timestamp to suppress the alert.

**Diagnosis:** Compare provider publication age, latest ingested event, queue offset, trusted snapshot time, model input version, and displayed age. In this case, a new provider status failed parsing and the consumer retried the same event forever without quarantine or progress. No credentials or user payloads are needed in the report.

**Recovery:** Add an explicit invalid-event path that preserves raw evidence, records a reason, and publishes an honest completeness state. Repair the mapping after inspecting source semantics. Replay the bounded affected range idempotently, reconcile selected status and counts, then verify fresh snapshot propagation to recommendation and interface. Do not skip invalid events silently to make the queue healthy.

**Indicators:** Keep response availability, useful-fresh recommendation availability, queue lag, and quarantine rate distinct. Alert when fresh eligibility is unavailable for active slates and provide a runbook to inspect the causal stages. The freshness threshold must come from the product's decision window, not this example.

**Evidence:** Inject an unknown enum, replay duplicates, restart after partial publication, verify watermark safety, and walk the stale→recovered user path. Record which checks actually ran. A consumer restart without reconciliation does not prove recovery.

## Case B — “Saved lineups can be fetched by another account”

The endpoint accepts a saved-lineup ID. It checks that the requester is logged in but retrieves by ID without an owner constraint. Hiding the link in the interface does not enforce ownership.

**Boundary:** Actor account A; asset account B's private saved lineup; operation read/export; trusted enforcement in the service/data access layer. Use two synthetic accounts in an isolated test environment.

**Correction:** Scope retrieval to the authenticated actor's permitted tenant/ownership context using the existing authorization model. Apply equivalent checks to update, delete, export, and listing paths affected by the same defect. Use a safe denial response that does not reveal unnecessary object existence. Check caches so an account-scoped response cannot be reused across users.

**Evidence:** A can read A's lineup; A cannot read B's lineup by changing ID; B can read B's lineup; unauthenticated and expired-session requests are denied; affected alternate operations obey the same boundary. Verify that no client-supplied owner ID overrides the authenticated identity.

If a real exposure is suspected, report the scoped evidence and containment options under the user's incident process. Do not enumerate unrelated real users' records to demonstrate impact. A narrow fix and its tests do not establish the security of every endpoint.
