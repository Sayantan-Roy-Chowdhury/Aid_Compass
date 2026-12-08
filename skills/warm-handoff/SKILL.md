---
name: warm-handoff
description: Drafts short, respectful, copy-ready emails, text messages and phone scripts that help a person contact a service, program or organization themselves, asking the practical questions (is there space, what to bring, alternatives to ID, evening or online options) without oversharing personal details. Use it whenever someone is nervous about calling, wants help wording a first message to a food bank, tutoring program, clinic, shelter or settlement agency, or a support plan needs outreach drafts. Drafts are never sent automatically. Part of the AidCompass navigator; works standalone.
license: Apache-2.0
compatibility: Optional renderer needs Python 3.9+ (standard library only).
metadata:
  origin: AidCompass (outreach drafting)
---

# Warm Handoff

For many people the hardest step isn't finding the service, it's the first message.
A good draft makes that step feel small: short, polite, easy to edit, and free of
anything they'd regret sharing.

## Procedure

1. **Only draft for a chosen service** whose contact channel is actually listed. Never
   invent an email address or phone number.
2. **Match the channel to the person.** Use their preferred channel. When calls are a
   barrier, offer email or text, and if a call is unavoidable, a 2–3 line phone script.
3. **Say what they want**: the service name and one or two practical questions.
   `references/contact-tone.md` has good questions, for example:
   - Are you accepting new participants?
   - Is this available online or after 5 PM?
   - What should I bring, if anything?
   - Are there alternatives if I don't have a listed document?
4. **Share only broad facts** needed to ask: an age band if the program is age-limited,
   a neighborhood if it's area-limited. Leave out diagnoses, legal status, exact
   addresses and family details.
5. **Don't claim eligibility or demand an outcome.** Ask; don't assert.
6. **Never send.** Present the draft for the person to copy, edit and send themselves.

Templates are in `assets/message-templates.json`. To render one:

```
python3 scripts/render_contact_draft.py --channel email --service "evening math tutoring" \
  --question "Is there space on Monday or Wednesday this week?"
```

## Shape

```json
{"resource_id": "edu_northstar_001", "channel": "email",
 "subject": "Question about evening math tutoring",
 "body": "Hello, I am interested in your free evening math tutoring. Is there space this week, and is there anything I should bring? Thank you."}
```

A good draft is under about 60 words and reads like a polite person wrote it, not a
form.
