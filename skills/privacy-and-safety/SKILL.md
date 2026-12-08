---
name: privacy-and-safety
description: Data-minimization and safety boundary for helping people find community, social or public services. Use it when deciding what personal details to ask for during intake, when a message might involve immediate danger, or when auditing a plan, referral, case note or outreach draft for oversharing (exact addresses, birth dates, IDs, immigration, medical or income details). It also redacts emails and phone numbers from text. Part of the AidCompass navigator; works standalone. It's not for software or application security reviews.
license: Apache-2.0
compatibility: Optional script needs Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (Boundary Guardian and audit roles)
---

# Privacy and Safety

People asking for help are often sharing their most sensitive circumstances. Every
detail you collect, repeat or put into a draft is a detail that can leak, be
screenshotted or be forwarded. Collect the least that still produces good matches.

## 1. Safety boundary (check first)

If a message indicates **immediate danger**, such as violence happening now, someone
not being safe right now, a medical emergency, or self-harm intent, stop normal planning.
Tell the person you are not an emergency service and point them to local emergency
services, or a trusted person nearby, now. Offer to help with resources once they are
safe. Don't attempt diagnosis or a detailed crisis conversation. Err toward the safety
path when unsure: a false alarm costs one message, but a miss can cost far more.

## 2. Data minimization (intake)

The test for every field is: **would this change which resources match?**
`references/data-minimization.md` lists what is usually useful and usually unnecessary,
and `assets/sensitive-fields.json` gives the machine-readable avoid list and the
acceptable generalizations.

- Neighborhood or city instead of an address. An age band instead of a birth date. A
  language preference instead of an immigration status.
- Never ask for a full legal name, school name, government ID numbers, banking details,
  passwords, or a detailed health or family history.
- When unsure, leave the field blank and show useful general matches first.

## 3. Plan and draft audit

1. Remove personal facts from outreach drafts unless the question can't be asked
   without them.
2. Never promise confidentiality beyond what the product actually provides.
3. Never contact, enroll or share information automatically; the person decides.
4. State professional limits for medical, legal, housing and immigration topics.
5. Run `python3 scripts/redact_pii.py --audit FILE` (or pipe text in) to catch emails,
   phone numbers, street addresses, dates of birth and ID-like numbers before anything
   is shown or stored. Use the script without `--audit` to get a redacted copy.
