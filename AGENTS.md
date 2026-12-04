# Agent instructions — Quality Factory Lite

Run local tests and create commit-specific verification receipts. Requires Git, Python 3 and Bash on a POSIX system. For a complete `PASS`, Node.js 18+ must also be on the operating system's default executable path (usually `/bin:/usr/bin` on Linux). Optional scanners are not needed for the quick start.

## Install and verify

For a reproducible start, resolve the intended tag from the [public releases](https://github.com/rrglab/pr-verification-lab/releases), check out that commit, and compare `git rev-parse HEAD` with the expected full SHA before running tests. The code block below runs in that checkout and does not select a different revision.

```sh
git rev-parse HEAD
python3 -m unittest discover -s tests -v
python3 scripts/check_public_scope.py
python3 scripts/verify.py --repo . --sha "$(git rev-parse HEAD)" --profile python-unittest --trusted-source
```

The final command emits a JSON receipt for the trusted checked-out commit. Without Node on the default path it returns `PARTIAL` and exits nonzero, even if unittest prints `OK` with skips. Do not loosen the reduced environment to obtain a pass. Run bash scripts/run_local_checks.sh for the full local scanner suite. A receipt is not an independent attestation. Never run untrusted code without an external sandbox.

## Execution rules

- Read README.md and the supplied example before changing inputs.
- Report the actual command, exit status, observed output and any skips or errors. Do not claim a result you have not observed.
- Use an isolated working directory; never expose credentials or private inputs. Ask before enabling external effects or paid services.
