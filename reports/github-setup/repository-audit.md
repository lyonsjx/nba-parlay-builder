# Courtside repository audit

Black-Box already contained a Git repository, not an unversioned folder. At the
start it had 58 commits, one `main` branch, 1,208 tracked files, a clean worktree
and no remotes. Its initial head was `433b86c572bfebd52d585e9cd0393bba1e957093`.
No existing commit was removed, amended or rewritten.

The authenticated GitHub CLI account is `lyonsjx`. The new repository is
<https://github.com/lyonsjx/nba-parlay-builder>; the API confirms private visibility
and disabled GitHub Pages. No public repository or public service is created.

hoxbox remains a non-Git runtime directory at `/home/lyonsjx/apps/courtside`.
Before this task its complete deployment was
`r-20261026t002144z-c228fc9d0ec6`, source commit
`c228fc9d0ec6a703851c3cf87daf762b942c2276`. Service PID 2887820 was active,
NRestarts 0, with an owned scheduler lease and no execution error. The later
selected-game timeout correction is committed locally but has not been deployed;
this setup task does not waive its restart guard.

Application/backend/frontend source, tests, dependency definitions, research
source code and safe deployment helpers are preserved in their existing
structure. Runtime databases and generated private research outputs remain
outside Git. No clone, reset, full-directory production synchronization or second
scheduler was used.
