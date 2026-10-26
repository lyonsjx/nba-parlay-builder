# Worked example: a minutes feature that appears to win

Synthetic experiment. Values below demonstrate a decision process and are not measured NBA performance.

## Candidate and apparent result

Target: next-game points for a player-game, issued at 15:00 UTC on game day, conditional on an explicitly defined eligible roster. Baseline: prior-five-completed-game mean with a documented low-history fallback. Candidate: a regression model adding expected minutes and injury context.

A random snapshot split reports MAE 4.10 versus 4.85. The result is suspicious because multiple same-game snapshots exist and the expected-minutes field was overwritten with a postgame revision.

## Audit

Sample a high-gain row. Its `prediction_time` is 15:00, `minutes_published_at` is 23:42, and the game started at 23:00. A join used `game_id` and latest value, ignoring publication/ingestion time. Another snapshot for the same game appeared in training. Both defects invalidate the original comparison.

Reconstruct the latest version actually ingested by 15:00 for each historical prediction. If the provider has no such history, stop the valid-backtest claim and collect prospective snapshots. Do not replace the missing historical estimate with actual minutes.

## Development design

Use earlier completed seasons for development, a subsequent period for calibration/threshold decisions where needed, and a later frozen period for final evaluation. Boundaries must come from the available dataset, not this example. Keep all snapshots of an outcome together. Simulate training only with matured labels. Fit preprocessing inside each fold. Define the final eligible cohort before scoring.

Compare baseline, corrected candidate, and candidate without minutes on identical player-games. Track coverage: suppose 2,000 eligible outcomes exist and expected minutes are available for 1,720. Evaluate the documented fallback on the other 280 as part of product-level performance, and report the availability slice separately.

## Synthetic corrected evidence

| Measure | Baseline | Corrected candidate |
| --- | --- | --- |
| MAE on 2,000 eligible outcomes | 4.85 | 4.67 |
| Mean paired MAE delta | — | −0.18 points |
| Illustrative date-block uncertainty interval | — | [−0.42, +0.07] |
| MAE, low expected-minutes slice | 3.10 | 3.55 |
| Nominal 80% interval coverage | Not provided | 70%, with width reported separately |

These numbers do not establish broad improvement. The interval includes harm, a vulnerable slice worsens, and coverage is below nominal. Do not present the candidate as “more accurate with 80% confidence.” Investigate slice behavior and interval construction within development, then choose a fresh evaluation plan if final-period results informed changes.

## Handoff

Science returns the target definition, availability audit, corrected experiment artifacts, uncertainty procedure, and a decision to retain the baseline pending further evidence. Data engineering owns durable historical snapshots. Software owns coherent model/input version metadata. Design can explain the baseline's available outputs truthfully; it cannot add a calibrated confidence badge that the model does not supply.

The full package also includes a small executable availability and leakage fixture for offline illustration. It is optional; this workflow and worked case remain self-contained when the skill is installed separately.
