import importlib.util
from pathlib import Path
import unittest
p=Path(__file__).resolve().parents[1]/"scripts/audit_installed.py"
spec=importlib.util.spec_from_file_location("audit_installed",p)
audit=importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
class AuditTests(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(audit.classify({"dependencies":[{"name":"demo","version":"1","vulns":[]}]},0)["status"],"CLEAR")
    def test_finding(self):
        r=audit.classify({"dependencies":[{"name":"demo","version":"1","vulns":[{"id":"DEMO-1"}]}]},1)
        self.assertEqual(r["status"],"FINDINGS")
    def test_skipped_empty_and_inconsistent(self):
        self.assertEqual(audit.classify({"dependencies":[]},0)["status"],"INCOMPLETE")
        self.assertEqual(audit.classify({"dependencies":[{"name":"demo","skip_reason":"not indexed"}]},0)["status"],"INCOMPLETE")
        self.assertEqual(audit.classify({"dependencies":[]},1)["status"],"ERROR")
