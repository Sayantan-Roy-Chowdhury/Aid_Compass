---
name: community-gap-analysis
description: Aggregates anonymous, category-level signals from support conversations (which needs people asked for, which barriers they faced, which needs had no matching service) into a community gap report, without ever storing or exposing an individual's story, contacts or location. Use it whenever someone wants unmet-need statistics, service-gap or demand dashboards, impact reporting for a navigation tool, or asks how to log support requests for planning while protecting privacy. Part of the AidCompass navigator; works standalone.
license: Apache-2.0
compatibility: Optional aggregator needs Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (Community Pulse role)
---

# Community Gap Analysis

Patterns across many requests ("evening food access is the top unmet need in this
area") help local organizations plan. A single story leaking into a dashboard can harm
a real person. This skill keeps the first without risking the second.

## Rules

1. **Store taxonomy values, never text.** An event holds only: a timestamp (bucketed
   for reporting), need categories, barrier types, unmet need categories, the resource
   IDs offered, and a demo-data flag. The schema is in
   `assets/gap-event-schema.json`.
2. **Strip everything else**: names, contact details, account IDs, exact addresses or
   coordinates, raw messages or summaries, health, immigration, legal, school or family
   narratives, and outreach drafts. See `references/anonymization.md`.
3. **Separate demand from supply gaps.** `need_categories` is what people asked for;
   `unmet_needs` is what nothing matched. They answer different questions, so report
   them separately.
4. **Suppress small groups.** In production, hide any category seen fewer than about 5
   times so that no individual can be singled out.
5. **Label demo data as demo data.** Don't mix synthetic and real events in one report.
6. **Logging is best-effort.** A failed analytics write must never block or delay the
   person's actual answer.

## Aggregate

```
python3 scripts/aggregate_gaps.py gap_events.jsonl --min-count 5
```

This validates each event against the schema, rejects any event carrying forbidden
fields, and prints counts for needs, barriers and unmet needs, suppressing categories
under the threshold.

When presenting results, lead with the unmet needs (the actionable gap), then demand,
then barriers. Note the time window, the number of events and the suppression threshold.
