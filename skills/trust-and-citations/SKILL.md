---
name: trust-and-citations
description: Keeps every factual claim about a service, program or organization (phone, email, URL, hours, cost, documents, eligibility) traceable to a source record, and communicates how fresh and trustworthy that record is ("verified 12 days ago, official source" versus "confirm before visiting"). Use it whenever you recommend real-world services or resources from a directory or dataset, audit a referral list or support plan for hallucinated details, or need to judge whether listing information is stale. Part of the AidCompass navigator; works standalone.
license: Apache-2.0
compatibility: Optional scripts need Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (Trust Radar and Plan Critic roles)
---

# Trust and Citations

A wrong phone number or closed-on-Tuesdays address doesn't read like a typo to someone
who made the trip. It's a wasted afternoon, and often the last try. Treat the resource
record as the **only** source of facts, and make its reliability visible.

## Rules

1. **The record is the source.** Names, contacts, URLs, hours, costs, documents and
   eligibility come from the record, verbatim or faithfully paraphrased, or not at all.
   Fluent general knowledge ("most food banks open at 9") is not a source.
2. **Keep the provenance**: `resource_id`, `source_url`, `last_verified` and confidence
   travel with every recommendation.
3. **Express freshness.** Use `assets/source-confidence.json` and
   `references/trust-rubric.md`:
   - freshness: ≤30 days 1.0, ≤90 0.85, ≤180 0.65, ≤365 0.4, older 0.2
   - source weight: official 1.0, directory 0.8, demo 0.75, community 0.6
   - trust = 0.5·freshness + 0.3·source + 0.2·completeness → high ≥ 0.82, medium ≥ 0.58,
     otherwise low
   - Add **"confirm before visiting"** when confidence isn't high or the record is more
     than 90 days old.
4. **Keep scores apart.** A match score (how well this fits the person), source trust
   (how reliable the listing is) and eligibility (whether they'd be accepted) are three
   different things. Never let one stand in for another.
5. **Low-confidence records** shouldn't be the primary choice unless nothing better
   exists, and then the limitation must be prominent.

## Audit

A plan or answer **fails** if it names a resource that isn't among the selected
records, or states a fact that can't be traced to a field in that record. Two helpers
support the audit:

```
python3 scripts/score_freshness.py --last-verified 2026-05-01 --source-kind directory [--today 2026-12-05]
python3 scripts/find_untraced_facts.py --text answer.md --records resources.jsonl
```

`find_untraced_facts.py` lists every phone number, email address and URL in the text
that doesn't appear in any record. These are the most common hallucinations and the
most harmful ones.
