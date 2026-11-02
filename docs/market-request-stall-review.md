# Bound market reads to the requested matchup

Repeated selected-game Lab refreshes were reading all current-slate boards from
the research archive. SQLite's chosen join order scanned historical market rows
before filtering runs by date. The live archive was 2.25 GB. During the reported
assists timeout, static and health requests also timed out, while the service was
at its 2 GiB memory-high threshold with substantial memory and IO pressure. This
is a confirmed expensive request path and a plausible contributor to the incident;
the evidence does not establish it as the only cause.

The market reader now starts with the small run journal and uses the existing
scan primary key. Selected-game loading filters the matchup before fetching
payloads or copying in-memory boards. Automatic whole-slate collection retains
its whole-slate scope. Ticket verification uses the same selected-game read.
The optional scoped loader preserves existing two-argument integrations.

Newest-observation ordering, row-ID tie breaking, withdrawals and error boards
are unchanged. No old successful offer substitutes for a newer withdrawal.
Probability calculations, solver objectives, user selections, providers, frozen
model files and original research evidence are unchanged. No index or migration
is needed. The current runtime influence map records the new source identities;
historical manifests stay byte-identical and their tests reverse only this patch.

## Evidence and checks

A single read-only production probe of the indexed selected-game query returned
four Cavs–Thunder boards in 0.135 seconds. No production benchmark of the costly
old query was repeated. A synthetic 10,000-row archive test enforces a database
instruction budget rather than a machine-dependent wall-clock threshold.
Selected-game tests reject any attempt to load or copy unrelated games and verify
unchanged ticket identities/probabilities. Existing freshness, changed-odds,
withdrawal and pregame tests remain required.

Development and tests run on Black-Box with temporary fixtures and bounded
numerical threads. Production inspection is lightweight and read-only. No
provider refresh, migration, restart, deployment or policy deviation is performed
by this patch. Production source hashes match its recorded base commit, but the
standard release audit encountered a remote error during the incident. A live
release must pass the normal backup, scheduler/settlement and release guards;
production recovery is unverified until installation and post-release checks.
