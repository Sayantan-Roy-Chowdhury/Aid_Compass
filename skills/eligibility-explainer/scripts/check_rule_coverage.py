#!/usr/bin/env python3
"""Check an eligibility report: full coverage, valid labels, disclaimer, cautious wording.

Usage:
  python3 check_rule_coverage.py --assessments eligibility.json (--ids ID [ID …] | --candidates candidates.json)
Exit code 0 when clean, 1 when problems were found.
"""
import argparse
import json
import re
import sys
from pathlib import Path

LABELS = json.loads((Path(__file__).resolve().parent.parent / "assets" / "eligibility-labels.json").read_text())
VALID = {key for key in LABELS if key != "required_disclaimer"}
FORBIDDEN = re.compile(r"\b(definitely eligible|guaranteed?|approved|entitled|you (?:will )?qualify|accepted)\b", re.I)


def missing_resource_ids(resource_ids, assessments):
    covered = {item.get("resource_id") for item in assessments}
    return [rid for rid in resource_ids if rid not in covered]


def check(resource_ids, report):
    assessments = report.get("assessments", report if isinstance(report, list) else [])
    problems = [f"no assessment for {rid}" for rid in missing_resource_ids(resource_ids, assessments)]
    seen = set()
    for item in assessments:
        rid = item.get("resource_id")
        if rid in seen:
            problems.append(f"{rid}: assessed more than once")
        seen.add(rid)
        if item.get("label") not in VALID:
            problems.append(f"{rid}: label {item.get('label')!r} not in {sorted(VALID)}")
        if not item.get("reasons"):
            problems.append(f"{rid}: no reason cites a supplied rule")
        text = " ".join(item.get("reasons", []) + item.get("missing_information", []))
        for match in FORBIDDEN.finditer(text):
            problems.append(f"{rid}: overclaiming wording {match.group(0)!r}")
        disclaimer = item.get("disclaimer", LABELS["required_disclaimer"])
        if "organization" not in disclaimer.lower():
            problems.append(f"{rid}: disclaimer must say the organization decides")
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--assessments", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ids", nargs="+")
    group.add_argument("--candidates", help="candidates.json from the navigator, or a list of resource records")
    args = parser.parse_args()
    if args.candidates:
        data = json.loads(Path(args.candidates).read_text())
        items = data.get("candidates", data) if isinstance(data, dict) else data
        ids = [(c.get("resource") or c)["resource_id"] for c in items]
    else:
        ids = args.ids
    found = check(ids, json.loads(Path(args.assessments).read_text()))
    print(json.dumps({"clean": not found, "problems": found}, indent=2))
    sys.exit(1 if found else 0)
