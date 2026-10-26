# Courtside Engineering Intelligence v2

Version **2.0.0** · Prepared **2026-10-26** · Repository-scoped Codex engineering package

Courtside should help people understand NBA information, evaluate models, and make decisions without fighting the interface or trusting unsupported numbers. This package gives Codex concrete ways to work toward that goal across design, science, implementation, data, optimization, and operations.

The aim is expert judgment expressed through inspectable work: a usable interaction, a defensible experiment, a correct pipeline, or a measured performance improvement. A persona declaration alone does not establish competence.

## Start here

1. Read [SOUL.md](SOUL.md) for the operating principles and [TASK_ROUTING.md](TASK_ROUTING.md) for choosing the right discipline.
2. Read [INSTALL.md](INSTALL.md) before installation. The package has **not** been installed into your application.
3. Preview the installer against your chosen repository. Installation is optional and separate from using these files as reference material.
4. After installation, invoke a skill explicitly or let Codex choose the relevant skill. Verify discovery with the smoke prompts in the installation guide.

## What is included

| Component | Purpose |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Guidance for integrating with existing repository instructions |
| [integration/AGENTS.append.md](integration/AGENTS.append.md) | Small, marked block that can be appended without replacing existing content |
| [SOUL.md](SOUL.md) | Product judgment, scientific honesty, engineering ownership, and working style |
| [TASK_ROUTING.md](TASK_ROUTING.md) | Lead/support selection, sequencing, conflict resolution, and handoff contracts |
| [QUALITY_GATES.md](QUALITY_GATES.md) | Evidence required for design, models, data, code, optimization, and operations |
| [standards/INDEX.md](standards/INDEX.md) | Index of the seven specialist standards and routing standard |
| `skills/` | Eight self-contained Codex skills, each with local standards and a worked example |
| `templates/` | Task, experiment, design, data contract, and release evidence records |
| `examples/` | Executable synthetic examples and cross-discipline acceptance scenarios |
| `scripts/` | Offline validation and a preview-first, conflict-refusing installer |
| [SOURCES.md](SOURCES.md) | Primary sources, applicability, and verification date |
| [VERIFICATION.md](VERIFICATION.md) | Executed checks and the limits of package-level verification |
| `MANIFEST.json`, `SHA256SUMS` | File inventory and integrity checks |

## Eight skills

| Explicit invocation | Use when |
| --- | --- |
| `$courtside-task-routing` | A task spans disciplines, its cause is uncertain, or requirements conflict |
| `$courtside-product-design` | Designing or evaluating screens, interactions, accessibility, and adaptive mobile/desktop behavior |
| `$courtside-data-science` | Developing or challenging forecasts, features, metrics, calibration, and validation |
| `$courtside-software-engineering` | Implementing or repairing application behavior, interfaces, and tests |
| `$courtside-data-engineering` | Changing ingestion, identity, schemas, freshness, historical replay, or feature data |
| `$courtside-optimization` | Building constrained selection or allocation systems, or measuring computational improvements |
| `$courtside-reliability-security` | Handling incidents, sensitive boundaries, operational failure, or security changes |
| `$courtside-quality-review` | Reviewing evidence and integration readiness across the changed surfaces |

Each skill can be copied on its own: its required references live within its folder. The repository-level documents add shared context; they are not hidden prerequisites for standalone use. Normal implicit skill discovery remains enabled. No plugin connection, model choice, paid service, or framework is required by this package.

## Example requests

> Use $courtside-product-design to redesign the player comparison flow for 390px and 1440px windows. Establish the task and information hierarchy, specify all data states, and provide evidence of keyboard and touch usability. Work within the existing product and component system.

> Use $courtside-data-science to determine whether a minutes feature improves tomorrow's player-point forecasts. Inspect availability time, use chronological evaluation, compare against a simple baseline, and report uncertainty and failure slices.

> Use $courtside-task-routing to investigate why the app's best-looking lineup is invalid after an injury update. Trace data freshness, optimization constraints, and the displayed state before proposing a fix.

These prompts authorize only the work actually requested in the target session. This package does not confer permission to publish, send messages, modify infrastructure, spend money, or access new systems.

## Evidence and limits

NBA names, schedules, provider capabilities, repository structure, business rules, and metrics in the examples are **synthetic**. They illustrate reasoning and failure handling. They are not claims about your application's current state or a model's real performance. No application code, credentials, databases, branches, or deployment settings were accessed or changed to create this package.

The original conversation supplied preferences for strong design and multidisciplinary judgment. Its historical assistant responses were not recoverable as substantive text. No unseen v1 files or implementation details have been assumed.

Use this as a maintained engineering system. After a real failure, capture the missing invariant or decision rule in the narrowest relevant reference. Do not grow the always-loaded instructions into a copy of every standard.
