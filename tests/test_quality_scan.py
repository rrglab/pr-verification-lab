import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("quality_scan", Path(__file__).resolve().parents[1] / "scripts/quality_scan.py")
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)

class QualityTests(unittest.TestCase):
    def test_tracked_scope_and_complexity(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            subprocess.run(["git", "init", "-q", d], check=True)
            (root / "a.py").write_text("def f(x):\n" + "    if x: x -= 1\n" * 15 + "    return x\n")
            (root / "untracked.py").write_text("not included")
            (root / "bad.py").write_text("def =\n")
            subprocess.run(["git", "-C", d, "add", "a.py", "bad.py"], check=True)
            m = quality.metrics(root)
            self.assertEqual(m["counts"]["python_files"], 2)
            self.assertEqual(m["complex_functions"][0]["complexity_estimate"], 16)
            self.assertEqual(m["python_parse_errors"][0]["path"], "bad.py")
            self.assertEqual(m["coverage"], "NOT_MEASURED")

    def test_missing_error_and_finding_distinct(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with patch.object(quality.shutil, "which", return_value=None):
                self.assertEqual(quality.observe("x", ["x"], root)["status"], "MISSING")
            self.assertEqual(quality.observe("x", ["python3", "-c", "raise SystemExit(1)"], root)["status"], "FINDINGS")
            self.assertEqual(quality.observe("x", ["python3", "-c", "raise SystemExit(2)"], root)["status"], "ERROR")
            self.assertEqual(quality.observe("x", ["python3", "-c", "print('bad')"], root, parser=lambda j: j)["status"], "ERROR")
            result = quality.observe("x", ["python3", "-c", "import sys; print('{\"count\":1}'); print('diagnostic', file=sys.stderr)"], root, parser=lambda j: j)
            self.assertEqual(result["status"], "FINDINGS")
