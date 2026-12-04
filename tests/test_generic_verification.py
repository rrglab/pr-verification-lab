import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.verify import verify


class GenericVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Synthetic Test")
        self.git("config", "user.email", "test@example.invalid")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args],
                                       stderr=subprocess.DEVNULL, text=True).strip()

    def commit(self, name, source):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
        self.git("add", "--", name)
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def run_receipt(self, sha, **kwargs):
        return verify(self.repo, sha, kwargs.get("profile", "python-unittest"),
                      kwargs.get("timeout", 15), kwargs.get("trusted", True))

    def test_exact_commit_and_secret_environment_not_inherited(self):
        sha = self.commit("tests/test_example.py", """
import os
import unittest
class Check(unittest.TestCase):
    def test_secret(self):
        self.assertNotIn("RRGLAB_TEST_SECRET", os.environ)
        self.assertEqual(2+2, 4)
""")
        (self.repo / "tests/test_example.py").write_text("raise RuntimeError('dirty checkout')")
        old = os.environ.get("RRGLAB_TEST_SECRET")
        os.environ["RRGLAB_TEST_SECRET"] = "synthetic"
        try:
            result = self.run_receipt(sha)
        finally:
            if old is None:
                os.environ.pop("RRGLAB_TEST_SECRET", None)
            else:
                os.environ["RRGLAB_TEST_SECRET"] = old
        self.assertEqual(result["result"], "PASS")
        self.assertEqual(result["tree_sha"], self.git("rev-parse", sha+"^{tree}"))
        self.assertEqual(result["tests_reported"], 1)
        self.assertEqual(len(result["output_sha256"]), 64)
        self.assertIn("dirty checkout", (self.repo / "tests/test_example.py").read_text())

    def test_failure_does_not_disclose_raw_output(self):
        sha = self.commit("tests/test_fail.py", """
import unittest
class Check(unittest.TestCase):
    def test_failure(self):
        self.fail("SYNTHETIC_PRIVATE_MARKER")
""")
        result = self.run_receipt(sha)
        self.assertEqual(result["result"], "FAIL")
        self.assertNotIn("SYNTHETIC_PRIVATE_MARKER", str(result))

    def test_requires_explicit_trust(self):
        sha = self.commit("README", "synthetic")
        self.assertEqual(self.run_receipt(sha, trusted=False)["reason"], "EXPLICIT_TRUST_REQUIRED")

    def test_empty_tests_blocked(self):
        sha = self.commit("tests/test_empty.py", "# no tests")
        self.assertEqual(self.run_receipt(sha)["reason"], "NO_EXECUTED_TESTS")

    def test_skipped_tests_not_green(self):
        sha = self.commit("tests/test_skip.py", """
import unittest
class Check(unittest.TestCase):
    @unittest.skip("synthetic")
    def test_skip(self): pass
    def test_ok(self): pass
""")
        self.assertEqual(self.run_receipt(sha)["result"], "PARTIAL")

    def test_symlinks_blocked(self):
        self.commit("README", "synthetic")
        (self.repo / "link").symlink_to("README")
        self.git("add", "link")
        self.git("commit", "-qm", "link")
        result = self.run_receipt(self.git("rev-parse", "HEAD"))
        self.assertEqual(result["reason"], "LINK_OR_SUBMODULE_UNSUPPORTED")

    def test_timeout(self):
        sha = self.commit("tests/test_slow.py", """
import time
import unittest
class Check(unittest.TestCase):
    def test_slow(self): time.sleep(10)
""")
        self.assertEqual(self.run_receipt(sha, timeout=1)["reason"], "TEST_TIMEOUT")

    @unittest.skipUnless(shutil.which("node", path=os.defpath), "Node not installed")
    def test_node_profile(self):
        sha = self.commit("tests/example.test.mjs", """
import test from 'node:test';
import assert from 'node:assert/strict';
test('synthetic', () => assert.equal(2+2,4));
""")
        result = self.run_receipt(sha, profile="node-test")
        self.assertEqual(result["result"], "PASS")
        self.assertEqual(result["tests_reported"], 1)
        self.assertEqual(result["skipped_reported"], 0)

    @unittest.skipUnless(shutil.which("node", path=os.defpath), "Node not on the default path")
    def test_node_profile_reports_partial_not_pass_when_test_skips(self):
        sha = self.commit("tests/example.test.mjs", """
import test from 'node:test';
test('runs', () => {});
test.skip('does not run', () => {});
""")
        result = self.run_receipt(sha, profile="node-test")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["result"], "PARTIAL")
        self.assertEqual(result["tests_reported"], 2)
        self.assertEqual(result["skipped_reported"], 1)


if __name__ == "__main__":
    unittest.main()
