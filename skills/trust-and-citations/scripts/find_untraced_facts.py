#!/usr/bin/env python3
"""List phone numbers, emails and URLs in a text that no source record contains.

  python3 find_untraced_facts.py --text answer.md --records resources.jsonl|records.json|plan.json
Exit code 0 when every contact fact is traced, 1 otherwise.

Records may be JSONL (one record per line) or any JSON document; every string inside
them counts as a source. Phone numbers are compared by digits only.
"""
import argparse
import json
import re
import sys
from pathlib import Path

EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
URL = re.compile(r"https?://[^\s)\]>\"']+", re.I)
PHONE = re.compile(r"(?:\+?\d{1,2}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b")


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)


def load_sources(path: Path) -> str:
    raw = path.read_text(encoding="utf-8")
    try:
        docs = [json.loads(raw)]
    except json.JSONDecodeError:
        docs = [json.loads(line) for line in raw.splitlines() if line.strip()]
    return "\n".join(s for doc in docs for s in strings(doc))


def digits(text: str) -> str:
    out = re.sub(r"\D", "", text)
    return out[-10:]


def untraced(text: str, sources: str) -> list[dict]:
    lower = sources.lower()
    source_phones = {digits(m.group(0)) for m in PHONE.finditer(sources)}
    problems = []
    for m in EMAIL.finditer(text):
        if m.group(0).lower() not in lower:
            problems.append({"kind": "email", "value": m.group(0)})
    for m in URL.finditer(text):
        url = m.group(0).rstrip(".,;:")
        if url.lower() not in lower:
            problems.append({"kind": "url", "value": url})
    for m in PHONE.finditer(text):
        if digits(m.group(0)) not in source_phones:
            problems.append({"kind": "phone", "value": m.group(0)})
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--text", required=True, help="file with the answer/plan text (- for stdin)")
    parser.add_argument("--records", required=True)
    args = parser.parse_args()
    text = sys.stdin.read() if args.text == "-" else Path(args.text).read_text(encoding="utf-8")
    found = untraced(text, load_sources(Path(args.records)))
    print(json.dumps({"traced": not found, "untraced": found}, indent=2))
    sys.exit(1 if found else 0)
