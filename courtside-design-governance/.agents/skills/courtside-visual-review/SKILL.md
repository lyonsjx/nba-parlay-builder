---
name: courtside-visual-review
description: Critique rendered Courtside screenshots, enforce visual quality gates, and require iteration before accepting UI work.
---

# Visual quality gate
1. Read `SOUL.md`, `DESIGN_ANTI_PATTERNS.md` and relevant design rules.
2. Capture actual rendered desktop/mobile screenshots with real or labelled fixture data, including empty and error states.
3. Compare with approved assets in `design/references/` if available.
4. Critique hierarchy, typography, density, alignment, cards, colours, primary actions, mobile scroll and truthful statuses.
5. Check overflow, clipping, focus, contrast, broken interactions and major layout shifts.
6. Record each defect with screenshot, severity (blocker/major/minor) and proposed correction.
7. Fix blockers/majors, recapture screenshots and repeat. Never self-certify polish based only on test counts.
8. Report before/after evidence and unresolved limitations.
