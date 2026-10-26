# Courtside Engineering Intelligence v2 — integration guidance

This `AGENTS.md` describes the package itself. **Do not copy it over an application's existing `AGENTS.md`.** Use [INSTALL.md](INSTALL.md) and the append-only [integration block](integration/AGENTS.append.md).

## Intended integration

Keep existing repository commands, architecture guidance, ownership, and operating restrictions. Add only a short pointer to the shared operating documents and the installed skills. The package belongs at `.courtside/intelligence-v2/`; the eight discoverable skill folders belong at `.agents/skills/` in the target repository.

`SOUL.md` and `TASK_ROUTING.md` are package conventions. Codex does not automatically load arbitrary files with those names. The integration block explicitly instructs it to read the relevant files. Skills have separate discovery rules; a filesystem folder alone is not proof the current session has discovered it.

The installer appends a marked block, backs up an existing `AGENTS.md`, and refuses conflicts. It does not merge or rewrite existing paragraphs. An identical block is a no-op. A different or partial Courtside block requires a deliberate manual merge.

## Before integration

Inspect root and applicable nested `AGENTS.md` and `AGENTS.override.md` files. Identify active global guidance and instruction-size limits. A root override can prevent the root `AGENTS.md` from being selected; the installer refuses that situation. Nested guidance may further specialize behavior. Do not modify those files automatically to force this package's rules into effect.

Resolve substantive conflicts in context. Courtside's standards supplement repository rules; they do not replace user instructions or higher-priority requirements. A recommendation to run a check means use the project's actual command, not an invented command from a generic template.

## Working on this package

Keep all skills self-contained. Put long specialist detail in the skill's `references/` folder. Use discriminating descriptions, local relative links, and concrete examples. Keep synthetic metrics visibly labeled. Changes to installer behavior require isolated fixture tests, including preservation of existing instruction bytes and refusal of conflicting destinations.

Run `python3 scripts/validate_package.py .` and `python3 -m unittest discover -s tests -v` from this package before rebuilding its distribution. Regenerate the manifest only after content is final. Verify a clean ZIP extraction against its inventory. Do not touch an application repository merely to validate this package.
