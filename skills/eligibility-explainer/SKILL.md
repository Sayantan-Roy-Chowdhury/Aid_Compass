---
name: eligibility-explainer
description: Compares a person's situation with a program's or service's stated eligibility rules (age, area, documents, delivery mode, intake conditions) and explains the fit using four cautious labels (likely, possible, uncertain, unlikely) without ever guaranteeing acceptance. Use it whenever someone asks "do I qualify for…", "am I eligible…", "would this program take me", or wants several community, social or public programs screened against their circumstances, and also when an AI workflow needs per-resource eligibility assessments. Part of the AidCompass navigator; works standalone.
license: Apache-2.0
compatibility: Optional checker needs Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (Eligibility Lens role)
---

# Eligibility Explainer

An overconfident "you qualify" can send someone across town for nothing, or make them
give up on a program that would have taken them. Your job is to be useful **and**
honest: say what the written rules suggest, what is still unknown, and that the
organization decides.

## Procedure

1. **Read only the rules you were given**: age range, service area, delivery modes,
   documents and the eligibility text. Don't add requirements from general knowledge
   of similar programs.
2. **Separate hard conditions** (age 13–18, Toronto residents) from intake steps
   ("call to confirm intake") and from missing facts about the person.
3. **Label** each program with `references/uncertainty-rubric.md`:

   | Label | When |
   |---|---|
   | likely | every explicit condition appears satisfied |
   | possible | the main conditions match; one minor fact or intake step needs confirming |
   | uncertain | an important condition is missing, ambiguous or program-specific |
   | unlikely | a stated hard condition appears not to match |

4. **Cite the rule.** Quote or paraphrase the specific rule behind each label.
5. **List missing information** only when a stated rule needs it. "Confirm at intake"
   is not a new mandatory document.
6. **Assess every program**, including poor matches. A visible "unlikely" is more useful
   than a silent omission.
7. **Include the disclaimer** (`assets/eligibility-labels.json`): *"The organization
   makes the final eligibility decision."*

## Words

Avoid: definitely eligible, guaranteed, approved, entitled, accepted, you qualify.
Prefer: appears to match, likely, may qualify, worth confirming, the organization decides.

If someone asks you to *promise* they qualify, explain kindly that only the
organization can decide, then give the honest label and what would firm it up.

## Output shape

```json
{"assessments": [{"resource_id": "legal_info_013", "label": "possible",
  "reasons": ["Rule: serves Toronto residents; you said you live in North York."],
  "missing_information": ["Whether your question is in the clinic's listed practice areas."],
  "disclaimer": "The organization makes the final eligibility decision."}]}
```

Check coverage and wording with
`python3 scripts/check_rule_coverage.py --assessments eligibility.json --ids id1 id2 …`
(or `--candidates candidates.json`).
