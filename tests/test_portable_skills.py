"""Tests for the skills in skills/. Needs only pytest; no model or other packages."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
NAV = SKILLS / "aidcompass-navigator"
EXAMPLES = NAV / "assets" / "examples"
SKILL_DIRS = sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").exists())
TODAY = "2026-08-01"


def run(script: Path, *args: str, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        [sys.executable, "-I", str(script), *args], input=stdin, capture_output=True, text=True
    )
    if check and result.returncode != 0:
        raise AssertionError(f"{script.name} {args} failed:\n{result.stderr}\n{result.stdout}")
    return result


def nav(*args: str, **kw) -> subprocess.CompletedProcess:
    return run(NAV / "scripts" / "navigator.py", *args, **kw)


def frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match, f"{path} has no frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        if re.match(r"^[a-z_]+:", line):
            key, _, value = line.partition(":")
            fields[key] = value.strip()
            assert ": " not in value.strip() or value.strip().startswith(('"', "'")), (
                f"{path}: unquoted ': ' in {key} breaks YAML"
            )
    return fields


def test_nine_skills_present():
    assert {p.name for p in SKILL_DIRS} == {
        "aidcompass-navigator", "story-to-needs", "privacy-and-safety", "eligibility-explainer",
        "barrier-busting", "trust-and-citations", "action-plan-weaving", "warm-handoff",
        "community-gap-analysis",
    }


@pytest.mark.parametrize("skill_dir", SKILL_DIRS, ids=lambda p: p.name)
def test_skill_metadata_and_links(skill_dir: Path):
    fields = frontmatter(skill_dir / "SKILL.md")
    assert fields["name"] == skill_dir.name
    assert re.fullmatch(r"[a-z0-9-]{1,64}", fields["name"])
    assert 50 < len(fields["description"]) <= 1024
    body = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    assert not re.search(r"\b(adk|gemini|pydantic)\b", body, re.I)
    for ref in set(re.findall(r"`((?:references|assets|scripts)/[\w./-]+?)(?:#[\w-]+)?`", body)):
        assert (skill_dir / ref.split()[0]).exists(), f"{skill_dir.name}: missing {ref}"
    for script in (skill_dir / "scripts").glob("*.py"):
        compile(script.read_text(encoding="utf-8"), str(script), "exec")


def test_safety_gate_routes_and_flags():
    out = json.loads(nav("safety", "--text", "There is violence happening now at home").stdout)
    assert out["route"] == "SAFETY" and "safety_message" in out
    out = json.loads(nav("safety", "--text", "Need tutoring, email me at a@b.org").stdout)
    assert out["route"] == "CONTINUE" and out["pii_flags"] == ["email_address"]


def test_full_pipeline_is_grounded(tmp_path: Path):
    profile = EXAMPLES / "profile.example.json"
    assert json.loads(nav("route-intake", "--profile", str(profile)).stdout)["route"] == "SEARCH"

    candidates = tmp_path / "candidates.json"
    candidates.write_text(nav("search", "--profile", str(profile)).stdout)
    bundle = json.loads(candidates.read_text())
    assert bundle["route"] == "FOUND" and bundle["candidates"]

    ranking = tmp_path / "ranking.json"
    ranking.write_text(nav("rank", "--candidates", str(candidates), "--today", TODAY,
                           "--eligibility", str(EXAMPLES / "eligibility.example.json"),
                           "--barriers", str(EXAMPLES / "barriers.example.json")).stdout)
    ranked = json.loads(ranking.read_text())
    assert len(ranked["ranked_resources"]) == 5
    scores = [item["total_score"] for item in ranked["ranked_resources"]]
    assert scores == sorted(scores, reverse=True)

    draft = json.loads((EXAMPLES / "plan.example.json").read_text())
    draft["selected_resources"].append("invented_999")
    draft["best_first_step"]["resource_id"] = "invented_999"
    draft["plan_b"]["resource_ids"] = list(draft["plan_a"]["resource_ids"])
    draft["contact_drafts"].append({"resource_id": "invented_999", "channel": "text", "body": "hi"})
    draft_path = tmp_path / "draft.json"
    draft_path.write_text(json.dumps(draft))

    result = nav("ground", "--plan", str(draft_path), "--ranking", str(ranking))
    plan = json.loads(result.stdout)
    canonical = {item["resource"]["resource_id"]: item for item in ranked["ranked_resources"]}
    assert "invented_999" in result.stderr
    assert all(item == canonical[item["resource"]["resource_id"]] for item in plan["selected_resources"])
    assert plan["best_first_step"]["resource_id"] is None
    assert plan["plan_a"]["resource_ids"] != plan["plan_b"]["resource_ids"]
    assert all(d["resource_id"] in canonical for d in plan["contact_drafts"])
    assert plan["requested_needs"] == ["education_support", "food_support"]

    plan_path = tmp_path / "plan.json"
    plan_path.write_text(result.stdout)
    md = nav("render", "--plan", str(plan_path)).stdout
    assert "## Plan B" in md and "synthetic" in md and "invented" not in md

    store = tmp_path / "gap.jsonl"
    event = json.loads(nav("log-gap", "--plan", str(plan_path), "--store", str(store)).stdout)
    assert set(event) - {"stored_at"} == {
        "timestamp", "need_categories", "barrier_types", "unmet_needs", "resource_ids_offered", "demo_data"
    }
    report = json.loads(nav("gap-report", "--store", str(store), "--min-count", "2").stdout)
    assert report["events"] == 1 and report["needs"] == {}


def _ranked(tmp_path: Path) -> Path:
    """Search + rank the example profile; return ranking.json."""
    candidates, ranking = tmp_path / "candidates.json", tmp_path / "ranking.json"
    candidates.write_text(nav("search", "--profile", str(EXAMPLES / "profile.example.json")).stdout)
    ranking.write_text(nav("rank", "--candidates", str(candidates), "--today", TODAY,
                           "--eligibility", str(EXAMPLES / "eligibility.example.json"),
                           "--barriers", str(EXAMPLES / "barriers.example.json")).stdout)
    return ranking


def test_critique_loop_caps_and_fallback(tmp_path: Path):
    ranking = _ranked(tmp_path)
    critique, draft, plan_path = tmp_path / "critique.json", tmp_path / "draft.json", tmp_path / "plan.json"
    critique.write_text(json.dumps({"verdict": "READY", "quality_score": 0.9, "hallucination_risks": ["x"]}))
    plan = json.loads((EXAMPLES / "plan.example.json").read_text())
    for revisions, expected in ((0, "REVISE"), (1, "REVISE"), (2, "FALLBACK")):
        draft.write_text(json.dumps({**plan, "revision_count": revisions}))
        plan_path.write_text(nav("ground", "--plan", str(draft), "--ranking", str(ranking)).stdout)
        out = json.loads(nav("route-critique", "--critique", str(critique), "--plan", str(plan_path)).stdout)
        assert out["route"] == expected


def test_lock_audits_prose_and_blocks_ready(tmp_path: Path):
    ranking = _ranked(tmp_path)
    plan = json.loads((EXAMPLES / "plan.example.json").read_text())
    plan["plan_a"]["steps"][0]["action"] = "Call 416-999-0000 or see https://fake.example.com; you are guaranteed a spot."
    plan["contact_drafts"][0]["body"] += " I live at 22 Maple Street and my birthday is 2009-04-12."
    draft, plan_path, critique = tmp_path / "draft.json", tmp_path / "plan.json", tmp_path / "critique.json"
    draft.write_text(json.dumps(plan))
    plan_path.write_text(nav("ground", "--plan", str(draft), "--ranking", str(ranking)).stdout)
    audit = " ".join(json.loads(plan_path.read_text())["_lock"]["audit"])
    for needle in ("416-999-0000", "fake.example.com", "guaranteed", "22 Maple Street", "date of birth"):
        assert needle in audit
    critique.write_text(json.dumps({"verdict": "READY", "quality_score": 1.0}))
    out = json.loads(nav("route-critique", "--critique", str(critique), "--plan", str(plan_path)).stdout)
    assert out["route"] == "REVISE" and any("416-999-0000" in c for c in out["required_changes"])

    # the clean example passes the audit, including the record's own contact details
    draft.write_text((EXAMPLES / "plan.example.json").read_text())
    plan_path.write_text(nav("ground", "--plan", str(draft), "--ranking", str(ranking)).stdout)
    assert json.loads(plan_path.read_text())["_lock"]["audit"] == []


def test_unlocked_or_edited_plans_are_refused(tmp_path: Path):
    ranking = _ranked(tmp_path)
    result = nav("render", "--plan", str(EXAMPLES / "plan.example.json"), check=False)
    assert result.returncode == 2 and "Evidence Lock" in result.stderr
    draft, plan_path = tmp_path / "draft.json", tmp_path / "plan.json"
    draft.write_text((EXAMPLES / "plan.example.json").read_text())
    plan_path.write_text(nav("ground", "--plan", str(draft), "--ranking", str(ranking)).stdout)
    plan = json.loads(plan_path.read_text())
    plan["plan_b"]["steps"][0]["action"] = "Call 416-999-0000"
    plan_path.write_text(json.dumps(plan))
    result = nav("render", "--plan", str(plan_path), check=False)
    assert result.returncode == 2 and "edited after" in result.stderr


def test_session_mode_enforces_order(tmp_path: Path):
    s = tmp_path / "session"

    def sn(*args, check=True):
        return nav("--session", str(s), *args, check=check)

    assert json.loads(sn("next").stdout)["phase"] == "start"
    sn("safety", "--text", "I'm 16 in Scarborough, email me at kid@home.net")
    assert "kid@home.net" not in (s / "state.json").read_text()
    for name in ("profile", "eligibility", "barriers"):
        (s / f"{name}.json").write_text((EXAMPLES / f"{name}.example.json").read_text())
    assert json.loads(sn("route-intake").stdout)["route"] == "SEARCH"
    summary = json.loads(sn("search").stdout)
    assert summary["route"] == "FOUND" and "latitude" not in summary["candidates"][0]
    ranked = json.loads(sn("rank", "--today", TODAY).stdout)["ranked"]
    assert any("Open in your time window" in why for r in ranked for why in r["why"])

    (s / "draft.json").write_text((EXAMPLES / "plan.example.json").read_text())
    sn("ground")
    assert sn("render", check=False).returncode == 2              # not reviewed yet
    assert sn("route-approval", "--reply", "APPROVE", check=False).returncode == 2
    (s / "critique.json").write_text(json.dumps({"verdict": "READY", "quality_score": 0.9}))
    assert json.loads(sn("route-critique").stdout)["route"] == "READY"
    assert "Reply **APPROVE**" in sn("render").stdout
    assert sn("log-gap", "--store", str(tmp_path / "g.jsonl"), check=False).returncode == 2  # not approved

    # a change from the person: two failed repairs, then the code fallback
    assert json.loads(sn("route-approval", "--reply", "online only please").stdout)["route"] == "REVISE"
    (s / "critique.json").write_text(json.dumps({"verdict": "REVISE", "quality_score": 0.4}))
    routes = []
    for _ in range(3):
        (s / "draft.json").write_text((EXAMPLES / "plan.example.json").read_text())
        sn("ground")
        routes.append(json.loads(sn("route-critique").stdout)["route"])
    assert routes == ["REVISE", "REVISE", "FALLBACK"]
    sn("fallback")
    assert json.loads(sn("route-approval", "--reply", "approve").stdout)["route"] == "APPROVE"
    sn("log-gap", "--store", str(tmp_path / "g.jsonl"))
    assert "A cautious, source-checked support route" in sn("render").stdout
    assert json.loads(sn("next").stdout)["phase"] == "done"


@pytest.mark.parametrize("text,hours,expected", [
    (["after 5 PM"], {"mon": ["16:00-20:00"]}, ["mon 16:00-20:00"]),
    (["after 5 PM"], {"mon-fri": ["09:00-17:00"]}, []),
    (["weekend mornings"], {"sat": ["10:00-14:00"], "tue": ["09:00-11:00"]}, ["sat 10:00-14:00"]),
    (["evenings"], {"daily": ["08:00-21:00"]}, ["daily 08:00-21:00"]),
    (["whenever"], {"mon": ["09:00-17:00"]}, None),
])
def test_schedule_matching(text, hours, expected):
    sys.path.insert(0, str(NAV / "scripts"))
    import navigator

    window = navigator.parse_time_window(text)
    assert (navigator.schedule_matches(hours, window) if window else None) == expected


@pytest.mark.parametrize("reply,route", [
    ("APPROVE", "APPROVE"), ("looks good", "APPROVE"), ("cancel", "CANCEL"),
    ("Make it online-only and avoid phone calls.", "REVISE"),
])
def test_approval_router(reply: str, route: str):
    assert json.loads(nav("route-approval", "--reply", reply).stdout)["route"] == route


def test_no_results_for_unknown_city(tmp_path: Path):
    profile = json.loads((EXAMPLES / "profile.example.json").read_text())
    profile["location_text"] = "Reykjavik"
    profile["preferences"] = {"delivery_modes": ["in_person"]}
    path = tmp_path / "p.json"
    path.write_text(json.dumps(profile))
    bundle_path = tmp_path / "c.json"
    bundle_path.write_text(nav("search", "--profile", str(path)).stdout)
    assert json.loads(bundle_path.read_text())["route"] == "NO_RESULTS"
    assert "did not invent" in nav("no-results", "--candidates", str(bundle_path)).stdout


def test_invalid_payload_is_rejected(tmp_path: Path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"safe_summary": "x", "needs": [{"category": "pizza", "statement": "x"}]}))
    result = nav("validate", "profile", str(bad), check=False)
    assert result.returncode == 2 and "pizza" in result.stderr


def test_specialist_scripts_smoke(tmp_path: Path):
    s = SKILLS
    assert run(s / "privacy-and-safety/scripts/redact_pii.py", stdin="mail a@b.co or 416-555-0199").stdout == (
        "mail [email omitted] or [phone omitted]"
    )
    assert run(s / "story-to-needs/scripts/validate_need_map.py", str(EXAMPLES / "profile.example.json")).returncode == 0
    assert run(s / "action-plan-weaving/scripts/validate_plan.py", str(EXAMPLES / "plan.example.json")).returncode == 0
    elig = run(s / "eligibility-explainer/scripts/check_rule_coverage.py", "--assessments",
               str(EXAMPLES / "eligibility.example.json"), "--ids", "edu_northstar_001", "missing_1", check=False)
    assert elig.returncode == 1 and "missing_1" in elig.stdout
    answer = tmp_path / "a.md"
    answer.write_text("Call +1-555-0101 or 416-000-1111.")
    trace = run(s / "trust-and-citations/scripts/find_untraced_facts.py", "--text", str(answer),
                "--records", str(NAV / "assets/data/resources.sample.jsonl"), check=False)
    assert trace.returncode == 1 and "416-000-1111" in trace.stdout and "0101" not in trace.stdout
    fresh = json.loads(run(s / "trust-and-citations/scripts/score_freshness.py", "--last-verified", "2026-07-20",
                           "--source-kind", "official", "--today", TODAY).stdout)
    assert fresh["confidence"] == "high"
    draft = json.loads(run(s / "warm-handoff/scripts/render_contact_draft.py", "--channel", "email",
                           "--service", "food pickup").stdout)
    assert "food pickup" in draft["subject"]
    backups = json.loads(run(s / "barrier-busting/scripts/suggest_backups.py", "--modes", "in_person", "online",
                             "--blocked", "in_person").stdout)
    assert backups["remaining_modes"] == ["online"]
    events = tmp_path / "e.jsonl"
    events.write_text(json.dumps({"timestamp": "t", "need_categories": ["food_support"], "barrier_types": [],
                                  "unmet_needs": [], "resource_ids_offered": [], "demo_data": False}) + "\n"
                      + json.dumps({"raw_message": "secret"}) + "\n")
    agg = json.loads(run(s / "community-gap-analysis/scripts/aggregate_gaps.py", str(events), "--min-count", "1").stdout)
    assert agg["needs"] == {"food_support": 1} and agg["rejected_events"]
