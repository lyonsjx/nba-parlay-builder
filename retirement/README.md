# Courtside retirement archive — November 11, 2026

The owner requested that Courtside be taken offline, its source retained in the private `lyonsjx/nba-parlay-builder` GitHub repository, and its files removed from Black-Box and hoxbox.

This branch preserves the latest local application source (`0d4f93a6699a2b0d7cb18ce1a9c7644ce9547a90`), previously uncommitted design-governance material, and 46 unique historical application/operational source files not already represented by Git objects. Existing branches and annotated production tags remain intact. `source-manifest.json` identifies the supplemental files and their original locations and SHA256 hashes.

Private credentials, runtime databases, wagers, research snapshots, backups and generated results are excluded from this source archive. Removing those local files is explicitly authorized by the owner's retirement request. This archive can restore code, not the deleted operational or research data. Research collection and the planned December–February experiment are cancelled, not scientifically completed. The frozen trial had not passed its registered verification gates when retired.

The former operating policy remains historical documentation. Do not restart collectors, timers or services automatically when revisiting this archive. A future restart requires fresh configuration, credentials and an explicit decision about new data and research populations.

Source verification: the repository guard and a scan of newly archived files are required before publication. The full Git-history scan identified six apparent secrets, each independently verified to be an existing Git commit identity or an exact source-file SHA256; see `history-secret-scan-review.json`. No real credential was found in those findings. Application regression tests are not run for this archival operation, and no deployment or model promotion is performed.

Shutdown and file-removal verification is recorded in [shutdown-status.md](shutdown-status.md), with the deletion inventory in `removed-paths.json`. The supplementary hoxbox archive preserves 108 additional source files; see `hoxbox-source-manifest.json`. GitHub Actions and the research heartbeat are disabled/deleted. Both installations are offline.
