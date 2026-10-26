# Branch and release strategy

- `main` contains reviewed, tested, deployable source.
- Each task uses a descriptive feature branch such as `fix/selected-game-timeout`,
  `perf/mobile-optimization`, `design/material3-redesign` or `chore/private-github-integration`.
- Preserve dirty/untracked work before changing branches. Concurrent jobs use
  separate worktrees; they must not mutate one shared checkout.
- Review the diff, run relevant local tests, scan source, commit, push, and verify
  Courtside CI for that exact commit before merging into `main`.
- Push verified `main` before preparing production deployment. Never force-push.
- Annotated `production/<release-id>` tags identify verified installed source
  commits. A tag is not created merely because a local branch is newer.

GitHub is the reviewed source-history authority. Black-Box remains the primary
implementation/full-regression host; hoxbox owns production runtime data.
Repository settings do not replace local source checks, and any account-plan
limitations on server-side branch protection must be reported explicitly.

During setup GitHub returned HTTP 403 for private-repository branch protection:
it requires GitHub Pro on this account. Visibility remains private. No billing
change was made. Consequently these rules are enforced by the documented workflow
and manual release verifier, not by GitHub's branch-protection service. Existing
history and tags were pushed normally, without force.
