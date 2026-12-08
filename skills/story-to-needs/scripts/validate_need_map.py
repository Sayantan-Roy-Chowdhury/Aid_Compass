#!/usr/bin/env python3
"""Validate a need map (a list of needs, or a profile object with a `needs` list).

Usage: python3 validate_need_map.py FILE.json   (use - for stdin)
Exit code 0 when valid, 1 when errors were found.
"""
import json
import sys
from pathlib import Path

TAXONOMY = set(json.loads((Path(__file__).resolve().parent.parent / "assets" / "need-taxonomy.json").read_text())) | {"other"}
URGENCIES = {"immediate", "today", "this_week", "ongoing", "unknown"}
BARRIERS = {"transportation", "documents", "cost", "schedule", "language", "accessibility",
            "digital_access", "childcare", "contact_anxiety", "safety", "other"}
REQUIRED_FIELDS = {"category", "statement", "urgency", "priority", "confidence", "keywords"}


def validate(data) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    needs = data.get("needs", []) if isinstance(data, dict) else data
    if not needs:
        warnings.append("no needs mapped; ask one clarifying question or use 'other' with keywords")
    for index, item in enumerate(needs):
        missing = REQUIRED_FIELDS - set(item)
        if missing:
            errors.append(f"need[{index}] missing {sorted(missing)}")
        if item.get("category") not in TAXONOMY:
            errors.append(f"need[{index}] category {item.get('category')!r} not in taxonomy")
        if item.get("urgency", "unknown") not in URGENCIES:
            errors.append(f"need[{index}] urgency {item.get('urgency')!r} invalid")
        if item.get("urgency") == "immediate":
            warnings.append(f"need[{index}] is 'immediate': route to emergency guidance before planning")
        if not 1 <= int(item.get("priority", 0)) <= 5:
            errors.append(f"need[{index}] priority must be 1..5")
        if not 0 <= float(item.get("confidence", -1)) <= 1:
            errors.append(f"need[{index}] confidence must be 0..1")
        if item.get("category") == "other" and not item.get("keywords"):
            errors.append(f"need[{index}] category 'other' requires keywords")
    categories = [item.get("category") for item in needs]
    duplicates = {c for c in categories if categories.count(c) > 1}
    if duplicates:
        warnings.append(f"repeated categories {sorted(duplicates)}: merge unless they are truly separate needs")
    if isinstance(data, dict):
        for index, barrier in enumerate(data.get("barriers", [])):
            if barrier.get("barrier") not in BARRIERS:
                errors.append(f"barrier[{index}] {barrier.get('barrier')!r} invalid")
        if len(data.get("clarifying_questions", [])) > 2:
            errors.append("more than two clarifying questions")
    return errors, warnings


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raw = sys.stdin.read() if sys.argv[1] == "-" else Path(sys.argv[1]).read_text()
    errs, warns = validate(json.loads(raw))
    print(json.dumps({"valid": not errs, "errors": errs, "warnings": warns}, indent=2))
    sys.exit(1 if errs else 0)
