# Automated scheduling

No additional cron, systemd unit or Codex automation is installed. The existing
idle-window-gated `courtside-postgame.timer` is reused, every two minutes, after
its diagnostic pass. It waits until at least 06:00 America/Toronto on the next
calendar date, verifies saved completion evidence and publishes automatically.
The same worker revisits current-day conclusions as source evidence changes.
Missing metadata has a labelled noon partial fallback; missing financial source
never produces invented totals. An unavailable dependency preserves prior briefs.

Collection has priority. Existing scheduler lease, active-job, due queued work,
three-minute collection reservation and postgame lock remain in effect. The
briefing also checks the guard before archiving. It does not wake collectors or
spend provider quota. Reads and writes are bounded; no training or backtest runs
on hoxbox. The UI polls saved JSON only when visible, once per minute.

Lightweight operational verification:

```
ssh hoxbox 'systemctl --user status courtside-postgame.timer --no-pager'
ssh hoxbox 'journalctl --user -u courtside-postgame.service -n 3 --no-pager'
```

Read `/daily-briefing-data/index.json`, `/daily-briefing-data/status.json` and the
catalog's selected immutable history URL through the private app. No manual
refresh or cash confirmation is needed to generate an NBA-results briefing.
