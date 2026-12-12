# Quality Factory Lite

**Tool · [public source releases](https://github.com/rrglab/pr-verification-lab/releases).** Repository: `rrglab/pr-verification-lab` · [One-test receipt, no API key](https://github.com/rrglab/rrglab/blob/main/VERIFY.md#quality-factory-lite--get-one-receipt).

## Start here

Run local tests and create commit-specific verification receipts. Requires Git, Python 3 and Bash on a POSIX system. Optional scanners are not needed. For a full `PASS` on this repository, also install Node.js 18+ on the operating system's default executable path (usually `/bin:/usr/bin` on Linux). A Node binary available only in your shell or version manager is not visible to the verifier's reduced environment.

For a reproducible start, resolve the intended tag from the [public releases](https://github.com/rrglab/pr-verification-lab/releases), check out that commit, and compare `git rev-parse HEAD` with the expected full SHA before running tests. The code block below runs in that checkout and does not select a different revision.

```sh
git rev-parse HEAD
python3 -m unittest discover -s tests -v
python3 scripts/check_public_scope.py
python3 scripts/verify.py --repo . --sha "$(git rev-parse HEAD)" --profile python-unittest --trusted-source
```

The final command emits a JSON receipt for the trusted checked-out commit. If the default path has no Node binary, the Node self-tests are skipped and the receipt is `PARTIAL` (nonzero exit), even if the Python test command reports `OK` with skips. Do not weaken the reduced environment to obtain a pass. Run bash scripts/run_local_checks.sh for the full local scanner suite. A receipt is not an independent attestation. Never run untrusted code without an external sandbox.

**Using an AI agent?** Give it the [agent instructions](AGENTS.md).

Public isolated verification fixtures for Quality Factory. The local verifier **does not require GitHub Actions**. This repository also maintains [optional public CI quality evidence](.github/workflows/quality.yml) and an [architecture and mutation pilot](.github/workflows/mutation.yml), separate from local exact-commit receipts.

## Tools

Run locally: `bash scripts/run_local_checks.sh`.

Required: Python unit tests, compileall, and public-scope policy.
Optional when installed: Ruff, Bandit, yamllint, ShellCheck, pip-audit, npm audit/lint/types/tests, detect-secrets, Zizmor. The runner reports skipped tools; skipped checks do not count as green evidence.

CodeRabbit, Dependabot, GitHub code scanning and the optional CI jobs are separate evidence sources, not prerequisites for local verification. Review their actual runs and findings; do not treat the presence of an integration, a skipped check, or a green job as production assurance.

## Notary — a receipt for every number

`scripts/notary.py` is an Apache-2.0 adaptation of the upstream Notary skill
(`agent_skills/notary`, upstream @ `8d0e5935981dc6f65842d5c6c734ce42f6e47c75`).
It checks that every result number in a report has a receipt in
`.notary/turn.json` — a file quote, logged command output, calculation, user
statement, or explicit `N/A` — and fails closed on missing, expired or drifted
receipts. Standard library only and offline; it writes only the explicit
`.notary/` directory in the project being checked.

```bash
python3 scripts/notary.py check --message report.md --dir /path/to/project
python3 tests/test_notary.py
```

The suite covers command matching, file drift, calculations, `N/A` handling,
the exact footer exemption, and Stop-hook behavior.

## Procedure

1. Confirm permission to publish every file. Use synthetic/original fixtures, not private repository mirrors.
2. Open a PR with a reproducible fixture and exact source/head SHA.
3. Run local checks on the exact PR head and record actual results, failures and skips.
4. Consider independent CodeRabbit findings, fix and retest.
5. Apply approved changes in the real target repository and run its own local tests before merge.

A green lab fixture is **not** proof that the target repository is green or production ready.
Do not copy customer data, secrets, internal URLs, production dumps or proprietary files here. Do not use public publishing to evade service licensing or usage terms.

## Quality Factory Lite — reusable local receipts

Run a selected test profile against an exact, already available Git commit:

```bash
python3 scripts/verify.py --repo /path/to/trusted/repo --sha <40-character-commit> --profile python-unittest --trusted-source
python3 scripts/verify.py --repo /path/to/trusted/repo --sha <40-character-commit> --profile node-test --trusted-source
```

The verifier reconstructs regular tracked blobs in a fresh temporary directory, checks each blob's Git object hash, executes an explicit test profile, and emits a JSON receipt with commit/tree SHA, test outcome, exit code and output digest. It never imports uncommitted source changes or prints raw test output. No package installation, GitHub Actions or automatic publication is performed. Existing JustYou-specific verification remains available separately.

- Python profile: standard-library unittest discovery under tests/.
- Node profile: Node 18+ built-in test runner, conventional test filenames under tests/.
- PASS requires a successful exit and at least one executed test without skips; PARTIAL, FAIL and BLOCKED return nonzero.
- POSIX, SHA-1 Git repositories only; symlinks and submodules are rejected. Dependencies must already be available to the selected runtime.
- **Trusted source only.** A temporary checkout and reduced environment are not a security sandbox. The test process runs with local-user permissions and can access files and network. Run untrusted PRs only in a separate, externally enforced sandbox. Receipts are local observations, not signatures, independent attestations or proof of production readiness.
