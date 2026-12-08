# Running without code execution

Some hosts (a plain chat surface, or a sandbox without Python) can load the skill but
can't run `scripts/navigator.py`. The workflow still works, but you become responsible
for the deterministic steps. Do them **explicitly and visibly**, because the scripts'
value comes from being mechanical and checkable.

## What changes

| Script step | Do this instead |
|---|---|
| `safety` | Scan for immediate danger yourself; if in doubt, take the SAFETY path. Note any email or phone number the user shared and don't repeat it. |
| `route-intake` | Ask only if location is missing (and online-only wasn't requested) or no need was identified. At most 2 questions, 2 rounds. |
| `search` | You need the resource records in context: the user pastes them, they're attached, or the host can read `assets/data/resources.sample.jsonl`. Apply the hard filters from `pipeline.md#scoring-formulas-implemented-in-the-script` in order, and write down which records survive and why. **If you have no records, say so. Don't fall back to organizations you remember.** |
| `rank` | Use the trust and rank formulas in `pipeline.md`. Rounded mental arithmetic is fine; show a small score table so the person can see the reasoning. |
| `ground` | Before showing a plan, check it against the records yourself. Every name, URL, phone number, email, hour, cost and document must be copied from a record. Plan B must use a different resource from Plan A, and there are at most 3 drafts. Reread every sentence for promises ("guaranteed", "you qualify") and for the person's own address, birth date or contact details. |
| `route-critique` | Critique once, repair at most twice, then fall back to the conservative shape: Plan A = the top record ("open the listed source and confirm availability"), Plan B = the second record, and no drafts. |
| `render` | Use the section order from `scripts/navigator.py::render_plan`: headline → best first step → best matches (with source URL and last-verified date) → Plan A → Plan B → document backpack → outreach → not yet covered → confidence and limits → demo notice. |
| `log-gap` | Skip it, or tell the person the anonymous category summary (needs, barriers, unmet) without storing anything. |
| `next` and the order checks | Keep your own checklist of which step you're on. Never ask for approval before the plan has passed review, and never present a plan you changed after checking it. |

## What doesn't change

Every boundary in SKILL.md still applies. Without the Evidence Lock, your own
discipline is the only thing between the person and an invented phone number, so be
stricter, not looser.
