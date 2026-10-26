# Credential-free CI

`.github/workflows/ci.yml` runs on pushes, pull requests and manual dispatch.
Permissions are read-only; checkout does not persist credentials. Actions and the
Gitleaks download are pinned to reviewed commits/checksums. There is no automatic
production deployment, SSH credential, sportsbook key, database artifact upload,
or GitHub Pages publishing step.

The portable job uses Python 3.14 and Node 24 on Ubuntu, installs declared runtime
dependencies, runs `pip check`, guards private paths, parses Python source and
checks JavaScript/frontend module syntax. It runs portable Python fixtures and
JavaScript regressions selected by `tests/ci-suite.json`.

The manifest explicitly names local-only modules and eight artifact-dependent
cases. One Python recorded-board case and seven JavaScript archived-report cases
remain part of the complete Black-Box suite. They are not silently treated as
passing CI tests, and the CI output identifies them. The larger historical/model
validation suite requires separately retained private or large immutable research
artifacts and remains a mandatory local production-release gate.

The secret-scan job checks complete Git history with standard Gitleaks rules plus
a provider-specific rule and exact reviewed historical false positives. Reports
and console output redact secret matches. Ordinary CI never needs live providers.

Primary action guidance: [setup-python](https://github.com/actions/setup-python),
[setup-node](https://github.com/actions/setup-node), and
[GitHub workflow permissions](https://docs.github.com/en/actions/security-for-github-actions/security-guides/automatic-token-authentication).
