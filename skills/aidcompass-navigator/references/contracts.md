# JSON contracts

Every file in the session folder follows one of these shapes. The script fills in
defaults for optional fields and rejects invalid enum values or ranges with a clear
message (exit code 2). To check any file:

```
python3 scripts/navigator.py validate <profile|eligibility|barriers|plan|critique|resource|resources> <file>
```

Fields marked `*` are required.

## Contents

- [profile](#profile): written by you (Signal Lens)
- [eligibility](#eligibility): written by you (Eligibility Lens)
- [barriers](#barriers): written by you (Barrier Breaker)
- [plan](#plan): written by you (Plan Weaver, Repair, Replanner), then grounded by the script
- [critique](#critique): written by you (Plan Critic)
- [Script outputs](#script-outputs): candidates.json, ranking.json, gap events
- [Enumerations](#enumerations)

## profile

```json
{
  "safe_summary": "Teen in Scarborough needs free math help and food support this week; evenings only.",  // *
  "location_text": "Scarborough",            // city or neighborhood; null if unknown
  "age_band": "13_17",                       // default "unknown"
  "needs": [
    {
      "category": "education_support",       // *  taxonomy value
      "statement": "Free math tutoring",     // *
      "urgency": "this_week",                // default "unknown"
      "priority": 3,                          // 1-5, default 3
      "confidence": 0.9,                      // 0-1, default 0.7
      "keywords": ["math", "tutoring"]
    }
  ],
  "barriers": [
    { "barrier": "schedule", "statement": "Only available after 5 PM", "severity": 3 }   // barrier*, statement*
  ],
  "preferences": {
    "languages": ["English"],                // default ["English"]
    "delivery_modes": [],                    // HARD FILTER when non-empty
    "free_only": true,                       // HARD FILTER: drops low_cost/paid records
    "online_only": false,                    // HARD FILTER
    "preferred_times": ["after 5 PM"],
    "accessibility_needs": [],              // substring-matched against record accessibility
    "travel_radius_km": 10                   // 0.5-100
  },
  "strengths": ["Comfortable with email"],
  "missing_required_fields": [],             // put "location" here to trigger clarification
  "clarifying_questions": [],                // at most 2 are used
  "privacy_notes": ["User shared a phone number; it was not stored."],
  "clarification_round": 0
}
```

## eligibility

One entry per candidate `resource_id`, with none missing.

```json
{
  "assessments": [
    {
      "resource_id": "edu_northstar_001",                  // *
      "label": "likely",                                   // *  likely|possible|uncertain|unlikely
      "reasons": ["Record: open to ages 13-18 in Toronto; profile is 13-17 in Scarborough."],
      "missing_information": [],
      "disclaimer": "The organization makes the final eligibility decision."
    }
  ],
  "global_notes": []
}
```

## barriers

One entry per candidate `resource_id`, with none missing.

```json
{
  "matches": [
    {
      "resource_id": "edu_northstar_001",                  // *
      "fit_score": 0.85,                                   // *  0-1
      "barriers_addressed": ["Evening hours until 8 PM (schedule)", "Online option (travel)"],
      "remaining_barriers": ["Student information requested if available"],
      "practical_workarounds": ["Use the email draft instead of calling."]
    }
  ],
  "global_barriers": [],
  "user_strengths_to_use": []
}
```

## plan

Write `selected_resources` as a list of `resource_id` strings. The Evidence Lock
(`ground`) replaces them with the full canonical ranked records. Full objects are
also accepted, but only their IDs are used.

```json
{
  "headline": "Free evening math help and food support this week",   // *
  "best_first_step": {                                                // *
    "order": 1, "action": "Email Northstar Youth Learning Hub …", "reason": "…",
    "resource_id": "edu_northstar_001", "timing": "Today"
  },
  "selected_resources": ["edu_northstar_001", "food_eastview_003", "study_online_018"],
  "plan_a": {                                                         // *
    "title": "…", "purpose": "…", "resource_ids": ["edu_northstar_001", "food_eastview_003"],
    "steps": [ { "order": 1, "action": "…", "reason": "…", "resource_id": "…", "timing": "…" } ],
    "use_when": "…"
  },
  "plan_b": { "…same shape, different route…": "" },                 // *
  "document_backpack": ["Student card, if available"],
  "contact_drafts": [                                                 // max 3 after grounding
    { "resource_id": "edu_northstar_001", "channel": "email",         // email|text|phone_script
      "subject": "Question about evening math tutoring", "body": "Hello, …" }
  ],
  "confidence_notes": ["…"],
  "shareable_summary": "…",                                          // *
  "revision_count": 0,                                               // set by the script in session mode
  "requested_needs": [], "barrier_types": [], "unmet_needs": [],     // the lock overwrites these
  "demo_data_notice": ""                                             // the lock overwrites this
}
```

A complete example is in `assets/examples/plan.example.json`.

After `ground` or `fallback`, `plan.json` also has a `_lock` object:
`{source, ranking, plan, audit}`. `source` is ground or fallback, `ranking` and `plan`
are fingerprints, and `audit` lists the findings. Don't edit `plan.json` by hand. To
change a plan, copy it to `draft.json`, edit that, and ground it again; the old lock is
replaced.

## critique

```json
{
  "verdict": "REVISE",                // *  READY|REVISE
  "quality_score": 0.72,              // *  0-1; READY needs >= 0.80
  "issues": ["Plan B uses the same resource as Plan A."],
  "required_changes": ["Move study_online_018 into Plan B as the online fallback."],
  "hallucination_risks": []           // any entry forces REVISE
}
```

## Script outputs

**candidates.json** (`search`): `{profile, candidates: [{resource, base_match_score,
match_reasons, hard_filter_notes}], search_trace, normalized_location, origin_latitude,
origin_longitude, demo_data, route: FOUND|NO_RESULTS}`

**ranking.json** (`rank`): `{profile, ranked_resources: [{resource, total_score,
score_breakdown: {need_match, eligibility, barrier_fit, trust, access}, why_match,
watch_outs, eligibility_label, confidence_label, practical_workarounds}], unmet_needs,
ranking_trace, demo_data}`. This is the canonical evidence; don't edit it by hand.

**gap event** (`log-gap`): `{timestamp, need_categories, barrier_types, unmet_needs,
resource_ids_offered, demo_data}`. It contains no free text.

## Enumerations

- **need category:** food_support, education_support, youth_programs,
  employment_support, health_wellness, housing_navigation, legal_information,
  newcomer_support, transportation_support, digital_access, family_support,
  disability_support, other
- **urgency:** immediate, today, this_week, ongoing, unknown
- **age_band:** under_13, 13_17, 18_24, 25_plus, unknown
- **barrier:** transportation, documents, cost, schedule, language, accessibility,
  digital_access, childcare, contact_anxiety, safety, other
- **delivery mode:** in_person, online, phone, delivery
- **eligibility label:** likely, possible, uncertain, unlikely
- **contact channel:** email, text, phone_script
- **record source_kind:** official, directory, community, demo
- **record cost:** free, low_cost, paid, unknown
