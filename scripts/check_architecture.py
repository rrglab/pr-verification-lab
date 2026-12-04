#!/usr/bin/env python3
"""Explicit Python architecture contracts; no inferred architecture or target execution."""
import argparse
import ast
import fnmatch
import json
import os
from pathlib import Path
import subprocess
import sys

def audit(root, policy):
    if not isinstance(policy, dict) or policy.get("schema") != "rrg-architecture/v1":
        raise ValueError("Invalid policy schema")
    required = policy.get("required_paths", [])
    rules = policy.get("import_rules", [])
    if not isinstance(required, list) or not isinstance(rules, list):
        raise ValueError("Invalid rule list")
    if not required and not rules:
        raise ValueError("Empty policy")
    names = set(os.fsdecode(x) for x in subprocess.check_output(
        ["git", "-C", str(root), "ls-files", "-z"]).split(b"\0") if x)
    violations = []
    for path in required:
        if not isinstance(path, str):
            raise ValueError("Invalid path")
        if path not in names:
            violations.append({"kind": "missing_path", "path": path})
    for rule in rules:
        if (not isinstance(rule, dict) or not isinstance(rule.get("files"), str) or
                not isinstance(rule.get("deny_imports"), list) or not rule["deny_imports"] or
                not all(isinstance(x, str) and x for x in rule["deny_imports"])):
            raise ValueError("Invalid import rule")
        paths = sorted(n for n in names if fnmatch.fnmatchcase(n, rule["files"]) and n.endswith(".py"))
        if not paths:
            violations.append({"kind": "unmatched_rule", "pattern": rule["files"]})
        for name in paths:
            p = root / name
            if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()) or p.stat().st_size > 2 * 1024 * 1024:
                violations.append({"kind": "unsupported_file", "path": name})
                continue
            try:
                tree = ast.parse(p.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeError, OSError):
                violations.append({"kind": "unreadable_source", "path": name})
                continue
            for node in ast.walk(tree):
                imports = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [("." * node.level) + (node.module or "")] if isinstance(node, ast.ImportFrom) else [])
                for imported in imports:
                    if any(imported == denied or imported.startswith(denied + ".") for denied in rule["deny_imports"]):
                        violations.append({"kind": "forbidden_import", "path": name, "line": node.lineno, "import": imported})
    return {"schema": "rrg-architecture-result/v1", "status": "VIOLATIONS" if violations else "PASS",
            "rule_count": len(required) + len(rules), "violations": violations,
            "scope": "Declared tracked paths and static Python import boundaries only"}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--policy", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    result = audit(a.repo.resolve(), json.loads(a.policy.read_text()))
    result["commit"] = subprocess.check_output(["git", "-C", str(a.repo), "rev-parse", "HEAD"], text=True).strip()
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return int(result["status"] != "PASS")

if __name__ == "__main__":
    sys.exit(main())
