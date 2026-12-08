#!/usr/bin/env python3
"""Validate a support plan JSON against the plan template.

Usage: python3 validate_plan.py plan.json   (use - for stdin)
Exit code 0 when valid, 1 when errors were found. Warnings never fail.
"""
import json
import sys
from pathlib import Path

TEMPLATE = json.loads((Path(__file__).resolve().parent.parent / "assets" / "plan-template.json").read_text())
SOFT_FIELDS = {"requested_needs", "barrier_types", "demo_data_notice", "revision_count", "document_backpack",
               "contact_drafts", "confidence_notes"}


def _ids(items):
    out = []
    for item in items or []:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict):
            out.append((item.get("resource") or item).get("resource_id"))
    return out


def validate(plan: dict) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    for field in TEMPLATE["required"]:
        if field not in plan:
            (warnings if field in SOFT_FIELDS else errors).append(f"missing {field}")
    step = plan.get("best_first_step") or {}
    if not step.get("action"):
        errors.append("missing best_first_step.action")
    elif not step.get("resource_id"):
        warnings.append("best_first_step has no resource_id; is it tied to a real resource?")
    a, b = plan.get("plan_a", {}), plan.get("plan_b", {})
    if a.get("resource_ids") and a.get("resource_ids") == b.get("resource_ids"):
        errors.append("Plan B must differ from Plan A")
    if not b.get("use_when"):
        warnings.append("Plan B has no use_when trigger")
    drafts = plan.get("contact_drafts", [])
    if len(drafts) > TEMPLATE["max_contact_drafts"]:
        errors.append(f"too many contact drafts ({len(drafts)} > {TEMPLATE['max_contact_drafts']})")
    selected = set(_ids(plan.get("selected_resources")))
    if len(selected) > TEMPLATE["max_primary_resources"]:
        errors.append(f"too many selected resources ({len(selected)} > {TEMPLATE['max_primary_resources']})")
    if selected:
        used = set(a.get("resource_ids", []) + b.get("resource_ids", []) + [d.get("resource_id") for d in drafts])
        if step.get("resource_id"):
            used.add(step["resource_id"])
        stray = sorted(rid for rid in used - selected if rid)
        if stray:
            errors.append(f"resources used but not selected: {stray}")
    backpack = " ".join(plan.get("document_backpack", [])).lower()
    if backpack and "if available" not in backpack and "confirm" not in backpack:
        warnings.append("document backpack never says 'if available' or 'confirm'; are all items truly mandatory?")
    if not plan.get("confidence_notes"):
        warnings.append("no confidence notes")
    return errors, warnings


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raw = sys.stdin.read() if sys.argv[1] == "-" else Path(sys.argv[1]).read_text()
    errs, warns = validate(json.loads(raw))
    print(json.dumps({"valid": not errs, "errors": errs, "warnings": warns}, indent=2))
    sys.exit(1 if errs else 0)
