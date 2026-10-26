# Finished games and schedule rollover

The selected matchup and the existing authoritative schedule determine a shared,
read-only market lifecycle. A finished slate, completed selected game, off day or
saved matchup outside the current schedule is a normal session state. It is not
reported as a provider or optimizer failure. One neutral notice owns that message
and offers Results and upcoming/live game navigation where applicable.
An expired or absent saved matchup automatically rolls forward to the first
upcoming game on the newly loaded schedule, preserving sportsbook and filters.
A valid live/upcoming selection stays selected. An explicit user selection of a
completed game stays available for reference during that visit. An absent matchup
is not assumed to have finished; the new schedule is the navigation authority.

The default closed view parks the market workspace and its repeated coverage,
live-data, suggestion and recommendation warnings. The original components remain
available: completed games on the current slate offer an explicit Saved markets
view. Saved prices stay references, not actionable pregame recommendations.
Settings, sportsbook preferences, current slip and recorded wagers remain intact.

Closed or off-slate game views do not automatically fetch player boards, rosters,
coverage or recommendations. Stale requests are cancelled and generation guards
retain current ownership. Opening Saved markets permits the existing market read;
closed-game recommendations remain paused. Selecting an upcoming game restores
the original market and Lab flow. Genuine pregame provider failures still expose
recovery and technical details. Global operational-health diagnostics remain honest;
this frontend feature does not reclassify database, backup or collection failures.

All development and tests run on Black-Box with synthetic fixtures. The deployment
contains static frontend and documentation files only: no models, optimizer,
accounting, provider adapters, settlement or research scheduler are changed. No
migration, production data rewrite or service restart is needed. Full verification
and mobile/desktop screenshots are retained in `reports/slate-rollover/`.
