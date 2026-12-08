#!/usr/bin/env python3
"""Render an outreach draft from assets/message-templates.json.

  python3 render_contact_draft.py --channel email|text|phone_script --service "food pickup" [--question "…"]…
Prints JSON {channel, subject?, body, word_count, warnings}. It never sends anything.
"""
import argparse
import json
import re
from pathlib import Path

TEMPLATES = json.loads((Path(__file__).resolve().parent.parent / "assets" / "message-templates.json").read_text())
SENSITIVE = re.compile(r"\b(diagnos\w*|immigration|status|refugee|undocumented|evict\w*|abuse|court|"
                       r"\d{1,5}\s+\w+\s+(street|st|avenue|ave|road|rd))\b", re.I)


def render(template: str, **values: str) -> str:
    return template.format(**values)


def build(channel: str, service: str, questions: list[str]) -> dict:
    template = TEMPLATES[channel]
    body = render(template["body"] if isinstance(template, dict) else template, service=service)
    if questions:
        extra = " ".join(q.strip() for q in questions)
        closing = "Thank you."
        if body.rstrip().endswith(closing):
            body = body.rstrip()[: -len(closing)].rstrip() + " " + extra + " " + closing
        else:
            body = body.rstrip() + " " + extra
    draft = {"channel": channel, "body": body}
    if isinstance(template, dict) and "subject" in template:
        draft["subject"] = render(template["subject"], service=service)
    words = len(body.split())
    warnings = []
    if words > 80:
        warnings.append(f"{words} words; shorter drafts are easier to send")
    if SENSITIVE.search(body):
        warnings.append("draft may contain sensitive detail; keep only what the question needs")
    draft.update(word_count=words, warnings=warnings)
    return draft


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--channel", required=True, choices=sorted(TEMPLATES))
    parser.add_argument("--service", required=True)
    parser.add_argument("--question", action="append", default=[])
    args = parser.parse_args()
    print(json.dumps(build(args.channel, args.service, args.question), indent=2))
