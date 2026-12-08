#!/usr/bin/env python3
"""Deterministic freshness and source-trust score for a resource record.

  python3 score_freshness.py --last-verified 2026-07-01 [--source-kind official] [--completeness 1.0] [--today YYYY-MM-DD]
  python3 score_freshness.py --record record.json [--today YYYY-MM-DD]
"""
import argparse
import json
from datetime import date
from pathlib import Path

CONFIG = json.loads((Path(__file__).resolve().parent.parent / "assets" / "source-confidence.json").read_text())


def score(last_verified: date, today: date | None = None) -> float:
    days = max(0, ((today or date.today()) - last_verified).days)
    for limit, value in ((30, 1.0), (90, 0.85), (180, 0.65), (365, 0.4)):
        if days <= limit:
            return value
    return 0.2


def trust(last_verified: date, source_kind: str, completeness: float, today: date | None = None) -> dict:
    today = today or date.today()
    fresh = score(last_verified, today)
    total = 0.5 * fresh + 0.3 * CONFIG["source_weights"].get(source_kind, 0.6) + 0.2 * completeness
    label = "high" if total >= 0.82 else "medium" if total >= 0.58 else "low"
    age = max(0, (today - last_verified).days)
    return {"age_days": age, "freshness": fresh, "trust_score": round(total, 4), "confidence": label,
            "verify_before_visiting": label != "high" or age > 90}


def completeness_of(record: dict) -> float:
    contact = record.get("contact") or {}
    fields = [record.get("source_url"), contact.get("website") or contact.get("phone") or contact.get("email"),
              record.get("delivery_modes"), record.get("service_areas")]
    return sum(bool(f) for f in fields) / len(fields)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--record")
    parser.add_argument("--last-verified")
    parser.add_argument("--source-kind", default="directory")
    parser.add_argument("--completeness", type=float, default=1.0)
    parser.add_argument("--today")
    args = parser.parse_args()
    today = date.fromisoformat(args.today) if args.today else None
    if args.record:
        rec = json.loads(Path(args.record).read_text())
        result = trust(date.fromisoformat(rec["last_verified"]), rec.get("source_kind", "demo"), completeness_of(rec), today)
    elif args.last_verified:
        result = trust(date.fromisoformat(args.last_verified), args.source_kind, args.completeness, today)
    else:
        parser.error("pass --record or --last-verified")
    print(json.dumps(result, indent=2))
