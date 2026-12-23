"""Fail on a Python vulnerability that has a fixed release.

Reads `pip-audit -f json` from stdin. A vulnerability with a fixed
version fails the build: upgrade the package. One without a fix yet is
reported as a warning and checked again on every run (the security
workflow runs weekly), the same rule as Trivy's --ignore-unfixed.
"""

import json
import sys

report = json.load(sys.stdin)
fixable = 0
for dependency in report["dependencies"]:
    for vuln in dependency.get("vulns", []):
        name, version = dependency["name"], dependency["version"]
        fixes = ", ".join(vuln.get("fix_versions") or [])
        if fixes:
            fixable += 1
            print(f"::error::{name} {version}: {vuln['id']}, fixed in {fixes}")
        else:
            print(f"::warning::{name} {version}: {vuln['id']}, no fixed release yet")

print(f"{fixable} fixable vulnerabilities in {len(report['dependencies'])} packages.")
sys.exit(1 if fixable else 0)
