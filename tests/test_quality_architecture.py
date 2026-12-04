import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

p = Path(__file__).resolve().parents[1] / "scripts/check_architecture.py"
spec = importlib.util.spec_from_file_location("check_architecture", p)
arch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(arch)

class ArchitectureTests(unittest.TestCase):
    def test_explicit_import_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            subprocess.run(["git", "init", "-q", d], check=True)
            (root / "a.py").write_text("import requests.sessions\nfrom urllib import request\n")
            subprocess.run(["git", "-C", d, "add", "a.py"], check=True)
            policy = {"schema": "rrg-architecture/v1", "required_paths": ["a.py"],
                      "import_rules": [{"files": "a.py", "deny_imports": ["requests"]}]}
            r = arch.audit(root, policy)
            self.assertEqual(r["status"], "VIOLATIONS")
            self.assertEqual(r["violations"][0]["import"], "requests.sessions")
            policy["import_rules"][0]["deny_imports"] = ["socket"]
            self.assertEqual(arch.audit(root, policy)["status"], "PASS")
            policy["import_rules"][0]["files"] = "b.py"
            self.assertEqual(arch.audit(root, policy)["violations"][0]["kind"], "unmatched_rule")

    def test_empty_policy_rejected(self):
        with self.assertRaises(ValueError):
            arch.audit(Path("."), {"schema": "rrg-architecture/v1"})
