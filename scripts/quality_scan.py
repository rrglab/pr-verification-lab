#!/usr/bin/env python3
"""Read-only evidence scanner; no target code execution or implicit test claims."""
import argparse
import ast
import collections
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

MAX_BYTES = 2 * 1024 * 1024
MAX_FILES = 10000
BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp,
            ast.ExceptHandler, ast.Match, ast.comprehension)

def tracked(root):
    raw = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z"])
    for item in raw.split(b"\0"):
        if not item:
            continue
        name = os.fsdecode(item)
        p = root / name
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
            continue
        yield name, p

def complexity(node):
    return 1 + sum(isinstance(n, BRANCHES) for n in ast.walk(node)) + sum(
        len(n.values) - 1 for n in ast.walk(node) if isinstance(n, ast.BoolOp))

def metrics(root):
    counts = collections.Counter()
    clones = collections.defaultdict(list)
    high = []
    errors = []
    limited = False
    for i, (name, p) in enumerate(tracked(root)):
        if i >= MAX_FILES:
            limited = True
            break
        if p.suffix not in {".py", ".js", ".ts", ".mjs", ".cjs", ".tsx", ".jsx"}:
            continue
        if p.stat().st_size > MAX_BYTES:
            counts["oversize_skipped"] += 1
            continue
        try:
            src = p.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            counts["unreadable"] += 1
            continue
        counts["source_files"] += 1
        counts["source_lines"] += len(src.splitlines())
        if p.suffix != ".py":
            counts["js_ts_files"] += 1
            continue
        counts["python_files"] += 1
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            errors.append({"path": name, "line": exc.lineno})
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            counts["python_functions"] += 1
            score = complexity(node)
            if score >= 15:
                high.append({"path": name, "line": node.lineno, "complexity_estimate": score})
            # Exact structural body matches only; ignore tiny routines.
            if (node.end_lineno or node.lineno) - node.lineno >= 8:
                key = hashlib.sha256(ast.dump(ast.Module(body=node.body, type_ignores=[]),
                                              include_attributes=False).encode()).hexdigest()
                clones[key].append({"path": name, "line": node.lineno})
    duplicate_groups = [v for v in clones.values() if len(v) > 1]
    return {"counts": dict(counts), "python_parse_errors": errors,
            "complex_functions": high, "exact_python_body_duplicate_groups": duplicate_groups,
            "limited": limited, "coverage": "NOT_MEASURED", "mutation": "NOT_MEASURED",
            "complexity_scope": "Python AST heuristic; not full language cyclomatic analysis"}

def observe(name, command, root, finding_codes=(1,), parser=None, timeout=180):
    if not shutil.which(command[0]):
        return {"name": name, "status": "MISSING"}
    try:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            p = subprocess.run(command, cwd=root, stdout=out, stderr=err,
                               timeout=timeout, check=False)
            out.seek(0)
            digest = hashlib.sha256()
            size = 0
            retained = bytearray()
            for chunk in iter(lambda: out.read(65536), b""):
                digest.update(chunk)
                size += len(chunk)
                if len(retained) < 4 * 1024 * 1024:
                    retained.extend(chunk[:4 * 1024 * 1024-len(retained)])
            err.seek(0)
            digest.update(b"\0stderr\0")
            for chunk in iter(lambda: err.read(65536), b""):
                digest.update(chunk)
        status = "CLEAR" if p.returncode == 0 else "FINDINGS" if p.returncode in finding_codes else "ERROR"
        summary = None
        if parser and size == len(retained):
            try:
                summary = parser(json.loads(retained))
                if status == "CLEAR" and (summary.get("count", 0) or summary.get("total", 0)):
                    status = "FINDINGS"
            except (ValueError, TypeError, KeyError):
                status = "ERROR"
        elif parser:
            status = "ERROR"
        return {"name": name, "status": status, "exit_code": p.returncode,
                "output_sha256": digest.hexdigest(), "summary": summary}
    except (OSError, subprocess.TimeoutExpired):
        return {"name": name, "status": "ERROR"}

def scan(root):
    root = root.resolve()
    m = metrics(root)
    c = m["counts"]
    checks = []
    def add(name, applicable, command, **kwargs):
        checks.append(observe(name, command, root, **kwargs) if applicable else
                      {"name": name, "status": "NOT_APPLICABLE"})
    add("ruff", c.get("python_files", 0), ["ruff", "check", "--isolated", "--select", "E9,F", "--output-format", "json", "."],
        parser=lambda j: {"count": len(j), "codes": dict(collections.Counter(x["code"] for x in j))})
    add("bandit", c.get("python_files", 0), ["bandit", "-r", ".", "-ll", "-f", "json"],
        parser=lambda j: {"count": len(j["results"]), "scan_errors": len(j["errors"]),
                          "codes": dict(collections.Counter(x["test_id"] for x in j["results"]))})
    add("zizmor", (root / ".github/workflows").is_dir(), ["zizmor", "--offline", "--format", "json", ".github/workflows"],
        finding_codes=(10, 11, 12, 13, 14), parser=lambda j: {"count": len(j)})
    add("npm-audit", (root / "package-lock.json").is_file(), ["npm", "audit", "--package-lock-only", "--ignore-scripts", "--json", "--audit-level=high"],
        parser=lambda j: j["metadata"]["vulnerabilities"])
    # No dependency resolution or project installation in the static scanning job.
    req = root / "requirements.txt"
    checks.append({"name": "pip-audit", "status": "DEFERRED" if req.is_file() or (root / "pyproject.toml").is_file() else "NOT_APPLICABLE",
                   "reason": "Audit the resolved CI environment separately; do not build untrusted packages in static scanning."})
    for x in checks:
        if (x.get("summary") or {}).get("scan_errors"):
            x["status"] = "ERROR"
    status = "INCOMPLETE" if m["limited"] or c.get("oversize_skipped") or c.get("unreadable") or any(x["status"] in {"MISSING","ERROR","DEFERRED"} for x in checks) else "COMPLETE"
    findings = bool(m["python_parse_errors"] or m["complex_functions"] or m["exact_python_body_duplicate_groups"] or any(x["status"]=="FINDINGS" for x in checks))
    return {"schema": "rrg-quality-evidence/v1", "commit": subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"], text=True).strip(),
            "execution": status, "findings_present": findings, "metrics": m, "checks": checks,
            "decision": "ADVISORY_ONLY", "scope": "static scan; not test, coverage, mutation, or architecture proof"}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    report = scan(a.repo)
    a.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"execution": report["execution"], "findings_present": report["findings_present"], "checks": [(x["name"], x["status"]) for x in report["checks"]]}))
    return 0

if __name__ == "__main__":
    sys.exit(main())
