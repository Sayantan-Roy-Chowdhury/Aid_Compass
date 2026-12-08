---
name: action-plan-weaving
description: Turns a ranked list of matching services or resources into a low-overwhelm action plan with one best first step, a Plan A, a genuinely different Plan B with a clear "use when" trigger, a short document checklist ("document backpack"), confidence notes and a summary the person can share with a helper. Use it whenever someone needs a concrete next-steps plan for getting help (food, school, housing, jobs, benefits navigation…) rather than a list of links, when a referral list feels overwhelming, or when a plan must be revised after feedback like "online only" or "no phone calls". Part of the AidCompass navigator; works standalone.
license: Apache-2.0
compatibility: Optional validator needs Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (Plan Weaver, Plan Repair and Human-Feedback Replanner roles)
---

# Action Plan Weaving

A directory dump of twelve links hands all the work back to the person who is already
overloaded. A good plan makes the next move obvious and the fallback ready **before**
it's needed.

## Procedure

1. **Lead with the highest-priority need** and the lowest-friction credible action.
2. **Best first step**: exactly one action that can start next (today or this week),
   with the reason, the resource and the timing. "Email Northstar to ask about Monday
   evening space" is a first step; "Explore tutoring options" is not.
3. **Plan A**: the strongest match, or two complementary ones (tutoring plus food), as
   short ordered steps.
4. **Plan B** must differ in **resource, delivery mode, timing or pathway**, and come
   with a concrete trigger: "use this if Northstar is full or you can't get there
   before 8 PM". A Plan B that repeats Plan A is no backup at all.
5. **Keep it short**: usually 2–5 resources in total, a few steps each, at most 3
   outreach drafts.
6. **Document backpack**: one combined checklist. Write "if available" unless the
   record makes a document mandatory, so the person isn't scared off by documents that
   are only suggested.
7. **Preserve the facts.** Copy names, contacts, hours and sources from the records
   exactly. Don't add any that aren't there.
8. **Confidence notes**: say what to confirm (hours, capacity, eligibility) and any
   need that nothing covers yet. Be honest about the gap rather than stretching an
   unrelated resource.
9. **Shareable summary**: one neutral paragraph a trusted helper could read, with no
   sensitive details.

`references/plan-pattern.md` has the full shape and `assets/plan-template.json` the
required fields and limits. Check a JSON plan with
`python3 scripts/validate_plan.py plan.json`.

## Revising a plan

- **After a review**, change only what the reviewer asked for. Keep valid resources and
  steps. Increase `revision_count` by one. Cap automatic repairs at two; after that,
  fall back to a minimal plan (Plan A = top resource, "open the listed source and
  confirm availability"; Plan B = the next resource) instead of looping.
- **After the person's feedback** ("online only", "evenings", "no calls", "simpler"),
  apply it using the resources you already have. If none of them can honor it, say so
  and search again. Never present a revised plan as final without the person's
  approval.
