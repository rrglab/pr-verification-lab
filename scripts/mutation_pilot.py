#!/usr/bin/env python3
"""Bounded mutation pilot for Quality Factory's own evidence classifier."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

MUTANTS = {
    "complexity_off_by_one": ("return 1 + sum", "return 0 + sum"),
    "ignore_missing_scanner": ("if not shutil.which(command[0]):", "if False:"),
    "misclassify_findings": ("p.returncode in finding_codes", "p.returncode == 0"),
    "ignore_json_report": ("if parser and size == len(retained):", "if False:"),
    "discard_report_count": ('summary.get("count", 0)', 'summary.get("ignored", 0)'),
}

def trial(root, source, name, replacement=None):
    with tempfile.TemporaryDirectory() as d:
        target = Path(d)
        (target / "scripts").mkdir()
        (target / "tests").mkdir()
        if replacement:
            old, new = replacement
            if source.count(old) != 1:
                return {"name": name, "status": "INVALID"}
            source = source.replace(old, new, 1)
        try:
            ast.parse(source)
        except SyntaxError:
            return {"name": name, "status": "INVALID"}
        (target / "scripts/quality_scan.py").write_text(source)
        shutil.copyfile(root / "tests/test_quality_scan.py", target / "tests/test_quality_scan.py")
        try:
            p = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover",
                                "-s", "tests", "-p", "test_quality_scan.py"],
                               cwd=target, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            return {"name": name, "status": "ERROR"}
        log = p.stdout + p.stderr
        text = log.decode(errors="replace")
        status = "SURVIVED" if p.returncode == 0 else "ERROR"
        if p.returncode == 1 and re.search(r"FAILED \(failures=[1-9]\d*\)", text):
            status = "KILLED"
        return {"name": name, "status": status, "exit_code": p.returncode,
                "output_sha256": hashlib.sha256(log).hexdigest()}

def run(root):
    source = (root / "scripts/quality_scan.py").read_text()
    baseline = trial(root, source, "baseline")
    results = [trial(root, source, name, replacement) for name, replacement in MUTANTS.items()] if baseline["status"] == "SURVIVED" else []
    return {"schema": "rrg-mutation-pilot/v1",
            "commit": subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
            "baseline_pass": baseline["status"] == "SURVIVED",
            "mutants": results, "killed": sum(x["status"] == "KILLED" for x in results),
            "scope": "Five predetermined mutants of evidence classification only; not repository-wide mutation coverage"}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    result = run(Path(__file__).resolve().parents[1])
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 0 if result["baseline_pass"] and result["killed"] == len(MUTANTS) else 1

if __name__ == "__main__":
    sys.exit(main())
