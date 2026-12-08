---
name: barrier-busting
description: Finds the practical obstacles that stop a person from actually reaching a service (transportation, documents or ID, schedule, language, accessibility, digital access, childcare, cost, anxiety about calling) and produces honest, record-supported workarounds such as remote options, low-documentation alternatives, evening hours or email instead of phone. Use it whenever someone says they can't get somewhere, don't have ID, can only go after work, don't want to call, need another language, or when comparing services by how reachable they are rather than just whether they exist. Part of the AidCompass navigator; works standalone.
license: Apache-2.0
compatibility: Optional helper needs Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (Barrier Breaker and Human-Feedback Replanner roles)
---

# Barrier Busting

The right program at the wrong hour, in the wrong language or behind a phone call the
person dreads is not the right program. This skill weighs *reachability*, and it stays
honest about what a service actually offers.

## Procedure (per service)

1. **Compare** the person's stated barriers with the service's delivery modes, hours,
   documents, languages, accessibility features, cost and contact channels.
2. **Barriers addressed**: those the record clearly solves, for example "online
   sessions 6–9 PM (schedule, travel)".
3. **Remaining barriers**: what is still in the way, stated plainly and without blame.
4. **Workarounds**: only what the record supports, or a question to ask the provider:
   "Ask whether alternatives to photo ID are accepted."
5. **Fit score** from 0 to 1: how well this service works around this person's
   barriers, where 1.0 means every stated barrier is handled.

`references/barrier-playbook.md` has a pattern for each barrier type, and
`assets/barrier-strategies.json` has the same as data. To get strategy suggestions and
the remaining modes once a mode is ruled out:

```
python3 scripts/suggest_backups.py --barriers transportation contact_anxiety
python3 scripts/suggest_backups.py --modes in_person phone online --blocked in_person phone
```

## Honesty limits

- Never claim a required document can be waived; ask instead.
- Never assume a building is accessible or that interpretation exists unless it's
  listed.
- Never infer hidden fees or free status that isn't on record.
- When a person changes constraints ("online only", "no calls"), re-check every option.
  Drop those that no longer fit rather than bending them.

## Output shape

```json
{"matches": [{"resource_id": "study_online_018", "fit_score": 0.95,
  "barriers_addressed": ["Online 6–9 PM (schedule, travel)", "Nickname is enough (documents)"],
  "remaining_barriers": [], "practical_workarounds": ["Use the email draft instead of calling."]}]}
```
