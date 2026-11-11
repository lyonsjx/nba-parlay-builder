# Courtside agent instructions — merge into existing AGENTS.md

Preserve all existing deployment, security, and model instructions. For every frontend change read `SOUL.md` and every `design/*.md` governance document. Use `.agents/skills/courtside-ui-design`, `courtside-responsive`, and `courtside-visual-review` as applicable.

Workflow: inspect live implementation; capture before screenshots; state user task and primary action; reuse tokens/components; implement one narrow slice; capture after screenshots at 375×812, 1280×800 and 1440×900 with populated/empty/error states; run visual, accessibility, interaction and regression reviews; fix blockers; report remaining defects. Do not declare completion solely on test success.

Preserve betting models, pricing, optimizer, settlements, immutable forecasts, scheduler and production databases. No wagers or public exposure. Follow existing Black-Box development / hoxbox production policy. Never represent hypothetical odds as executable or unconfirmed P/L as reconciled. Do not hide features to make a screenshot cleaner.
