# Agent instructions — pr-verification-lab

Run local tests and create commit-specific verification receipts. Requires Git, Python 3 and Bash on a POSIX system; optional scanners are not required for the first test.

## Install and verify

```sh
git clone https://github.com/rrglab/pr-verification-lab.git
cd pr-verification-lab
python3 -m unittest discover -s tests -v
python3 scripts/check_public_scope.py
python3 scripts/verify.py --repo . --sha "$(git rev-parse HEAD)" --profile python-unittest --trusted-source
```

The final command emits a JSON receipt for the trusted checked-out commit. Run bash scripts/run_local_checks.sh for the full local scanner suite. A receipt is not an independent attestation. Never run untrusted code without an external sandbox.

## Execution rules

- Read README.md and the supplied example before changing inputs.
- Report the actual command, exit status, observed output and any skips or errors. Do not claim a result you have not observed.
- Use an isolated working directory; never expose credentials or private inputs. Ask before enabling external effects or paid services.
