---
name: story-to-needs
description: Turns a messy, ordinary-language description of someone's situation into a structured map of separate support needs (food, tutoring, housing, jobs, newcomer help, transit, digital access, family, disability…) with urgency, priority, barriers, preferences and strengths, asking at most two clarifying questions. Use it whenever a person describes hardships in their own words and you need to work out what kinds of help or services to look for, triage an intake or case note, or feed a resource search, even if they never name a service category. Part of the AidCompass navigator; works standalone.
license: Apache-2.0
compatibility: Optional validator needs Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (Signal Lens role)
---

# Story to Needs

People rarely say "I need education_support and food_support". They say "I'm 16, I'm
failing math, there's not much food at home this week, and I can't go anywhere before
5". The point of this skill is to meet them there: work out what kinds of help apply,
so they never have to pick the right form or the right category first.

## Procedure

1. **Separate the needs.** Food, tutoring, housing and access are different searches,
   so don't collapse them into one label. Read `references/need-taxonomy.md` when two
   categories seem close.
2. **For each need**, record a neutral `statement`, a `category`, an `urgency` (today /
   this_week / ongoing / unknown), a `priority` from 1 to 5 based on time pressure and
   impact (not emotional tone), a `confidence` between 0 and 1, and 2–5 search
   `keywords`. `assets/need-taxonomy.json` lists starter keywords per category.
3. **Barriers and strengths**: only what is stated or strongly implied. Barriers include
   transportation, documents, cost, schedule, language, accessibility, digital access,
   childcare, contact anxiety and safety. Strengths are things like "comfortable with
   email", "has a library card" or "a trusted aunt can help".
4. **Preferences**: language, delivery mode (in person, online, phone, delivery),
   online-only, free-only, time windows and accessibility needs. Treat a requested mode
   as a hard preference, so record it only when the person actually asked for it.
5. **Clarify sparingly.** Ask at most two short questions, and only when the answer
   changes what you would search for. City or neighborhood is usually the only one
   worth asking. Mark everything else optional, and never make someone answer to get
   help.
6. **Minimize.** Use city or neighborhood rather than an address, and an age band
   (under_13 / 13_17 / 18_24 / 25_plus) rather than a birth date. Write a short neutral
   `safe_summary` without names, contacts, diagnoses or status details.
7. **Validate**: `python3 scripts/validate_need_map.py <profile-or-needs.json>`. If you
   can't run code, check the same rules by hand.

## Quality bar

A good map is complete enough to search with, short enough for the person to check at a
glance, and doesn't repeat sensitive details. Never diagnose, and never guess a
protected status (immigration, disability, health) the person didn't state.

`immediate` urgency, such as danger right now or a medical emergency, isn't a need to
map. Stop and direct the person to emergency services first (see `privacy-and-safety`).

## Output shape

```json
{
  "safe_summary": "…",
  "location_text": "Scarborough",
  "age_band": "13_17",
  "needs": [{"category": "food_support", "statement": "Groceries this week", "urgency": "this_week",
             "priority": 4, "confidence": 0.9, "keywords": ["groceries", "food bank"]}],
  "barriers": [{"barrier": "schedule", "statement": "Only free after 5 PM", "severity": 3}],
  "preferences": {"languages": ["English"], "delivery_modes": [], "online_only": false, "free_only": true},
  "strengths": [], "clarifying_questions": [], "missing_required_fields": []
}
```
