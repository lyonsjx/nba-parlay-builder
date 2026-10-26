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
