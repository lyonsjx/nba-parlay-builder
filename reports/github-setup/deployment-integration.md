# Manual, traceable production deployment

The existing `/api/version` reports installed Git commit, release ID, frontend
asset revision and loaded backend revision/hash. The installed release manifest
records the deployment timestamp. `python tools/github_release.py version` reads
both and returns one compact version record without modifying production.
It detects incomplete/mismatched installations. Production remains non-Git; do
not replace its databases, credentials or native dependencies with a clone.

`tools/github_release.py preflight` verifies a clean local `main`, the exact
GitHub `main` commit, the expected private origin, disabled Pages and successful
Courtside CI for that commit. `prepare` performs that check, then delegates to
the existing `tools/courtside_release.py` changed-file release process.

The existing local full regression, source-bound attestation, frozen model hashes,
backup/off-host verification, scheduler/settlement guards, exact-file staging,
rollback copies, readiness checks and smoke tests are retained. CI adds no
production authority. Deploy and verify continue through the existing helper.

The installed production release is tagged only at its verified source commit.
Frontend and backend release metadata can differ after a static-only release;
read the explicit backend identity and complete runtime file hashes rather than
assuming every running component equals the newest development commit.

No production code rollout, database migration, service restart, scheduler
reconfiguration, model activation or wager operation is part of this setup.
