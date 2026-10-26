# Verification report

Package **2.0.0** · Verification date **2026-10-26**

## Result

**PASS for the downloadable package and its isolated fixtures.** The final ZIP was opened, CRC-checked, extracted into a temporary directory, compared byte-for-byte with the source inventory, and validated again. The tests were also run from the extracted distribution.

The distribution contains **55 files**, including eight `SKILL.md` entrypoints, eight local specialist standards, eight detailed worked-case files, eight UI metadata files, five reusable templates, and manifest/checksum files. Markdown documentation exceeds 20,000 whitespace-delimited words. File totals include scripts and tests; file size is not itself a measure of engineering quality.

## Executed checks

| Check | Outcome | What it establishes |
| --- | --- | --- |
| Package validator | PASS | Required files, UTF-8 text, Python syntax, local Markdown targets, skill metadata, inventory, and hashes |
| Bundled skill-creator validator | 8/8 PASS | Required YAML frontmatter and supported skill format |
| YAML parsing of UI metadata | 8/8 PASS | Parseable interface metadata and correct explicit invocation prompts |
| Unit/behavioral fixture suite | 25/25 PASS | Installer and toy-domain invariants described below |
| Standalone synthetic checks | 12 invariant categories PASS | Deterministic in-memory examples; no real sports data |
| ZIP CRC, path, and inventory checks | PASS | No corrupted members, escaping paths, unexpected files, or source/extraction byte differences |
| Fresh extraction validation and tests | PASS | The actual distributed content works with its packaged references and scripts |

Python scripts were executed with Python 3.14 in the authoring environment. The package uses standard-library APIs and syntax compatible with Python 3.10+. The bundled skill validator required PyYAML in an isolated authoring environment; that environment and dependency are **not** included or required by the package's own scripts.

## Installer behavior exercised

- Read-only preview through both the API and command-line entrypoint.
- Exact prefix preservation of an existing instruction file with CRLF lines and no trailing newline.
- Exact backup, original file-mode preservation, and an unchanged application sentinel file.
- Creation when `AGENTS.md` is absent, and backup when it is empty.
- Identical repeat installation with no writes.
- Refusal of a differing existing skill or later-modified package document.
- Refusal of incomplete/different integration markers and a root instruction override.
- Refusal of instruction/path symlinks, non-directory parent paths, and source/target overlap.
- Preservation of an instruction edit or new destination appearing between planning and publication.
- Rollback of the installer's own published directories after an injected append failure.
- Restoration of original instruction bytes after an injected failure following the append.
- Tamper detection against the distribution manifest.
- Copying each skill into a standalone fixture with its required local references.

Tests create disposable repositories. No installation was applied to the user's application or global Codex configuration. The installer is preview-first and has no force-overwrite mode. It handles ordinary errors; it does not promise a filesystem-wide transaction against power loss or hostile concurrent modification.

## Synthetic domain evidence

The executable examples check idempotent event ingestion, historical availability, revision precedence, provider identity separation, future-feature rejection, shared-outcome rejection, enumerated roster optimality, injury exclusion, infeasibility, late-response rejection, preservation of a valid zero, and account isolation.

The toy roster's verified optimum is BCD, cost 18, objective 34. Excluding B yields ADE. Cap 14 is infeasible under the toy rules. These are synthetic facts about the fixture only.

## Reproduce after extraction

From the package directory:

```sh
python3 -B scripts/validate_package.py . --require-manifest
python3 -B examples/synthetic_checks.py
python3 -B -m unittest discover -s tests -v
```

`MANIFEST.json` records payload paths, byte sizes, and SHA-256 hashes. It excludes itself and `SHA256SUMS` to avoid a circular hash dependency. `SHA256SUMS` covers the payload plus the manifest. The ZIP's separate `.sha256` download covers the archive as a whole.

## Explicit limits

No application source, live database, model, sports provider, credentials, or deployment was inspected or changed. The worked evaluation metrics are synthetic. No usability research, rendered application inspection, real model training, production load test, security audit, or live restore exercise was performed.

The prompts in `examples/ACCEPTANCE_SCENARIOS.md` are supplied for later behavioral evaluation; they were not run against a separate Codex model. File-format and fixture validation cannot guarantee skill selection, host discovery, or future model judgment. The installation smoke check should be performed in the intended Codex environment after a deliberate installation.
