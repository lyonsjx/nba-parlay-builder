# Verification and operating boundary

The repository API confirms `lyonsjx/nba-parlay-builder` is private and Pages is
disabled. Existing source history is retained. Final remote refs, CI run links,
source-only CI results, the full local regression log and production health
checks are recorded in the local generated verification evidence under this
folder; raw scans, logs and operational payloads are intentionally not pushed.

Reproduce portable checks with:

```sh
python tools/repository_guard.py
python tools/ci.py static
python tools/ci.py test
python tools/ci.py javascript
```

Run complete historical/application regression on Black-Box with
`python tools/courtside_release.py test` using the verified local artifact store.
Run `python tools/github_release.py preflight` on clean verified `main` to check
manual release readiness. No CI job deploys to hoxbox.

Development and testing: Black-Box plus GitHub's isolated Ubuntu CI runner.
Historical research: not run. Production: existing hoxbox release retained; no
migration or restart. Source-control changes affect Git/CI/documentation and
manual deployment tooling, not probability models, optimizer objectives,
settlement, wagers or frozen forecasts. The earlier timeout correction remains a
separate undeployed change until its safe restart requirement is satisfied.

Verified implementation revision: `5591a5467248c77d0d94cd6df2d3a9c30c46ab0f`.
The complete isolated Black-Box suite passed 1,127 Python and 530 JavaScript tests
(1,657 total), with all 18 frozen model/source artifacts unchanged. GitHub's
credential-free Ubuntu run passed portable Python/JavaScript checks, dependency
and syntax validation, private-data exclusions and full-history secret scanning:
[verified CI run](https://github.com/lyonsjx/nba-parlay-builder/actions/runs/40252769207).
The seven archived JavaScript cases and one recorded-board Python case are
explicitly local-only; they passed in the full Black-Box suite.

GitHub private branch protection is unavailable on the current account plan
(HTTP 403: Pro required). Visibility was not relaxed and no purchase was made.
Feature verification before merging and the manual GitHub release gate remain in
place. The installed hoxbox release is preserved with the annotated tag
`production/r-20261026t002144z-c228fc9d0ec6`.
