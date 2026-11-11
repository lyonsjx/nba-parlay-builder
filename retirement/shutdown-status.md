# Courtside shutdown — November 11, 2026

Courtside was retired at the owner's explicit request. Both known installations and their dedicated data, backups, research archives, credentials, dependencies, caches and startup configuration were removed. The application, research collector, automatic settlement, backup jobs, health jobs and postgame jobs are no longer running. The original frozen trial and the planned December–February experiment are cancelled; this is not a completed scientific assessment.

## Source saved on GitHub

The private `lyonsjx/nba-parlay-builder` repository retains every local branch and annotated tag. All 65 original branch/tag refs, including the first retirement commit, were checked against GitHub. No history was rewritten or force-pushed. A fresh independent clone passed `git fsck --full` before deletion of the Mac source repositories.

The `chore/project-retirement-20261111` branch preserves the latest local source, uncommitted design-governance work, 46 unique historical Mac source files, and 108 additional unique historical hoxbox source/operational files. Existing source already present in Git history was not duplicated. The two source manifests record original paths and exact hashes. Deployed hoxbox release `r-20261105t044203z-36b9c343920f` matched all 586 recorded runtime hashes before removal.

Private operational databases, wagers, generated research data, backups and credentials were not uploaded. This archive restores code only; deleted operational/research data is unavailable from it. The source archive does not authorize a future service restart or continuation of either research experiment.

## Mac cleanup

The canonical checkout, five project worktrees and their obsolete worktree metadata, historical staging directories, source/migration/research/off-host backup collections, project artifacts, operational tools, project downloads, LaunchAgent files and identified project Python cache were removed. All 28 explicitly inventoried paths are absent. Additional temporary duplicate source copies were removed.

Both `com.courtside.nba-research` and `com.courtside.offhost-backup` are disabled and absent from launchd. No matching project process remains. The `courtside-frozen-minutes-trial` heartbeat was deleted through the Codex app; no replacement or next appointment exists. The other automation definitions contain no Courtside/project task. The user's instruction to finish Mac cleanup first was followed before the hoxbox shutdown and deletion.

## Hoxbox cleanup

The app service was disabled and stopped, along with the backup, health and postgame timers/services. Main process IDs were zero before deletion. The dedicated Courtside HTTPS route on port 9443 was removed; unrelated routes on 443 and 8443 remain intact.

All 40 inventoried project paths were deleted, including the application, release/rollback directories, operational releases, authoritative data and backups, dedicated credential configuration, systemd units/timer stamps, operational tools, build environments and project caches. The user service manager was reloaded. Final verification at 22:20:41 UTC found no Courtside units, unit files, project processes, remaining inventoried paths or project-named top-level paths. A connection to the former application port 8766 was refused. Shared Tailscale, SSH, other applications and unrelated backups were preserved.

## Verification and limitations

Source archiving, inspection and report preparation ran on Black-Box. Operational verification also ran on hoxbox. No research, model fitting, application deployment, database migration or service restart ran; services were stopped and removed. Scheduler and settlement status is stopped, not healthy/idle production. Source archive commits and reports are the only Git changes; live application behavior was not changed.

The repository guard passed. The new Mac source scan and the 2.91 MB hoxbox source scan found no secrets. Six full-history scanner findings were independently verified as Git commit identities or exact source hashes, with no actual credential identified. All supplemental source hashes matched. One original trailing blank line in archived historical source is deliberately retained; the archive preserves bytes rather than changing historical code for formatting. The guard initially rejected the name `.cache` for five archived build scripts; those source files were moved to `build-scripts` without content changes, and the guard then passed. No scanner or guard was weakened.

Application regression tests were not run because this was archival/decommissioning work, not a behavior change or deployment. GitHub Actions is disabled and no project workflow remains running. The old preservation/collection policies were superseded only by the owner's explicit retirement instruction. There was no unauthorized deployment, model promotion or production data replacement.

This was project-file deletion, not forensic secure erasure. Shared operating-system journals, Codex conversation/history stores, browser history and system-wide backups were not erased. macOS denied directory enumeration of Documents and the Photos library; no Courtside location was identified there. Unrelated protected Linux application/system directories were not altered. All identified project paths were removed and verified; no claim is made about unidentified copies in protected or external storage. The final temporary archive workspace is removed after publishing and checking this report, with confirmation in the chat.

The initial LAN connection failed; the existing Tailscale address subsequently allowed the shutdown. No network repair or explanation of the earlier connection failure is claimed.
