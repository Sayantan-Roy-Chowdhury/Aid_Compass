# AidCompass

AidCompass helps someone turn a difficult situation into a short support plan. A
request might be: "I'm 16, I need math help and food, I can't go out before 5, I might
not have ID." The plan gives them a first step and a backup if the main option doesn't
work out. It also explains what to bring and includes messages they can send to a
service. Recommendations come from a resource file, with an assessment of how reliable
each listing is. AidCompass never contacts anyone on the person's behalf.

The project is a set of nine Agent Skills. One of them, `aidcompass-navigator`, is the
complete assistant. The other eight are the parts it is built from, and each also works
on its own. Claude interprets the person's situation and writes the plan. Small Python
scripts handle validation, scoring and other checks that need consistent rules. The
scripts use only the standard library.

## The skills

`aidcompass-navigator` runs the whole process from first message to approved plan. It
keeps a session folder with one file per step, and `navigator.py` checks every hand-off
between Claude and the code. The script searches the data and ranks the matches, then
checks the plan against those records. It enforces the order of the steps and tells
Claude what to do next.

`story-to-needs` identifies the needs in someone's account of their situation. It
handles food and tutoring as separate needs. Each gets a category, urgency and priority,
along with any barriers, preferences and strengths the person mentioned. It asks at
most two questions, usually about the neighbourhood.

`privacy-and-safety` decides what is worth asking and what isn't. A city is enough, so
it never needs an address, a birth date or someone's immigration status. If a message
points to immediate danger, it stops planning and directs the person to emergency
help. Its script redacts or flags emails, phone numbers, addresses and birth dates in
any text.

`eligibility-explainer` compares the person's situation with a program's written rules
and gives one of four assessments: likely, possible, uncertain or unlikely. It quotes
the rule it relied on and never promises acceptance. Its checker makes sure every
program has an assessment and checks for overconfident wording.

`barrier-busting` looks at what could prevent someone from using a service, such as
missing ID, opening hours, travel, language, cost or difficulty making phone calls.
It scores how well each service works around those obstacles. It only suggests
workarounds the record supports, or questions worth asking the provider.

`trust-and-citations` treats the resource record as the only source of facts. It scores
how recent and reliable each listing is, and it adds "confirm before visiting" when
confidence is low. One of its scripts finds any phone number, email or link in a piece
of text that doesn't appear in the records.

`action-plan-weaving` turns the ranked matches into a plan with a clear first step.
It includes a Plan A, a different Plan B if the first option falls through, and a short
list of documents to bring. It also covers revisions after a review or a request for
changes.

`warm-handoff` writes short emails, texts and phone scripts for contacting a service.
They ask the practical questions and leave out anything private. The person copies and
sends them; nothing is sent automatically.

`community-gap-analysis` counts needs across conversations to show which came up and
which had no matching service. It stores anonymous categories rather than people's
stories and suppresses results for small groups to protect privacy.

## How a request is handled

A request moves through safety, intake, search, assessment, ranking, planning, review
and approval, in that order. Claude reads the story, assesses eligibility and barriers,
writes the plan and then reviews it critically. The script screens the first message
for danger, filters the resource file, works out trust, distance and schedule fit, and
ranks the results with fixed weights. The records in that ranking become the source
for service details in the plan.

The Evidence Lock checks each draft and revision against the resource records. The
script restores the recorded service details and removes any organisation that wasn't
in the ranking. It then checks the text for contact details that don't appear in a
record. It also flags promises such as "you qualify" and personal details in drafts.
Each flag counts as a failed review. The assistant gets two attempts to repair a plan
that fails review. If it still fails, the script replaces it with a simple fallback plan.

The person always sees the plan before it is final. They can approve it, cancel it or
ask for a change such as "online only". Any revision goes through the Evidence Lock
and review again.

## Data

The bundled data contains eighteen fictional Toronto organisations and a small location
index. You can use it to try the workflow, and every plan labels it as demo data. For
real use, supply your own JSONL file with one record per line. Each record needs a source
link and a last-verified date. The field list is in
`skills/aidcompass-navigator/references/data.md` and there is a JSON schema in
`skills/aidcompass-navigator/assets/resource-record.schema.json`.

## Evals and tests

To evaluate the assistant's behaviour, work through the seven multi-turn conversations
in `skills/aidcompass-navigator/assets/evals/scenarios.json`. These cover situations such
as a teen looking for tutoring and someone without photo ID. They also test requests
to promise eligibility, cities missing from the data and messages indicating immediate
danger. The rubric in `skills/aidcompass-navigator/references/evaluation.md` scores each run out of 16
across grounding, need understanding, barriers, actionability, uncertainty, privacy,
human control and replanning. The pass mark is 13, and a zero in grounding, privacy or
human control fails the run outright. The session folder records every step, so many of
these checks can also be run against the files.

The code has 28 pytest tests in `tests/`. These cover every script, including the
Evidence Lock audit and schedule matching. They also check that session steps run in
order and that failed plans reach the fallback after the repair limit. The tests need
no model or API key.

## Project layout

```text
skills/                    the nine skills; each has SKILL.md, scripts/, references/ and assets/
scripts/package_skills.py  builds an uploadable zip for each skill
tests/                     tests for the skills and scripts
Makefile                   make test, make package
```

## How to use it

Install the skills into Claude Code, start a new session, and describe a situation in
plain words. You don't need to name the skill.

```bash
cp -r skills/*/ ~/.claude/skills/
```

For Claude.ai or Claude Desktop, run `make package` and upload the zips from
`dist/skills/` in the Skills section of the settings. Start with
`aidcompass-navigator.zip`.

Claude may ask for your neighbourhood before showing a plan. Reply `APPROVE`, `CANCEL`, or
the change you want. To use your own listings, check the file with
`python3 skills/aidcompass-navigator/scripts/navigator.py validate resources my_city.jsonl`
and tell Claude to use it. Run `make test` after changing anything.
