# Daily Briefing architecture

Development, full regression, saved-snapshot analysis and headless browser QA run
on Black-Box. Production generation is a bounded sidecar on hoxbox. No language
model, provider calls, model fitting, optimizer invocation or financial mutation is
involved.

1. The existing `courtside-postgame.timer` starts `postgame_runner.py` every two
   minutes. Its lease/queued-work check and file lock protect market collection.
2. After the existing bounded diagnostic pass, `DailyBriefing` reads the actual
   wager journal, exact-contract postgame diagnoses, cached Model Health report,
   saved schedule/final IDs, operational-quality receipt and reviewed research
   notes. It checks the idle guard again before publishing.
3. After 06:00 ET, saved final schedule/cache evidence or verified final postgame
   diagnoses can establish the previous slate's NBA completion. Recorded wager
   games may be complete while an unbet game is unverified: publish Partial and
   say so. After noon, remaining unavailable evidence produces a labelled partial
   summary rather than fabricated losses. Missing journal input is unavailable,
   never a zero-wager day. Bookmaker cash confirmation does not block NBA summaries.
4. Summaries are deterministic rules over saved evidence. Only meaningful changes
   append revisions; observation timestamps alone do not churn history.
5. Immutable revisions and a catalog live under `daily-briefing:*` in the existing
   derived `postgame_diagnostics.sqlite3:pg_meta`. No schema migration. Existing
   SQLite online backups automatically include the archive. Public JSON is an
   atomic projection, recoverable in bounded batches after lost files or a crash.
   No source wager/settlement/forecast row is rewritten.
6. Results loads a small catalog and chosen snapshot. Visible pages check the
   saved files every 60 seconds. No page GET triggers analysis or provider work.
   Failed reads retain previously displayed results. Prior dates remain readable.

Resource bounds: 2,000 journal rows (overflow stops publication, not truncated
money); one-second SQLite read progress budget, 150 ms busy timeout; 8 MB saved
JSON limit; 64 missing public-file restorations per run. Existing oneshot limits
remain Nice 19, 15% CPU, 512 MB and 90 seconds. No new timer, scheduler or service.

Rollback: restore only released source/assets using the release manifest. Keep
new archive keys, all wagers and historical data. Older software ignores the
namespaced keys; generated history is not erased by rollback. Current-day material
changes append a revision. Older briefings remain as-of records; subsequent cash
corrections remain authoritative in the Bet Log, not silently backfilled history.
