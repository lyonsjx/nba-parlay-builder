# Apply the reviewed interface changes

The user approved applying the whole-app interface changes on 26 October 2026. The earlier [review](interface-review-20261026.md) is retained as a record of its original findings, including its then-failing audit gate.

## Release-gate correction

The existing `AGENTS.md` is unchanged. Commit `3d3adb73de9e10837a736c6a7349ca2a21b26227` appended only the marked Courtside Engineering Intelligence v2 integration block to the prior policy. Its previous bytes exactly match commit `5b3d49a60302c3628f7a5a15cc7b785ddeca4c07` and the historical GitHub-setup audit's expected hash.

The new [integration audit](intelligence-integration-audit.json) records the exact addition and hashes all 87 installed package/skill files. A dedicated helper projects that exact addition out only when older source audits request the pre-installation policy. It rejects any other policy edit, including a changed safeguard. Current-policy and package-integrity tests inspect the installed bytes directly. No installed instruction, skill, package manifest, historical source manifest, deployment guard or test assertion was weakened or rewritten.

The [interface scope record](interface-review-source-hashes.json) includes the new helper, tests and CI classification. The approved application assets are unchanged from the reviewed UI. Full Python regression now passes 1,154 tests; the JavaScript regression passes 625. Package integrity, synthetic checks and package unit tests are checked separately. Detailed output is retained locally under `reports/interface-review-20261026/` and `/tmp/courtside-whole-app-20261026/`.

## Production observation before application

At 12:43 UTC, the existing hoxbox service was active with PID 3067356 and restart count 0, and `/api/health` responded successfully. `/api/version` reported complete release `r-20261026t053925z-5b3d49a60302` with matching installed source. A read-only checksum comparison found no production source drift.

The deployment guard refused to proceed because the existing scheduler reported `status=stopped`, `error=database is locked` and `leaseOwned=false`. Its last successful schedule check was 08:16 UTC; the next scheduled window was 19:00 UTC. The research-run queue contained no planned/retry/running rows in the sampled read. Actual-bet settlement, Model Health and Boost were idle; shadow settlement was running during the observation, with no reported error. No database repair, recovery, scheduler enable, duplicate worker, service restart or guard bypass was attempted.

The production failure is independent of the UI diff and is not fixed by static asset deployment. Production application must wait until the existing scheduler is healthy and the guarded helper accepts the release. Record any eventual deployment receipt separately rather than rewriting this observed state.

## Operating-policy completion

Development and testing machine: Black-Box. Research execution: none in this apply step. Proposed deployment scope: the 16 reviewed `web/` assets plus the current influence-map pins; no backend, forecast, optimizer, accounting, model, database or scheduler source. Actual production deployment at the time of this record: deferred by the health guard.

Database migrations: none. Production service restarts: none. Scheduler/settlement status: as observed above; scheduler unhealthy. Unrelated untracked design-governance files remain preserved. Real-device and production-only UI state limitations from the earlier review remain. No policy deviations or production repairs were performed.
