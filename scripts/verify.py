#!/usr/bin/env python3
"""Local, SHA-pinned test receipts for explicitly trusted source code."""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

SHA = re.compile(r"[a-f0-9]{40}\Z")
PROFILES = ("python-unittest", "node-test")
MAX_FILES = 4000
MAX_BYTES = 128 * 1024 * 1024


class Blocked(Exception):
    """A missing prerequisite or unsupported input, not a failed test."""


def git(repo, *args):
    env = {"PATH": os.defpath, "LANG": "C", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}
    return subprocess.run(
        ["git", "--no-replace-objects", "-c", "protocol.allow=never", "-C", str(repo), *args],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=30,
    ).stdout


def snapshot(repo, sha, destination):
    if git(repo, "rev-parse", sha + "^{commit}").decode().strip() != sha:
        raise Blocked("SHA_NOT_COMMIT")
    tree = git(repo, "rev-parse", sha + "^{tree}").decode().strip()
    entries = git(repo, "ls-tree", "-r", "-z", "-l", sha).split(b"\0")[:-1]
    if len(entries) > MAX_FILES:
        raise Blocked("FILE_LIMIT")
    total = 0
    paths = []
    for entry in entries:
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, oid, length = metadata.decode("ascii").split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise Blocked("LINK_OR_SUBMODULE_UNSUPPORTED")
        name = raw_path.decode("utf-8", errors="strict")
        parts = PurePosixPath(name).parts
        if (not parts or name.startswith("/") or "\\" in name
                or any(x in ("", ".", "..", ".git") for x in name.split("/"))):
            raise Blocked("UNSAFE_PATH")
        size = int(length)
        total += size
        if total > MAX_BYTES:
            raise Blocked("BYTE_LIMIT")
        data = git(repo, "cat-file", "blob", oid)
        actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if len(data) != size or actual != oid:
            raise Blocked("BLOB_MISMATCH")
        path = destination.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(data)
        path.chmod(0o700 if mode == "100755" else 0o600)
        paths.append(name)
    return tree, paths


def command(profile, paths):
    if profile == "python-unittest":
        if not any(p.startswith("tests/") and PurePosixPath(p).name.startswith("test")
                   and p.endswith(".py") for p in paths):
            raise Blocked("NO_TEST_FILES")
        return [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
    node = shutil.which("node", path=os.defpath)
    if not node:
        raise Blocked("NODE_NOT_INSTALLED")
    tests = sorted(p for p in paths if p.startswith("tests/") and
                   re.fullmatch(r"(?:test(?:[-_.].+)?|.+[.]test)[.](?:js|mjs|cjs)", PurePosixPath(p).name))
    if not tests:
        raise Blocked("NO_TEST_FILES")
    # The receipt parser expects TAP summaries, not Node's version-dependent default.
    return [node, "--test", "--test-reporter=tap", *tests]


def summarize(profile, log):
    if profile == "python-unittest":
        matches = re.findall(r"^Ran (\d+) tests? in ", log, re.M)
        count = int(matches[-1]) if matches else 0
        skipped = re.findall(r"skipped=(\d+)", log)
        # Expected failures and unexpected successes are not clean green evidence.
        xfail = re.findall(r"expected failures=(\d+)", log)
        return count, (int(skipped[-1]) if skipped else 0) + (int(xfail[-1]) if xfail else 0)
    tests = re.findall(r"^# tests (\d+)\s*$", log, re.M)
    skips = re.findall(r"^# skipped (\d+)\s*$", log, re.M)
    todos = re.findall(r"^# todo (\d+)\s*$", log, re.M)
    return (int(tests[-1]) if tests else 0,
            (int(skips[-1]) if skips else 0) + (int(todos[-1]) if todos else 0))


def verify(repo, sha, profile, timeout, trusted):
    start = time.monotonic()
    receipt = {"schema": "rrglab.quality-receipt.v1", "target_sha": sha if SHA.fullmatch(sha) else None,
               "profile": profile, "result": "BLOCKED", "exit_code": None,
               "verifier_uploaded_source": False, "verifier_disclosed_raw_output": False,
               "execution_boundary": "trusted_local_code_not_sandboxed", "network_isolation": False}
    try:
        if not trusted:
            raise Blocked("EXPLICIT_TRUST_REQUIRED")
        if not SHA.fullmatch(sha):
            raise Blocked("INVALID_SHA")
        if profile not in PROFILES or not 1 <= timeout <= 600:
            raise Blocked("INVALID_PROFILE_OR_TIMEOUT")
        if os.name != "posix":
            raise Blocked("POSIX_REQUIRED")
        with tempfile.TemporaryDirectory(prefix="rrglab-quality-") as temp:
            root = Path(temp)
            source = root / "src"
            home = root / "home"
            source.mkdir()
            home.mkdir()
            tree, paths = snapshot(repo, sha, source)
            receipt["tree_sha"] = tree
            receipt["tracked_files"] = len(paths)
            argv = command(profile, paths)
            env = {"PATH": os.defpath, "HOME": str(home), "TMPDIR": str(root),
                   "LANG": "C.UTF-8", "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            with tempfile.TemporaryFile(dir=root) as output:
                process = subprocess.Popen(argv, cwd=source, env=env, stdin=subprocess.DEVNULL,
                                           stdout=output, stderr=subprocess.STDOUT,
                                           start_new_session=True)
                try:
                    code = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    raise Blocked("TEST_TIMEOUT") from None
                finally:
                    # Stop descendants remaining in the runner's process group.
                    # This is cleanup, not containment of adversarial code.
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                output.seek(0)
                digest = hashlib.sha256()
                tail = b""
                for block in iter(lambda: output.read(65536), b""):
                    digest.update(block)
                    tail = (tail + block)[-65536:]
                receipt["output_sha256"] = digest.hexdigest()
                count, skipped = summarize(profile, tail.decode("utf-8", "replace"))
                receipt.update(exit_code=code, tests_reported=count, skipped_reported=skipped)
                if profile == "python-unittest" and code == 5 and count == 0:
                    raise Blocked("NO_EXECUTED_TESTS")
                if code != 0:
                    receipt["result"] = "FAIL"
                elif count <= skipped:
                    raise Blocked("NO_EXECUTED_TESTS")
                elif skipped:
                    receipt["result"] = "PARTIAL"
                else:
                    receipt["result"] = "PASS"
    except Blocked as exc:
        receipt["result"] = "BLOCKED"
        receipt["reason"] = str(exc)
    except (OSError, ValueError, subprocess.SubprocessError, UnicodeError):
        receipt["result"] = "BLOCKED"
        receipt["reason"] = "LOCAL_EXECUTION_OR_SNAPSHOT_ERROR"
    receipt["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--trusted-source", action="store_true",
                        help="Confirm code is trusted to execute with your local user privileges")
    args = parser.parse_args()
    receipt = verify(args.repo.resolve(), args.sha, args.profile, args.timeout, args.trusted_source)
    print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
