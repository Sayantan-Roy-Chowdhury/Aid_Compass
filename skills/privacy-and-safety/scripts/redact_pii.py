#!/usr/bin/env python3
"""Redact or audit common personal identifiers in text.

Usage:
  python3 redact_pii.py [FILE]            print redacted text (stdin if no FILE)
  python3 redact_pii.py --audit [FILE]    print JSON findings; exit 1 if any were found

Pattern-based and deliberately conservative: it catches the obvious leaks (email,
phone, street address, date of birth, long ID numbers), but it is not a guarantee.
Still read the text yourself.
"""
import json
import re
import sys
from pathlib import Path

PATTERNS = {
    "email": (re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I), "[email omitted]"),
    "phone": (re.compile(r"(?:\+?\d{1,2}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b"), "[phone omitted]"),
    "street_address": (re.compile(
        r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Crescent|Cres|Way|Place|Pl)\b\.?"),
        "[address omitted]"),
    "date_of_birth": (re.compile(
        r"\b(?:born|dob|date of birth|birthday)\b[^.\n]{0,20}?\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b", re.I),
        "[date of birth omitted]"),
    "id_number": (re.compile(r"\b\d{3}[- ]?\d{3}[- ]?\d{3,4}\b(?![-.\s]?\d)"), "[id number omitted]"),
}
ORDER = ["email", "date_of_birth", "street_address", "phone", "id_number"]


def audit(text: str) -> list[dict]:
    findings = []
    for kind in ORDER:
        for match in PATTERNS[kind][0].finditer(text):
            findings.append({"kind": kind, "text": match.group(0), "start": match.start()})
    return findings


def redact(text: str) -> str:
    for kind in ORDER:
        pattern, replacement = PATTERNS[kind]
        text = pattern.sub(replacement, text)
    return text


if __name__ == "__main__":
    args = sys.argv[1:]
    mode_audit = "--audit" in args
    args = [a for a in args if a != "--audit"]
    text = Path(args[0]).read_text() if args else sys.stdin.read()
    if mode_audit:
        found = audit(text)
        print(json.dumps({"clean": not found, "findings": found}, indent=2))
        sys.exit(1 if found else 0)
    sys.stdout.write(redact(text))
