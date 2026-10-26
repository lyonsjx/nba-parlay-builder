# Non-destructive installation

The package is a downloadable reference and optional repository installation. Creating this package did not install skills, edit an application, or deploy anything. The commands below are for a later deliberate installation into a repository you choose.

## Requirements and discovery

Use Python **3.10 or newer**. The packaged scripts use the standard library, run offline, and do not install dependencies. Run commands from the extracted `courtside-engineering-intelligence-v2` directory. Replace `/absolute/path/to/your-repository` with an existing target directory; do not paste that illustrative path unchanged.

Repository skills use `.agents/skills/`. Codex discovers skill metadata and loads instructions/references when relevant. `SOUL.md` and `TASK_ROUTING.md` are ordinary supporting documents and require the integration pointer. See [official skill documentation](https://developers.openai.com/codex/skills).

Instruction discovery selects at most one instruction file per directory, preferring `AGENTS.override.md` to `AGENTS.md`, and closer instructions can specialize earlier ones. The combined project-instruction size has a configurable limit. Inspect the effective guidance and size before installation; the installer warns near the default limit but does not modify Codex configuration. See [official AGENTS.md guidance](https://developers.openai.com/codex/guides/agents-md).

## Verify the downloaded package

```sh
python3 scripts/validate_package.py . --require-manifest
python3 examples/synthetic_checks.py
python3 -B -m unittest discover -s tests -v
```

The validator checks every distributed file against the inventory, checks checksums, local Markdown links, skill metadata, required references, and Python syntax. Tests use temporary fixture repositories, never your application. Synthetic examples verify toy invariants; they are not production model validation.

## Preview first

```sh
python3 scripts/install.py --target "/absolute/path/to/your-repository"
```

The default is a read-only preview. Inspect the displayed destinations and `AGENTS.md` append summary. The installer:

- copies this package to `.courtside/intelligence-v2/`;
- copies eight standalone skills to `.agents/skills/courtside-*/`;
- appends only the marked block from `integration/AGENTS.append.md` to `AGENTS.md`;
- preserves all pre-existing `AGENTS.md` bytes as an unchanged prefix;
- saves the exact prior instruction file and an install receipt in `.courtside/backups/<unique-id>/` when applying;
- refuses differing existing destinations, partial/different integration blocks, a root `AGENTS.override.md`, symbolic links along installation paths, and source/target overlap.

It does not replace existing skills, choose how to merge conflicting policy, change global settings, write application source, run project commands, make commits, access networks, or deploy. Existing identical destinations are accepted as no-ops. Modified installed files are a conflict, even if you intended an update.

## Apply an inspected preview

```sh
python3 scripts/install.py --target "/absolute/path/to/your-repository" --apply
```

The `--apply` flag is the explicit write switch. The installer validates the package before any target changes, stages new directories, rechecks relevant destination state, and rolls back its own completed changes on handled errors. This is not a filesystem-wide transaction against power loss or hostile concurrent writers. Stop other instruction/skill edits while installing. A receipt and retained backup support recovery after interruption.

Run preview again. An unchanged installation reports no changes. Inspect your repository diff. Application source should be unchanged; only the named instruction, package, skill, backup, and receipt paths are expected.

## Manual integration

If existing policy needs a merge, do not bypass a conflict with force or delete the current file. Read existing instructions, compare this package's rules, and merge the small marked block intentionally into the instruction file your environment actually selects. Keep original content and a backup. Do not copy the package's whole `AGENTS.md` over the application file.

You can copy individual skill folders into `.agents/skills/` without repository integration. Their required references are local and no other Courtside skill is mandatory. Use `TASK_ROUTING.md` as a manual reference when coordinating them. Avoid duplicate skill names across repository/user scopes; Codex does not merge same-named skills.

The installer deliberately supports repository scope only. It does not change a user's global skill directory or infer legacy discovery locations. Use the locations supported by your installed Codex version if its behavior differs.

## Discovery smoke check

In a new or refreshed Codex session in the target repository, try:

> List the effective repository instruction sources and available courtside skills. Explain whether the Courtside integration block is active. Do not edit files.

Then try one relevant explicit invocation, for example:

> Use $courtside-task-routing to route a stale projection investigation. Give the first discriminating check and the required handoffs. Do not edit or deploy the application.

If the skill is absent, check the actual project root and `.agents/skills` path, duplicate names, effective overrides, and session discovery. Refresh/restart Codex if needed. File validation cannot prove host discovery or future model behavior.

## Updating an installed package

There is no destructive update mode. Keep the previous package and receipt, compare your modified skills and instructions, and manually reconcile changes in a branch or isolated copy. A differing marked block requires an intentional merge. Run preview and validation again after resolving conflicts.

## Removal and recovery

No automatic uninstall is included because post-install user edits must not be deleted by assumption. Inspect the receipt and current diff. Remove only the exact marked Courtside block you added, keeping every other instruction byte. Remove installed `courtside-*` directories and `.courtside/intelligence-v2/` only after confirming they contain no later work you need. Preserve backups until recovery is complete.

To restore `AGENTS.md` from the backup, first compare it with the current file. If there are later edits, remove the integration block manually and preserve those edits. Restore the whole backup only when replacing the current file will not discard later changes. If `AGENTS.md` was originally absent, remove a newly created file only when it contains solely this integration and no later content.

After an interrupted install, use the receipt/backup and named staging directory to reconcile partial state. Do not delete an unfamiliar existing destination merely to make a rerun succeed.
