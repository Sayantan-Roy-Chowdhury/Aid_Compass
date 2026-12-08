#!/usr/bin/env python3
"""Barrier helpers.

  python3 suggest_backups.py --barriers transportation documents
      -> strategies for each barrier type from assets/barrier-strategies.json
  python3 suggest_backups.py --modes in_person online phone --blocked in_person
      -> delivery modes that remain once a mode is ruled out
"""
import argparse
import json
from pathlib import Path

STRATEGIES = json.loads((Path(__file__).resolve().parent.parent / "assets" / "barrier-strategies.json").read_text())


def backup_modes(delivery_modes, blocked_modes):
    blocked = set(blocked_modes)
    return [mode for mode in delivery_modes if mode not in blocked]


def strategies(barriers):
    return {b: STRATEGIES.get(b, ["ask the organization directly; no standard workaround on file"]) for b in barriers}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--barriers", nargs="*", default=[])
    parser.add_argument("--modes", nargs="*", default=[])
    parser.add_argument("--blocked", nargs="*", default=[])
    args = parser.parse_args()
    out = {}
    if args.barriers:
        out["strategies"] = strategies(args.barriers)
    if args.modes:
        remaining = backup_modes(args.modes, args.blocked)
        out["remaining_modes"] = remaining
        out["still_reachable"] = bool(remaining)
    print(json.dumps(out or {"hint": "pass --barriers and/or --modes"}, indent=2))
