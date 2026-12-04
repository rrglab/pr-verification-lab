#!/usr/bin/env python3
"""Audit already installed Python distributions, without resolving or installing subject code."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

def classify(raw, exit_code):
    if not isinstance(raw, dict) or not isinstance(raw.get("dependencies"), list):
        raise ValueError("Invalid pip-audit JSON")
    audited, skipped, findings = [], [], []
    for entry in raw["dependencies"]:
        if not isinstance(entry.get("name"), str):
            raise ValueError("Missing dependency name")
        if entry.get("skip_reason"):
            skipped.append({"name":entry["name"],"reason":entry["skip_reason"]})
            continue
        if not isinstance(entry.get("version"), str) or not isinstance(entry.get("vulns"), list):
            raise ValueError("Invalid audited dependency")
        audited.append({"name":entry["name"],"version":entry["version"]})
        for vuln in entry["vulns"]:
            findings.append({"name":entry["name"],"version":entry["version"],
                             "id":vuln["id"],"fix_versions":vuln.get("fix_versions",[])})
    if exit_code not in (0,1) or (exit_code==1 and not findings) or (exit_code==0 and findings):
        status="ERROR"
    elif not audited or skipped:
        status="INCOMPLETE"
    else:
        status="FINDINGS" if findings else "CLEAR"
    return {"status":status,"audited":audited,"skipped":skipped,"findings":findings,
            "findings_present":bool(findings),"exit_code":exit_code}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--auditor-python",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    subject=subprocess.check_output([sys.executable,"-c","import sysconfig,json;print(json.dumps(sorted({sysconfig.get_path('purelib'),sysconfig.get_path('platlib')})))"],text=True)
    command=[a.auditor_python,"-m","pip_audit","--format","json","--progress-spinner","off","--skip-editable","--desc","off"]
    for path in json.loads(subject):
        command.extend(["--path",path])
    report={"schema":"rrg-installed-python-audit/v1","commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "scope":"Installed CI Python distributions; editable local project excluded; not source or lockfile proof"}
    try:
        proc=subprocess.run(command,capture_output=True,timeout=240)
        report["output_sha256"]=hashlib.sha256(proc.stdout).hexdigest()
        report.update(classify(json.loads(proc.stdout),proc.returncode))
    except (OSError,ValueError,KeyError,subprocess.TimeoutExpired):
        report.update(status="ERROR",findings_present=None)
    a.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:report.get(k) for k in ("status","commit","findings_present")}))
    return int(report["status"]=="ERROR")
if __name__=="__main__":
    sys.exit(main())
