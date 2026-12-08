#!/usr/bin/env python3
"""Aggregate anonymous gap events (JSONL) into category counts.

  python3 aggregate_gaps.py EVENTS.jsonl [--min-count 5] [--include-demo]
Events with forbidden or unknown fields are rejected and reported, never counted.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

SCHEMA = json.loads((Path(__file__).resolve().parent.parent / "assets" / "gap-event-schema.json").read_text())
ALLOWED = set(SCHEMA["required"])


def aggregate(events: list[dict], min_count: int = 1) -> dict:
    counters = {"needs": Counter(), "barriers": Counter(), "unmet": Counter()}
    for event in events:
        counters["needs"].update(event.get("need_categories", []))
        counters["barriers"].update(event.get("barrier_types", []))
        counters["unmet"].update(event.get("unmet_needs", []))
    out = {key: {k: v for k, v in c.most_common() if v >= min_count} for key, c in counters.items()}
    out["suppressed_categories"] = sum(1 for c in counters.values() for v in c.values() if v < min_count)
    return out


def check(event: dict) -> list[str]:
    problems = [f"forbidden field '{key}'" for key in event if key in SCHEMA["forbidden"]]
    problems += [f"unexpected field '{key}'" for key in event if key not in ALLOWED and key not in SCHEMA["forbidden"]]
    problems += [f"missing field '{key}'" for key in ALLOWED if key not in event]
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("events")
    parser.add_argument("--min-count", type=int, default=5)
    parser.add_argument("--include-demo", action="store_true", help="count demo_data events too")
    args = parser.parse_args()
    accepted, rejected = [], []
    for number, line in enumerate(Path(args.events).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        event = json.loads(line)
        problems = check(event)
        if problems:
            rejected.append({"line": number, "problems": problems})
        elif event.get("demo_data") and not args.include_demo:
            continue
        else:
            accepted.append(event)
    report = {"events_counted": len(accepted), "min_count": args.min_count,
              "includes_demo": args.include_demo, **aggregate(accepted, args.min_count)}
    if rejected:
        report["rejected_events"] = rejected
    print(json.dumps(report, indent=2))
