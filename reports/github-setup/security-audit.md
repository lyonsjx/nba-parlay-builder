# First-publication security audit

The publication target is private. No credentials or private wager records may be
pushed even to that target.

The audit covers all 58 starting commits and all Git blob objects, the tracked
source tree, untracked/ignored first-party paths, and a first-party working-tree
Gitleaks scan. Third-party dependency caches and Git internals are inventoried
separately. SQLite/database magic, WAL/SHM files, private configuration, logs,
backups, raw account exports and large generated artifacts are blocked from the
source index. All current production/research SQLite snapshots remain ignored.
Safe `.env.example` templates contain no real credential.

Gitleaks 8.30.1 was downloaded from the official release and checksum verified.
The initial full-history scan raised 29 alerts: 23 exact SHA-256 hashes of Git
source blobs, five existing Git commit IDs in baseline metadata, and one synthetic
browser-fixture simulation cache identifier. These were individually verified as
non-credentials. `.gitleaksignore` records only their immutable historical
fingerprints; it does not exempt future commits or whole files. A provider-specific
FanLine Wire credential detector supplements the standard rules. No confirmed
credential was found in the starting published history.

The ignored first-party working-tree scan produced many repeated hash alerts in
release/audit reports. Those raw reports stay local and are not publication
inputs. No FanLine Wire key was detected there. Scanner reports are redacted;
secret values are never printed. Exact provider/key checks were also performed
across Git blob objects. The high-confidence index guard is a separate CI gate.

This is a bounded audit, not proof that every possible credential format can be
recognized. Future findings fail closed. If a real secret is discovered in
history, stop the push, revoke/rotate the credential as appropriate, preserve an
offline original repository, and prepare an explicitly approved sanitization
plan. Never silently rewrite history or force-push. No history remediation was
needed for the reviewed findings.
