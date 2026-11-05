# Courtside development and deployment policy

Default: **develop and compute on Black-Box; deploy and serve on hoxbox.**
This is the permanent Courtside policy. Record any necessary technical deviation,
its reason, resource checks and effect on production in the task report. Follow
explicit task restrictions; a research or documentation request does not itself
authorize model promotion, production code deployment or a restart.

## Machines and source locations

| Machine | Responsibility | Project |
| --- | --- | --- |
| Black-Box — M4 MacBook Air, macOS | Primary development, tests and computation | `/Users/jameslyons/projects/nba-parlay-builder` |
| hoxbox — Linux Mint | Resource-constrained production server | `/home/lyonsjx/apps/courtside` |

Production SSH: `ssh lyonsjx@hoxbox` (`ssh hoxbox` is an existing local alias).
Production is available privately through Tailscale. Keep it private.

### Source authority and existing instructions

The synchronization task established this folder as the authoritative Git source
on branch `main`, after checksum-based reconciliation with the deployed release
and the dated staging tree. Source archives of all three installations were
verified before replacement. See `reports/deployment-sync/` for comparisons,
retained conflicts, model identities, release manifests and verification.

`/Users/jameslyons/projects/courtside-fanduel-source-staging-20261023` is retained as
historical source/artifact storage, not a second development tree. Never blindly
synchronize either whole tree. Current source must be compared with the recorded
production deployment through `tools/courtside_release.py audit` before changes.
Preserve dirty/untracked work; never reset it to make deployment possible.
Production remains a non-Git runtime target; its source identities are recorded in
release manifests. Synchronization initially created no remote. The private
GitHub repository `https://github.com/lyonsjx/nba-parlay-builder` now holds the
authoritative reviewed source history; Black-Box is its primary development
checkout and hoxbox remains the runtime/data authority.

Existing research reports, frozen artifacts, hash manifests and deployment records
remain evidence of their original releases. Historical README instructions to
keep the Mac server/LaunchAgent running, start collection locally, run hoxbox
research probes, or restore old Mac databases are not the current operating
default. This policy supersedes those operational defaults. Preserve the records;
use their recovery steps only for an explicitly authorized recovery after checking
current source, data and scheduler ownership. Archived deployment scripts are
examples to review and adapt, not commands to rerun unchanged.

## GitHub, branches and source verification

Use only the private `lyonsjx/nba-parlay-builder` repository. Never enable Pages,
make the repository public, force-push, or put provider credentials, private
wagers, runtime databases, backups or large generated research datasets in Git.
`.gitignore` does not remove committed secrets: if a real credential appears in
history, stop the push, report it without revealing its value, and obtain an
explicit remediation decision before rewriting history. Preserve the original
history and verified backups.

For every implementation task:

1. Check status, branch, remotes and deployed release before editing. Preserve
   dirty and untracked work. Inspect `origin` and fetch reviewed source when
   network access is available; never reset a checkout to hide local differences.
2. Create or reuse a descriptive feature branch (`fix/...`, `perf/...`,
   `design/...`, `chore/...`). Keep `main` tested and deployable. Separate
   concurrent jobs into isolated worktrees; do not let them edit one checkout.
3. Implement on Black-Box using fixtures, then run relevant checks. Ordinary CI
   is credential-free and never receives private historical snapshots. It runs
   the explicitly inventoried portable Python and JavaScript suites. Run
   the full existing regression suite locally before a production release.
4. Review the exact diff, scan for secrets/private artifacts, commit completed
   work and push the feature branch. Verify Courtside CI for that exact commit
   before merging into `main`. Preserve existing commits; no force pushes.
5. Push verified `main`, summarize changes and tests, and prepare releases with
   `python tools/github_release.py prepare ...`. This checks the private origin,
   exact remote `main` commit and successful CI, then calls the existing guarded
   deployment helper. CI itself must never deploy, connect to hoxbox, or hold
   sportsbook/SSH credentials.
6. Deploy only when this task authorizes it and the existing production guards
   allow it. Keep an annotated `production/<release-id>` tag at the verified
   deployed source commit. Record actual installed/frontend/backend revisions
   from `/api/version`, rather than assuming local HEAD is deployed. Deployment
   hashes and code rollback copies remain authoritative for the installed files.

Use `python tools/github_release.py preflight` for a read-only release readiness
check. GitHub Actions is an additional source gate, not a replacement for frozen
artifact verification, local full regression, backups, scheduler/settlement
checks, exact-file deployment or post-release smoke checks. If GitHub is
unavailable, stop release preparation and report the concrete limitation; do not
silently bypass the gate.

## Development and computation — Black-Box

Use Black-Box for feature development; Python and JavaScript implementation;
historical backtests; machine-learning training and challenger research; algorithm
benchmarks; large simulations; data analysis; full regression and browser tests;
and research report generation. Run expensive work locally whenever practical.

Use an isolated virtual environment and temporary databases/fixtures. Preserve
existing local research and source edits. Do not start a local authoritative
collector or competing scheduler. Verify all database paths and disable collection
and production credentials in development fixtures before starting a local server.
Do not contact paid/rate-limited feeds from synthetic tests.

After source reconciliation, the current complete regression commands at the
project root are:

```sh
.venv/bin/python reports/mobile-market-redesign/run_python_tests.py
node --test tests/test_*.mjs
```

The Python wrapper supplies existing legacy fixture clocks without skipping
assertions. Run relevant isolated Playwright/Chromium/WebKit checks locally for UI
changes, including 375×812 for the compact mobile layout. For documentation-only
changes, validate instructions, links, scope and source preservation; do not run
expensive research or imply an application regression suite passed if it was not
run. Never rewrite historical protection manifests to hide unrelated drift;
record authorized changes with a new, narrowly scoped audit.

## Production responsibilities — hoxbox

Use hoxbox for web hosting, FanDuel/bet365 integrations, automated market scans,
lightweight pregame research, prospective shadow forecast collection, automatic
settlement, authoritative SQLite storage, Tailscale access, scheduled backups and
lightweight deployment verification.

Do not run large historical backtests, model training, large simulations, full
regression suites or browser QA there merely because production data is there.
Only use hoxbox for expensive research when explicitly required, with a documented
technical reason and successful resource/production health checks. Existing
resource-limited challenger scripts are safeguards, not permission to train there.

## Database authority and research copies

Production databases on hoxbox are authoritative. Never overwrite them with local
development databases. Never modify immutable historical forecasts, original
timestamps, frozen predictions or existing research records.

When research requires production data:

1. Create a consistent snapshot using SQLite's online backup API or an existing
   verified backup mechanism. Never copy an active main SQLite file alone or omit
   its WAL transactions. If consistency across multiple databases matters, define
   and verify that boundary; separate online backups are individually consistent.
2. Transfer the completed snapshot to an isolated directory on Black-Box.
3. Verify the snapshot's hash, `PRAGMA integrity_check`, expected schema and
   inventory before using it. Keep source time and release/model metadata.
4. Run research against the isolated local copy, preferably read-only. Write
   experimental outputs to separate files/databases. Never sync research databases
   back into production.

Scheduled backups are hoxbox's operational responsibility; retain only the two
newest verified backup generations on each machine through the production backup
and Black-Box pull/verification workflows. After a replacement is completed and
verified, automatically delete older backup generations; clean abandoned transfer
files under the transfer lock. Never overwrite a retained recovery point before
its replacement verifies, and never rotate live databases or original research
artifacts. Check capacity for the temporary third generation before creation.
A Mac asleep
or offline cannot obtain a fresh off-host copy: check actual freshness and hashes,
not just timer installation. Preserve retained generations and source/model/config
metadata. Do not expose private configuration or secrets in reports.

hoxbox has previously reported a bad disk sector. Avoid unnecessary disk-intensive
operations, repeated full database copies and stress scans. Never delete old
research data or backups beyond the two-generation rotation policy without
explicit authorization.

## Workflow for each task

1. Read this policy and applicable nested instructions. Inspect the current local
   source and preserve uncommitted/untracked work or non-Git local differences.
2. Check the deployed production release and compare relevant source hashes using
   lightweight, read-only checks. Resolve source drift explicitly; do not assume
   the local folder is current. Do not change unrelated differences.
3. Implement on Black-Box; test locally; run expensive research locally. Keep
   mutable fixtures and research copies separate from production.
4. Verify Linux compatibility, including paths, case sensitivity, systemd/runtime
   assumptions and CPU-compatible dependencies. Never copy a Mac virtualenv,
   `node_modules`, credentials, `.cache` or local `data/` into production. Preserve
   hoxbox's working native dependencies and operational backup utility.
5. When deployment is within the task's authorization, prepare a reviewed changed
   file list, expected deployed hashes, new hashes, tests and code rollback copy.
   Deploy only required files; avoid whole-directory syncs and deletions.
6. Before data/schema-affecting or restart-requiring changes, require a recent
   completed, integrity-verified production backup and confirm off-host recovery
   coverage. Document migrations and backward/forward compatibility separately.
   Static/documentation-only work without data changes does not require an
   unnecessary database backup or restart.
7. Preserve scheduled collection and settlement. For a necessary restart, verify
   lease ownership, no execution error/active job, and no queued planned/retry/
   running collection work; an idle gap between book jobs is not a safe window.
   Check settlement, Model Health, Boost, backups and postgame maintenance are
   idle and allow at least five minutes before the next collection window. Recheck
   immediately before restarting. Never start another scheduler to test recovery.
8. Stage/hash-verify changes and install them atomically with rollback files kept
   outside the active source. Restart the existing service only when required and
   authorized. Allow bounded readiness time appropriate to the host (the current
   release helper allows up to 180 seconds); historical report aggregation latency
   alone is not a service-health failure.
9. Run lightweight hoxbox smoke tests. Verify the service/PID/restart count, private
   app routes, scheduler ownership/next window, settlement health and relevant
   model integrity. Confirm original immutable data remains preserved. Distinguish
   missing feed coverage from execution failure. Do not rerun large replays there.

## Rollback and recovery

For a code-only failure, restore only files changed by that release from its
verified rollback copy. Preserve all production data accumulated since deployment;
do not roll the databases back with the code. Restart only if required, then check
one scheduler owner and settlement health. Document any actual restart.

Database recovery is a separate, explicitly authorized operation: preserve the
current DB/WAL/SHM files, choose a verified consistent backup, account for newer
records and schema compatibility, and restore with all writers stopped. Validate
integrity before starting one service. Do not substitute old Black-Box databases
for newer hoxbox data. Existing migration recovery notes are historical and must
be adapted to the current database inventory; their original database counts are
not authoritative today.

## Safeguards

Never activate duplicate research schedulers, interrupt collection unnecessarily,
overwrite immutable forecasts, modify frozen models without explicit authorization,
replace production databases with local copies, expose Courtside publicly, place
wagers, automatically change the user's betting selections, delete existing
research data or deploy untested changes. Experimental models must remain separate
from production and frozen shadow cohorts until the user explicitly approves the
specific promotion. Preserve the existing hybrid selection policy.

Before expensive work estimate memory/disk/runtime, check available resources,
bound concurrency and numerical-library threads, avoid needless dataset copies
and protect the production workload. If the checks fail, move work to Black-Box
or report the concrete limitation rather than forcing it.

## Instruction discovery and completion reporting

Start future Courtside tasks at `/Users/jameslyons/projects/nba-parlay-builder`.
The canonical Git root now supplies `AGENTS.md` to nested working directories.
The workspace and legacy staging entry points route back here, and production
holds a policy copy. Inspect any nested overrides or configured fallback names;
never silently weaken these safeguards. Use the reusable workflow documented in
the README: restore/verify named local research support artifacts when needed,
run local tests, commit reviewed source, prepare an exact file manifest, deploy
only in an idle guarded window, verify, and retain code rollback copies. Generated
`deploy/release.json` and `.deploy-state/` are runtime metadata, not source.

Every completion report must state, concisely (use "not run" or "not applicable"
when appropriate): development machine; testing machine; research execution
machine; production deployment status; modified files; database migrations;
service restarts; scheduler/settlement health; test results; remaining limitations
and any documented policy deviations. Never claim a check was run when it was not.

<!-- COURTSIDE-INTELLIGENCE-V2:BEGIN -->
## Courtside Engineering Intelligence v2

For substantial Courtside work, read `.courtside/intelligence-v2/SOUL.md` for product and engineering judgment. For work spanning disciplines or with an uncertain cause, read `.courtside/intelligence-v2/TASK_ROUTING.md` and select a lead perspective plus only the necessary supporting perspectives. Routing means choosing a workflow; it does not require spawning agents or creating chats.

Use the matching `courtside-*` skills in `.agents/skills/`. Each skill has local standards and a worked example. Read only the references needed for the task. Use `.courtside/intelligence-v2/QUALITY_GATES.md` to choose evidence proportionate to the changed behavior. Follow this repository's real commands and architecture conventions.

Preserve existing repository instructions and user scope. These documents add no authority to deploy, message others, spend money, delete data, or change unrelated systems. Resolve conflicts through the applicable instruction hierarchy. Describe assumptions and unverified claims honestly; synthetic examples are not evidence about this repository.
<!-- COURTSIDE-INTELLIGENCE-V2:END -->
