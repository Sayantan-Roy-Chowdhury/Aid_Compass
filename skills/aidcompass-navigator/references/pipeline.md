# Pipeline reference

The full flow of the navigator, the reason for each step, and the exact rules the
script applies.

```mermaid
flowchart LR
  S([message]) --> G{safety}
  G -->|SAFETY| SR[safety response]
  G -->|CONTINUE| I[Signal Lens]
  I --> Q{route-intake}
  Q -->|CLARIFY ≤2 rounds| H1[ask user] --> I
  Q -->|SEARCH| R[search]
  R -->|NO_RESULTS| NR[no-results]
  R -->|FOUND| E[Eligibility Lens] & B[Barrier Breaker]
  E --> RK[rank: trust + access + weights]
  B --> RK
  RK --> PW[Plan Weaver] --> CG[ground: Evidence Lock] --> PC[Plan Critic] --> CR{route-critique}
  CR -->|REVISE| PR[Plan Repair] --> CG
  CR -->|FALLBACK| FB[fallback] --> HG
  CR -->|READY| HG[Human Navigator Gate]
  HG --> AR{route-approval}
  AR -->|REVISE| UR[Replanner] --> CG
  AR -->|CANCEL| CX[cancelled]
  AR -->|APPROVE| CP[log-gap] --> OUT[render]
```

## Routing table

| Step | Command / role | Routes | Why it exists |
|---|---|---|---|
| Boundary Guardian | `safety` | SAFETY, CONTINUE | Normal planning is the wrong response to immediate danger. The phrase list is deterministic so it can't be talked out of; your judgment adds recall on top. |
| Signal Lens | you | – | Turning a story into needs is semantic work. |
| Clarification router | `route-intake` (rounds counted in state.json) | CLARIFY, SEARCH | Ask only when location is missing or no need was found, at most 2 rounds. Every extra question costs a stressed person effort. |
| Resource Scout | `search` | FOUND, NO_RESULTS | Retrieval must be exact and reproducible. NO_RESULTS ends honestly instead of inventing a resource. |
| Eligibility Lens, Barrier Breaker | you | – | Reading rule text and practical fit takes judgment. These are independent, so run them in parallel if you can. |
| Trust Radar, Access Mapper, Matchmaker | `rank` (or `evidence` to inspect) | – | Freshness, distance and weights are arithmetic, so code does them. |
| Plan Weaver | you | – | Sequencing and writing take judgment. |
| Evidence Lock | `ground` | – | Prompts aren't a security boundary; this is. It restores the records, audits the prose and stamps the plan. It runs after every plan or revision. |
| Plan Critic | you | – | Adversarial review catches what the writer misses. |
| Quality route | `route-critique` | READY, REVISE, FALLBACK | READY needs verdict READY, a score of at least 0.80, no hallucination risks and no audit findings. FALLBACK triggers after two automatic repairs, so the loop can't run forever. A change requested by the person starts a new repair budget. |
| Fallback builder | `fallback` | – | A minimal, fully grounded plan beats an endless self-critique loop or a risky plan. |
| Human Navigator Gate | `render` shows it; `route-approval` parses the reply | APPROVE, CANCEL, REVISE | The person, not the system, decides. Approval is refused for a plan that hasn't passed review. |
| Community Pulse | `log-gap` | – | Aggregate demand and gap signal, with no story attached. |
| Final Renderer | `render` | – | The final text prints facts from records only, so nothing new can slip in at the end. |

## Session files

| File | Written by | Read by |
|---|---|---|
| `profile.json` | you | route-intake, search |
| `candidates.json` | search | you (eligibility, barriers), rank, no-results |
| `eligibility.json`, `barriers.json` | you | rank |
| `ranking.json` | rank | you (plan), ground, fallback. **Canonical; don't edit.** |
| `draft.json` | you | ground |
| `plan.json` | ground / fallback | you (critic), route-critique, render, log-gap |
| `critique.json` | you | route-critique, Plan Repair |
| `state.json` | every command | `next` and the order checks. It holds the phase, counters and plan fingerprints, never the person's message. |

Keep them for the whole conversation, because the approval loop needs `ranking.json`
again.

## Phases and order checks

`state.json` moves through these phases, and `next` reports the current one:

```
start → intake ⇄ clarify → search → assess → plan → critique ⇄ repair
                                                        ↓ (READY / fallback)
                                     replan ← approval → finalize → done
stopped_safety · stopped_no_results · stopped_cancelled
```

The script refuses steps taken out of order where skipping would be harmful:

- `render`, `route-critique` and `log-gap` refuse a plan without a valid lock stamp,
  for example one that was never grounded or was edited afterwards.
- `route-approval` refuses unless the current `plan.json` passed review (READY or
  fallback).
- `log-gap` refuses unless the current plan was approved.
- `render` adds the approval prompt while a plan is awaiting approval, and marks the
  session done once it's approved.
- `revision_count` is set by the script, so the repair limit can't be dodged by
  forgetting to increase it.

## Scoring formulas (implemented in the script)

**Search pre-score:** 0.48·category overlap + 0.17·keyword overlap + 0.15·location
(1.0 serves the area, 0.65 remote, 0.3 otherwise) + 0.10·cost (free 1.0, else 0.65) +
0.10·mode fit.

**Hard filters, in order:** no category overlap → drop · age band outside min/max → drop
· location given, not served and no remote mode → drop · requested `delivery_modes`
not offered → drop · `online_only` and not online → drop · `free_only` and cost not
free/unknown → drop. Service areas ending in `-wide` (e.g. "Toronto-wide") match any
location the locations index recognizes, but not an unrecognized city outside the data's region.

**Trust:** 0.5·freshness (≤30 d 1.0, ≤90 0.85, ≤180 0.65, ≤365 0.4, else 0.2) +
0.3·source (official 1.0, directory 0.8, demo 0.75, community 0.6) + 0.2·completeness
(source URL, any contact, modes, service areas). High ≥ 0.82, medium ≥ 0.58, otherwise
low. Verify-before-visiting is set when confidence isn't high or the record is more
than 90 days old.

**Access:** 0.4·distance (1 − max(0, km − 1)/radius; 0.7 when unknown) + 0.3·mode fit
(online_only → 1 or 0) + 0.15·language (1.0 match, 0.45 none) + 0.15·accessibility
(share of needs listed, 0.8 when none stated).

**Schedule:** when `preferred_times` contains a window the script understands ("after
5 PM", "before 3pm", "evenings", "mornings", "afternoons", "weekends", "weekday
evenings"), it checks the record's `hours` for an overlapping slot. Access then
becomes 0.85·access + 0.15·(1 if a slot matches, else 0). The matching slots go into
`why_match` and a miss goes into `watch_outs`. If the window can't be parsed or the
record lists no hours, access is unchanged and you get a "confirm hours" note instead.

**Rank:** 0.35·need + 0.20·eligibility (likely 1.0, possible 0.78, uncertain 0.52,
unlikely 0.12) + 0.17·barrier fit + 0.15·trust + 0.13·access. The top 5 are kept.
`unmet_needs` lists the requested categories that none of the top 5 cover.

## Evidence Lock rules (`ground`)

1. Collect every ID the plan mentions (selected, Plan A, Plan B, first step, drafts).
2. Drop IDs that aren't in `ranking.json`. If none remain, use the top 3 ranked.
3. Keep at most 5, and replace each with the exact canonical ranked record.
4. Plans A and B keep only allowed IDs (defaulting to the 1st and 2nd selected). If
   Plan B equals Plan A and another record exists, Plan B switches to it.
5. Steps that point at an unknown ID lose the pointer.
6. Drafts for unknown IDs are dropped, and at most 3 are kept.
7. `requested_needs`, `barrier_types`, `unmet_needs` and the demo notice are
   overwritten from the ranking.
8. **Prose audit.** Every sentence is checked: the headline, steps, purposes,
   backpack, notes, summary and drafts. Phone numbers, emails and URLs that aren't in
   a selected record are flagged. So are promises ("guaranteed", "you qualify",
   "entitled to"), street addresses and birth dates (in practice, the person's own
   details), and names of ranked resources the plan didn't select. Each finding
   blocks READY and is added to `required_changes`.
9. **Stamp.** The plan gets a `_lock` with fingerprints of itself and of the ranking.
   Any edit afterwards breaks it.

## Failure paths, designed first

Immediate safety, missing location, no results, critic rejection, repair exhaustion,
user cancellation, an analytics write failure and user-requested replanning each have
an explicit route. None of them ends in an invented resource or an infinite loop.
