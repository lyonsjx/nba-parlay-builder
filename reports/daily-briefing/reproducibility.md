# Reproduction and tests

Run on Black-Box in the authoritative repository, not against live writable DBs.

```
PYTHONPATH=tests:. .venv/bin/python -m unittest test_daily_briefing
node --test tests/test_daily_briefing.mjs
.venv/bin/python tools/courtside_release.py test
.venv/bin/python reports/daily-briefing/example.py
node reports/daily-briefing/browser-qa.cjs
```

The example script verifies the used DB hashes against the verified off-host
receipt. It builds minimal temporary SQLite fixtures from consistent read-only
2026-10-25 10:00 UTC backup snapshots. The DB snapshots are individually consistent,
not an atomic cross-DB transaction. Saved operational metadata is a separate
read-only observation with its own timestamps. No source DB or production record
is modified. Preserve `source-metadata.json`, `example-provenance.json` and the
snapshot generation for reproduction. `--refresh-ops` explicitly refreshes saved
read-only operational metadata, never paid sportsbook feeds. `--at` controls the
fixture clock. Confirmed-cash browser scenarios are synthetic UI fixtures and
must not be interpreted as real payouts.

Browser QA uses a static in-memory server, headless Chromium and WebKit at
375×812 plus Chromium at 1440×1000. Other Results widgets are stubbed in this
component test; live read-only deployment verification covers integration.
No operating-system display settings, monitor resolution or window settings are
changed. No non-GET request is allowed in the fixture.

The source-bound complete suite is isolated and strips API credentials. Its
receipt identifies the final Git-tracked source digest. Historical protection
manifests remain unchanged; new additive README/source audits document this
monitoring-only delta. Frozen production/shadow artifacts are hash-verified by
the release workflow. Generated private evidence is retained separately from
Git source, consistent with the repository artifact policy.
