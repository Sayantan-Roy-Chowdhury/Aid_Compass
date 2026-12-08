#!/usr/bin/env python3
"""AidCompass navigator engine: the deterministic half of the pipeline.

Standard-library only (Python 3.9+). Language judgment (intake, eligibility, barriers,
plan writing, critique) stays with the agent; this file owns everything that must be exact.

Session mode (recommended): pass `--session DIR` to every command, or set
AIDCOMPASS_SESSION. Commands then read and write standard file names in DIR, print short
summaries instead of whole files, track the pipeline phase in DIR/state.json, and refuse
out-of-order actions (rendering an unreviewed plan, approving an edited plan, logging an
unapproved one). `next` tells the agent what to do at any point.

    next            Session mode: what to do now, what to read, which files to write
    safety          Boundary Guardian: immediate-danger route + PII flags
    route-intake    Clarification router (max two rounds)
    search          Resource Scout over a curated JSONL store
    evidence        Trust Radar + Access Mapper (deterministic evidence branches)
    rank            Matchmaker: weighted, explainable ranking
    ground          Evidence Lock: restore canonical records, audit the prose, stamp the plan
    route-critique  READY / REVISE / FALLBACK; audit findings block READY; two-repair cap
    fallback        Conservative Fallback Builder
    route-approval  Human Navigator Gate reply parser: APPROVE / CANCEL / REVISE
    render          Markdown for a grounded plan (refuses an unlocked or edited plan)
    no-results      Grounded no-results message
    log-gap         Community Pulse: append an anonymous taxonomy-only event
    gap-report      Aggregate gap events with a minimum-count threshold
    validate        Check a JSON payload against its contract

Run `python navigator.py <command> --help` for arguments.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RESOURCES = SKILL_ROOT / "assets" / "data" / "resources.sample.jsonl"
DEFAULT_LOCATIONS = SKILL_ROOT / "assets" / "data" / "locations.json"
DEFAULT_GAP_STORE = Path(os.getenv("AIDCOMPASS_GAP_STORE", "aidcompass-data/gap_events.jsonl"))

# --------------------------------------------------------------------------------------
# Vocabularies (mirrors references/contracts.md)
# --------------------------------------------------------------------------------------

NEED_CATEGORIES = [
    "food_support", "education_support", "youth_programs", "employment_support",
    "health_wellness", "housing_navigation", "legal_information", "newcomer_support",
    "transportation_support", "digital_access", "family_support", "disability_support",
    "other",
]
URGENCIES = ["immediate", "today", "this_week", "ongoing", "unknown"]
AGE_BANDS = ["under_13", "13_17", "18_24", "25_plus", "unknown"]
BARRIER_TYPES = [
    "transportation", "documents", "cost", "schedule", "language", "accessibility",
    "digital_access", "childcare", "contact_anxiety", "safety", "other",
]
DELIVERY_MODES = ["in_person", "online", "phone", "delivery"]
ELIGIBILITY_LABELS = ["likely", "possible", "uncertain", "unlikely"]
CONTACT_CHANNELS = ["email", "text", "phone_script"]
SOURCE_KINDS = ["official", "directory", "community", "demo"]
COSTS = ["free", "low_cost", "paid", "unknown"]

ELIGIBILITY_SCORE = {"likely": 1.0, "possible": 0.78, "uncertain": 0.52, "unlikely": 0.12}
SOURCE_SCORE = {"official": 1.0, "directory": 0.8, "community": 0.6, "demo": 0.75}
RANK_WEIGHTS = {
    "need_match": 0.35, "eligibility": 0.20, "barrier_fit": 0.17, "trust": 0.15, "access": 0.13,
}

MAX_CLARIFICATION_ROUNDS = 2
MAX_AUTOMATIC_REVISIONS = 2
MAX_SELECTED_RESOURCES = 5
MAX_CONTACT_DRAFTS = 3
READY_THRESHOLD = 0.80
LOCK_KEY = "_lock"  # stamp written by `ground` / `fallback`; any later edit invalidates it

DEMO_NOTICE = "This plan uses synthetic demonstration resources, not verified real organizations."
LIVE_NOTICE = "Confirm current availability and requirements with each organization."

CATEGORY_EXPANSIONS: dict[str, set[str]] = {
    "food_support": {"food", "meal", "grocery", "pantry", "fridge"},
    "education_support": {"tutoring", "homework", "math", "study", "school"},
    "youth_programs": {"youth", "after school", "mentor", "recreation", "drop in"},
    "employment_support": {"job", "resume", "interview", "employment", "career"},
    "health_wellness": {"wellness", "counselling", "clinic", "health", "support"},
    "housing_navigation": {"housing", "shelter", "tenant", "rent", "navigation"},
    "legal_information": {"legal", "rights", "information", "clinic"},
    "newcomer_support": {"newcomer", "settlement", "language", "orientation"},
    "transportation_support": {"transit", "transportation", "fare", "ride"},
    "digital_access": {"internet", "computer", "device", "wifi", "digital"},
    "family_support": {"family", "parent", "caregiver", "childcare"},
    "disability_support": {"accessibility", "disability", "accommodation"},
    "other": set(),
}

AGE_BAND_RANGES: dict[str, tuple[int | None, int | None]] = {
    "under_13": (0, 12),
    "13_17": (13, 17),
    "18_24": (18, 24),
    "25_plus": (25, None),
    "unknown": (None, None),
}

_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
URGENT_PHRASES = [
    "immediate danger", "medical emergency", "violence happening now",
    "someone is not safe right now", "call an ambulance", "need police now",
    "going to kill myself", "want to kill myself", "going to hurt myself",
    "took too many pills", "not safe at home right now", "he is hurting me", "she is hurting me",
]
SAFETY_MESSAGE = (
    "Your message may involve immediate danger. This navigator is not an emergency "
    "service. Please contact local emergency services or a trusted person nearby now. "
    "Once immediate safety is handled, I can help organize community-resource options."
)

APPROVE_WORDS = {"approve", "approved", "yes", "looks good", "go ahead", "ok", "okay"}
CANCEL_WORDS = {"cancel", "stop", "never mind", "nevermind"}


class ContractError(ValueError):
    """Raised when a payload does not satisfy its JSON contract."""


# --------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 6371.0088 * 2 * math.asin(math.sqrt(a))


def freshness_score(last_verified: date, today: date) -> tuple[float, int]:
    age_days = max(0, (today - last_verified).days)
    for limit, value in ((30, 1.0), (90, 0.85), (180, 0.65), (365, 0.4)):
        if age_days <= limit:
            return value, age_days
    return 0.2, age_days


def unique(values: list[Any]) -> list[Any]:
    return list(dict.fromkeys(value for value in values if value))


def tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def parse_date(value: Any) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def load_json(path: str | Path) -> Any:
    if str(path) == "-":
        return json.load(sys.stdin)
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(payload: Any) -> None:
    json.dump(payload, sys.stdout, indent=2, ensure_ascii=False, default=str)
    sys.stdout.write("\n")


def _require(obj: dict, key: str, where: str) -> Any:
    if key not in obj or obj[key] in (None, ""):
        raise ContractError(f"{where}: missing required field '{key}'")
    return obj[key]


def _enum(value: Any, allowed: list[str], where: str) -> str:
    if value not in allowed:
        raise ContractError(f"{where}: {value!r} is not one of {allowed}")
    return value


def _number(value: Any, where: str, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"{where}: expected a number, got {value!r}") from exc
    if not low <= number <= high:
        raise ContractError(f"{where}: {number} is outside {low}..{high}")
    return number


def _str_list(value: Any, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ContractError(f"{where}: expected a list")
    return [str(item) for item in value]


# --------------------------------------------------------------------------------------
# Contract normalizers: fill defaults and reject invalid values
# --------------------------------------------------------------------------------------


def normalize_profile(raw: dict) -> dict:
    where = "profile"
    if not isinstance(raw, dict):
        raise ContractError("profile: expected an object")
    needs = []
    for index, need in enumerate(raw.get("needs") or []):
        loc = f"{where}.needs[{index}]"
        needs.append(
            {
                "category": _enum(_require(need, "category", loc), NEED_CATEGORIES, loc + ".category"),
                "statement": str(_require(need, "statement", loc)),
                "urgency": _enum(need.get("urgency", "unknown"), URGENCIES, loc + ".urgency"),
                "priority": int(_number(need.get("priority", 3), loc + ".priority", 1, 5)),
                "confidence": _number(need.get("confidence", 0.7), loc + ".confidence", 0, 1),
                "keywords": _str_list(need.get("keywords"), loc + ".keywords"),
            }
        )
    barriers = []
    for index, barrier in enumerate(raw.get("barriers") or []):
        loc = f"{where}.barriers[{index}]"
        barriers.append(
            {
                "barrier": _enum(_require(barrier, "barrier", loc), BARRIER_TYPES, loc + ".barrier"),
                "statement": str(_require(barrier, "statement", loc)),
                "severity": int(_number(barrier.get("severity", 3), loc + ".severity", 1, 5)),
            }
        )
    prefs_raw = raw.get("preferences") or {}
    modes = _str_list(prefs_raw.get("delivery_modes"), where + ".preferences.delivery_modes")
    for mode in modes:
        _enum(mode, DELIVERY_MODES, where + ".preferences.delivery_modes")
    preferences = {
        "languages": _str_list(prefs_raw.get("languages", ["English"]), where + ".preferences.languages"),
        "delivery_modes": modes,
        "free_only": bool(prefs_raw.get("free_only", True)),
        "online_only": bool(prefs_raw.get("online_only", False)),
        "preferred_times": _str_list(prefs_raw.get("preferred_times"), where + ".preferences.preferred_times"),
        "accessibility_needs": _str_list(
            prefs_raw.get("accessibility_needs"), where + ".preferences.accessibility_needs"
        ),
        "travel_radius_km": _number(
            prefs_raw.get("travel_radius_km", 10.0), where + ".preferences.travel_radius_km", 0.5, 100
        ),
    }
    return {
        "safe_summary": str(_require(raw, "safe_summary", where)),
        "location_text": raw.get("location_text") or None,
        "age_band": _enum(raw.get("age_band", "unknown"), AGE_BANDS, where + ".age_band"),
        "needs": needs,
        "barriers": barriers,
        "preferences": preferences,
        "strengths": _str_list(raw.get("strengths"), where + ".strengths"),
        "missing_required_fields": _str_list(raw.get("missing_required_fields"), where + ".missing_required_fields"),
        "clarifying_questions": _str_list(raw.get("clarifying_questions"), where + ".clarifying_questions"),
        "privacy_notes": _str_list(raw.get("privacy_notes"), where + ".privacy_notes"),
        "clarification_round": int(raw.get("clarification_round", 0)),
    }


def normalize_resource(raw: dict, where: str = "resource") -> dict:
    for key in ("resource_id", "name", "description", "categories", "delivery_modes", "source_url", "last_verified"):
        _require(raw, key, where)
    for category in raw["categories"]:
        _enum(category, NEED_CATEGORIES, where + ".categories")
    for mode in raw["delivery_modes"]:
        _enum(mode, DELIVERY_MODES, where + ".delivery_modes")
    contact = raw.get("contact") or {}
    return {
        "resource_id": str(raw["resource_id"]),
        "name": str(raw["name"]),
        "description": str(raw["description"]),
        "categories": list(raw["categories"]),
        "keywords": _str_list(raw.get("keywords"), where + ".keywords"),
        "service_areas": _str_list(raw.get("service_areas"), where + ".service_areas"),
        "address": raw.get("address"),
        "latitude": raw.get("latitude"),
        "longitude": raw.get("longitude"),
        "delivery_modes": list(raw["delivery_modes"]),
        "cost": _enum(raw.get("cost", "unknown"), COSTS, where + ".cost"),
        "min_age": raw.get("min_age"),
        "max_age": raw.get("max_age"),
        "eligibility_rules": _str_list(raw.get("eligibility_rules"), where + ".eligibility_rules"),
        "documents_required": _str_list(raw.get("documents_required"), where + ".documents_required"),
        "languages": _str_list(raw.get("languages", ["English"]), where + ".languages"),
        "accessibility": _str_list(raw.get("accessibility"), where + ".accessibility"),
        "hours": raw.get("hours") or {},
        "contact": {
            "phone": contact.get("phone"),
            "email": contact.get("email"),
            "website": contact.get("website"),
        },
        "source_url": str(raw["source_url"]),
        "source_kind": _enum(raw.get("source_kind", "demo"), SOURCE_KINDS, where + ".source_kind"),
        "last_verified": parse_date(raw["last_verified"]).isoformat(),
        "capacity_status": raw.get("capacity_status", "unknown"),
        "is_demo": bool(raw.get("is_demo", True)),
    }


def normalize_eligibility(raw: dict, resource_ids: list[str] | None = None) -> dict:
    assessments = []
    for index, item in enumerate(raw.get("assessments") or []):
        loc = f"eligibility.assessments[{index}]"
        assessments.append(
            {
                "resource_id": str(_require(item, "resource_id", loc)),
                "label": _enum(_require(item, "label", loc), ELIGIBILITY_LABELS, loc + ".label"),
                "reasons": _str_list(item.get("reasons"), loc + ".reasons"),
                "missing_information": _str_list(item.get("missing_information"), loc + ".missing_information"),
                "disclaimer": item.get("disclaimer") or "The organization makes the final eligibility decision.",
            }
        )
    if resource_ids is not None:
        covered = {item["resource_id"] for item in assessments}
        missing = [rid for rid in resource_ids if rid not in covered]
        if missing:
            raise ContractError(f"eligibility: no assessment for {missing}")
    return {"assessments": assessments, "global_notes": _str_list(raw.get("global_notes"), "eligibility.global_notes")}


def normalize_barriers(raw: dict, resource_ids: list[str] | None = None) -> dict:
    matches = []
    for index, item in enumerate(raw.get("matches") or []):
        loc = f"barriers.matches[{index}]"
        matches.append(
            {
                "resource_id": str(_require(item, "resource_id", loc)),
                "fit_score": _number(_require(item, "fit_score", loc), loc + ".fit_score", 0, 1),
                "barriers_addressed": _str_list(item.get("barriers_addressed"), loc + ".barriers_addressed"),
                "remaining_barriers": _str_list(item.get("remaining_barriers"), loc + ".remaining_barriers"),
                "practical_workarounds": _str_list(item.get("practical_workarounds"), loc + ".practical_workarounds"),
            }
        )
    if resource_ids is not None:
        covered = {item["resource_id"] for item in matches}
        missing = [rid for rid in resource_ids if rid not in covered]
        if missing:
            raise ContractError(f"barriers: no match entry for {missing}")
    return {
        "matches": matches,
        "global_barriers": _str_list(raw.get("global_barriers"), "barriers.global_barriers"),
        "user_strengths_to_use": _str_list(raw.get("user_strengths_to_use"), "barriers.user_strengths_to_use"),
    }


def _normalize_step(raw: dict, where: str) -> dict:
    order = int(_number(raw.get("order", 1), where + ".order", 1, 1000))
    return {
        "order": order,
        "action": str(_require(raw, "action", where)),
        "reason": str(_require(raw, "reason", where)),
        "resource_id": raw.get("resource_id") or None,
        "timing": str(raw.get("timing") or "Next"),
    }


def _normalize_option(raw: dict, where: str) -> dict:
    if not isinstance(raw, dict):
        raise ContractError(f"{where}: expected an object")
    return {
        "title": str(_require(raw, "title", where)),
        "purpose": str(_require(raw, "purpose", where)),
        "resource_ids": _str_list(raw.get("resource_ids"), where + ".resource_ids"),
        "steps": [_normalize_step(step, f"{where}.steps[{i}]") for i, step in enumerate(raw.get("steps") or [])],
        "use_when": str(_require(raw, "use_when", where)),
    }


def _selected_id(item: Any) -> str | None:
    """Accept a bare ID, a {resource_id}, or a full RankedResource object."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        if isinstance(item.get("resource"), dict):
            return item["resource"].get("resource_id")
        return item.get("resource_id")
    return None


def normalize_plan(raw: dict) -> dict:
    where = "plan"
    if not isinstance(raw, dict):
        raise ContractError("plan: expected an object")
    drafts = []
    for index, draft in enumerate(raw.get("contact_drafts") or []):
        loc = f"{where}.contact_drafts[{index}]"
        drafts.append(
            {
                "resource_id": str(_require(draft, "resource_id", loc)),
                "channel": _enum(_require(draft, "channel", loc), CONTACT_CHANNELS, loc + ".channel"),
                "subject": draft.get("subject"),
                "body": str(_require(draft, "body", loc)),
            }
        )
    selected = raw.get("selected_resources") or raw.get("selected_resource_ids") or []
    plan = {
        "headline": str(_require(raw, "headline", where)),
        "requested_needs": [_enum(n, NEED_CATEGORIES, where + ".requested_needs") for n in raw.get("requested_needs") or []],
        "barrier_types": [_enum(b, BARRIER_TYPES, where + ".barrier_types") for b in raw.get("barrier_types") or []],
        "best_first_step": _normalize_step(_require(raw, "best_first_step", where), where + ".best_first_step"),
        "selected_resources": selected,
        "plan_a": _normalize_option(_require(raw, "plan_a", where), where + ".plan_a"),
        "plan_b": _normalize_option(_require(raw, "plan_b", where), where + ".plan_b"),
        "document_backpack": _str_list(raw.get("document_backpack"), where + ".document_backpack"),
        "contact_drafts": drafts,
        "confidence_notes": _str_list(raw.get("confidence_notes"), where + ".confidence_notes"),
        "shareable_summary": str(_require(raw, "shareable_summary", where)),
        "unmet_needs": [_enum(n, NEED_CATEGORIES, where + ".unmet_needs") for n in raw.get("unmet_needs") or []],
        "revision_count": int(_number(raw.get("revision_count", 0), where + ".revision_count", 0, 20)),
        "demo_data_notice": str(raw.get("demo_data_notice") or DEMO_NOTICE),
    }
    if isinstance(raw.get(LOCK_KEY), dict):
        plan[LOCK_KEY] = raw[LOCK_KEY]
    return plan


def normalize_critique(raw: dict) -> dict:
    where = "critique"
    return {
        "verdict": _enum(_require(raw, "verdict", where), ["READY", "REVISE"], where + ".verdict"),
        "quality_score": _number(_require(raw, "quality_score", where), where + ".quality_score", 0, 1),
        "issues": _str_list(raw.get("issues"), where + ".issues"),
        "required_changes": _str_list(raw.get("required_changes"), where + ".required_changes"),
        "hallucination_risks": _str_list(raw.get("hallucination_risks"), where + ".hallucination_risks"),
    }


# --------------------------------------------------------------------------------------
# Phase A: boundary and intake
# --------------------------------------------------------------------------------------


def safety_gate(text: str) -> dict:
    message = " ".join(str(text).strip().split())[:6000] or "I need help finding community support."
    lower = message.lower()
    matched = [phrase for phrase in URGENT_PHRASES if phrase in lower]
    pii_flags = []
    if _EMAIL_RE.search(message):
        pii_flags.append("email_address")
    if _PHONE_RE.search(message):
        pii_flags.append("phone_number")
    route = "SAFETY" if matched else "CONTINUE"
    result = {"route": route, "message": message, "pii_flags": pii_flags, "matched_phrases": matched}
    if route == "SAFETY":
        result["safety_message"] = SAFETY_MESSAGE
    return result


def route_intake(profile: dict, rounds_used: int) -> dict:
    needs_location = "location" in {item.lower() for item in profile["missing_required_fields"]}
    should_clarify = (
        bool(profile["clarifying_questions"])
        and rounds_used < MAX_CLARIFICATION_ROUNDS
        and (needs_location or not profile["needs"])
    )
    if should_clarify:
        questions = profile["clarifying_questions"][:2]
        return {
            "route": "CLARIFY",
            "questions": questions,
            "message": "A small detail will improve the matches: " + " ".join(questions),
            "rounds_used": rounds_used + 1,
        }
    return {"route": "SEARCH", "rounds_used": rounds_used}


# --------------------------------------------------------------------------------------
# Phase B: retrieval and deterministic evidence branches
# --------------------------------------------------------------------------------------


def load_resources(path: Path) -> list[dict]:
    records = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                records.append(normalize_resource(json.loads(line), f"{path}:{line_number}"))
            except (ContractError, json.JSONDecodeError, ValueError) as exc:
                raise ContractError(f"Invalid resource at {path}:{line_number}: {exc}") from exc
    return records


def load_locations(path: Path | None) -> dict[str, dict]:
    if path is None or not Path(path).exists():
        return {}
    index: dict[str, dict] = {}
    for item in load_json(path):
        for alias in [item["name"], *item.get("aliases", [])]:
            index[alias.lower()] = item
    return index


def normalize_location(text: str | None, locations: dict[str, dict]) -> tuple[str | None, float | None, float | None]:
    if not text:
        return None, None, None
    lower = text.strip().lower()
    if lower in locations:
        item = locations[lower]
        return item["name"], item["latitude"], item["longitude"]
    for alias, item in locations.items():
        if alias in lower or lower in alias:
            return item["name"], item["latitude"], item["longitude"]
    return text.strip(), None, None


def _age_compatible(profile: dict, resource: dict) -> tuple[bool, str | None]:
    low, high = AGE_BAND_RANGES[profile["age_band"]]
    if low is None and high is None:
        return True, "Age was not supplied; confirm age requirements."
    if resource["max_age"] is not None and low is not None and low > resource["max_age"]:
        return False, "The stated age band is above this program's maximum age."
    if resource["min_age"] is not None and high is not None and high < resource["min_age"]:
        return False, "The stated age band is below this program's minimum age."
    return True, None


def search_resources(
    profile: dict, resources: list[dict], locations: dict[str, dict], max_candidates: int = 12
) -> dict:
    location, origin_lat, origin_lon = normalize_location(profile["location_text"], locations)
    need_categories = {need["category"] for need in profile["needs"]}
    query_terms: set[str] = set()
    for need in profile["needs"]:
        query_terms |= tokens(need["statement"])
        query_terms |= tokens(" ".join(need["keywords"]))
        query_terms |= tokens(" ".join(CATEGORY_EXPANSIONS.get(need["category"], set())))

    trace = [
        f"Need categories: {', '.join(sorted(need_categories)) or 'none'}",
        f"Expanded query terms: {', '.join(sorted(query_terms)) or 'none'}",
        f"Location filter: {location or 'online/unspecified'}",
    ]
    prefs = profile["preferences"]
    requested_modes = set(prefs["delivery_modes"])
    candidates = []
    for resource in resources:
        category_overlap = need_categories.intersection(resource["categories"])
        if need_categories and not category_overlap:
            continue
        compatible, age_note = _age_compatible(profile, resource)
        if not compatible:
            continue

        location_fit = False
        if location:
            loc_lower = location.lower()
            # "<Region>-wide" areas cover every location the locations index recognizes.
            # An unrecognized place (no coordinates) is outside the dataset's region, so a
            # region-wide record must not match it just because it is "wide".
            location_fit = any(
                loc_lower in area.lower()
                or area.lower() in loc_lower
                or ("-wide" in area.lower() and origin_lat is not None)
                for area in resource["service_areas"]
            )
        resource_modes = set(resource["delivery_modes"])
        any_remote_fit = bool({"online", "phone"} & resource_modes)
        requested_remote_fit = bool(requested_modes & {"online", "phone"} & resource_modes)
        remote_fit = requested_remote_fit if requested_modes else any_remote_fit
        if location and not location_fit and not remote_fit:
            continue
        if requested_modes and not requested_modes & resource_modes:
            continue
        if prefs["online_only"] and "online" not in resource_modes:
            continue
        if prefs["free_only"] and resource["cost"] not in {"free", "unknown"}:
            continue

        resource_terms = tokens(
            " ".join([resource["name"], resource["description"], *resource["keywords"], *resource["service_areas"]])
        )
        keyword_score = min(1.0, len(query_terms & resource_terms) / max(3, len(query_terms) or 1))
        category_score = len(category_overlap) / max(1, len(need_categories))
        location_score = 1.0 if location_fit else 0.65 if remote_fit else 0.3
        cost_score = 1.0 if resource["cost"] == "free" else 0.65
        if requested_modes:
            mode_score = len(requested_modes & resource_modes) / len(requested_modes)
        else:
            mode_score = 0.8 if resource["delivery_modes"] else 0.5
        score = clamp(
            0.48 * category_score + 0.17 * keyword_score + 0.15 * location_score
            + 0.10 * cost_score + 0.10 * mode_score
        )
        reasons = []
        if category_overlap:
            reasons.append("Matches " + ", ".join(sorted(category_overlap)))
        if location_fit:
            reasons.append(f"Serves {location}")
        elif remote_fit:
            reasons.append("Offers a requested remote access mode")
        if resource["cost"] == "free":
            reasons.append("Listed as free")
        if prefs["languages"] and set(prefs["languages"]) & set(resource["languages"]):
            reasons.append("Language match")
        candidates.append(
            {
                "resource": resource,
                "base_match_score": round(score, 4),
                "match_reasons": reasons,
                "hard_filter_notes": [age_note] if age_note else [],
            }
        )

    candidates.sort(key=lambda item: item["base_match_score"], reverse=True)
    selected = candidates[:max_candidates]
    trace.append(f"Selected {len(selected)} of {len(candidates)} matching records.")
    return {
        "profile": profile,
        "candidates": selected,
        "search_trace": trace,
        "normalized_location": location,
        "origin_latitude": origin_lat,
        "origin_longitude": origin_lon,
        "demo_data": any(resource["is_demo"] for resource in resources),
        "route": "FOUND" if selected else "NO_RESULTS",
    }


def trust_radar(bundle: dict, today: date) -> dict:
    assessments = []
    for candidate in bundle["candidates"]:
        resource = candidate["resource"]
        fresh, age_days = freshness_score(parse_date(resource["last_verified"]), today)
        contact = resource["contact"]
        fields = [
            resource["source_url"],
            contact.get("website") or contact.get("phone") or contact.get("email"),
            resource["delivery_modes"],
            resource["service_areas"],
        ]
        completeness = sum(bool(item) for item in fields) / len(fields)
        score = clamp(0.5 * fresh + 0.3 * SOURCE_SCORE[resource["source_kind"]] + 0.2 * completeness)
        confidence = "high" if score >= 0.82 else "medium" if score >= 0.58 else "low"
        assessments.append(
            {
                "resource_id": resource["resource_id"],
                "confidence": confidence,
                "score": round(score, 4),
                "reasons": [
                    f"Verified {age_days} days ago",
                    f"Source type: {resource['source_kind']}",
                    f"Contact/source completeness: {round(completeness * 100)}%",
                ],
                "verify_before_visiting": confidence != "high" or age_days > 90,
            }
        )
    return {"assessments": assessments}


def access_mapper(bundle: dict) -> dict:
    profile = bundle["profile"]
    prefs = profile["preferences"]
    requested_modes = set(prefs["delivery_modes"])
    origin_lat, origin_lon = bundle.get("origin_latitude"), bundle.get("origin_longitude")
    assessments = []
    for candidate in bundle["candidates"]:
        resource = candidate["resource"]
        distance = None
        distance_score = 0.7
        if None not in (origin_lat, origin_lon, resource["latitude"], resource["longitude"]):
            distance = haversine_km(origin_lat, origin_lon, resource["latitude"], resource["longitude"])
            radius = max(0.5, prefs["travel_radius_km"])
            distance_score = clamp(1.0 - max(0.0, distance - 1.0) / radius)

        modes = set(resource["delivery_modes"])
        if requested_modes:
            mode_score = len(requested_modes & modes) / len(requested_modes)
        else:
            mode_score = 0.9 if modes else 0.3
        if prefs["online_only"]:
            mode_score = 1.0 if "online" in modes else 0.0

        language_score = 0.7
        if prefs["languages"]:
            language_score = 1.0 if set(prefs["languages"]) & set(resource["languages"]) else 0.45

        accessibility_score = 0.8
        if prefs["accessibility_needs"]:
            listed = " ".join(resource["accessibility"]).lower()
            hits = sum(need.lower() in listed for need in prefs["accessibility_needs"])
            accessibility_score = hits / len(prefs["accessibility_needs"])

        score = clamp(0.4 * distance_score + 0.3 * mode_score + 0.15 * language_score + 0.15 * accessibility_score)

        # Schedule: compare the person's time window with the record's listed hours.
        schedule_match, schedule_notes = None, []
        if prefs["preferred_times"]:
            window = parse_time_window(prefs["preferred_times"])
            slots = schedule_matches(resource["hours"], window) if window else None
            if slots is None:
                schedule_notes.append("Confirm that listed hours match the preferred time window.")
            elif slots:
                schedule_match = True
                schedule_notes.append(f"Open in your time window ({window['label']}): {', '.join(slots[:3])}")
            else:
                schedule_match = False
                schedule_notes.append(f"No listed hours in your time window ({window['label']})")
            if schedule_match is not None:
                score = clamp(0.85 * score + 0.15 * (1.0 if schedule_match else 0.0))
        assessments.append(
            {
                "resource_id": resource["resource_id"],
                "score": round(score, 4),
                "distance_km": round(distance, 2) if distance is not None else None,
                "mode_fit": sorted(requested_modes & modes) if requested_modes else sorted(modes),
                "schedule_match": schedule_match,
                "schedule_notes": schedule_notes,
            }
        )
    return {"assessments": assessments}


# --------------------------------------------------------------------------------------
# Phase C: ranking (evidence lock source)
# --------------------------------------------------------------------------------------


def rank_resources(bundle: dict, eligibility: dict, barriers: dict, trust: dict, access: dict) -> dict:
    by_id = lambda items: {item["resource_id"]: item for item in items}  # noqa: E731
    elig, barr = by_id(eligibility["assessments"]), by_id(barriers["matches"])
    tru, acc = by_id(trust["assessments"]), by_id(access["assessments"])

    ranked = []
    for candidate in bundle["candidates"]:
        rid = candidate["resource"]["resource_id"]
        e_item, b_item, t_item, a_item = elig.get(rid), barr.get(rid), tru.get(rid), acc.get(rid)
        breakdown = {
            "need_match": candidate["base_match_score"],
            "eligibility": ELIGIBILITY_SCORE.get(e_item["label"] if e_item else "uncertain", 0.52),
            "barrier_fit": b_item["fit_score"] if b_item else 0.55,
            "trust": t_item["score"] if t_item else 0.45,
            "access": a_item["score"] if a_item else 0.55,
        }
        total = clamp(sum(RANK_WEIGHTS[key] * value for key, value in breakdown.items()))
        why = list(candidate["match_reasons"])
        watch = list(candidate["hard_filter_notes"])
        if e_item:
            why += e_item["reasons"][:2]
            watch += e_item["missing_information"]
        if b_item:
            why += b_item["barriers_addressed"][:2]
            watch += b_item["remaining_barriers"][:2]
        if a_item and a_item.get("schedule_match") is True:
            why = a_item["schedule_notes"][:1] + why
        elif a_item and a_item.get("schedule_match") is False:
            watch = a_item["schedule_notes"][:1] + watch
        if t_item and t_item["verify_before_visiting"]:
            watch.append("Confirm current hours and availability before visiting.")
        if a_item and a_item["distance_km"] is not None:
            why.append(f"About {a_item['distance_km']} km from the stated area")
        ranked.append(
            {
                "resource": candidate["resource"],
                "total_score": round(total, 4),
                "score_breakdown": {key: round(value, 4) for key, value in breakdown.items()},
                "why_match": unique(why),
                "watch_outs": unique(watch),
                "eligibility_label": e_item["label"] if e_item else "uncertain",
                "confidence_label": t_item["confidence"] if t_item else "low",
                "practical_workarounds": (b_item or {}).get("practical_workarounds", []),
            }
        )

    ranked.sort(key=lambda item: item["total_score"], reverse=True)
    selected = ranked[:MAX_SELECTED_RESOURCES]
    covered = {category for item in selected for category in item["resource"]["categories"]}
    requested = {need["category"] for need in bundle["profile"]["needs"]}
    trace = list(bundle.get("search_trace", []))
    trace.append("Ranking weights: need 35%, eligibility 20%, barrier 17%, trust 15%, access 13%.")
    trace.append(f"Returned {len(selected)} ranked resources.")
    return {
        "profile": bundle["profile"],
        "ranked_resources": selected,
        "unmet_needs": sorted(requested - covered),
        "ranking_trace": trace,
        "demo_data": bundle.get("demo_data", True),
    }


# --------------------------------------------------------------------------------------
# Phase D: Evidence Lock, critic routing, conservative fallback
# --------------------------------------------------------------------------------------


def _notice(ranking: dict) -> str:
    return DEMO_NOTICE if ranking.get("demo_data", True) else LIVE_NOTICE


def ground_plan(plan: dict, ranking: dict) -> tuple[dict, list[str]]:
    """Restore immutable resource facts after every agent-authored plan or revision."""
    canonical = {item["resource"]["resource_id"]: item for item in ranking["ranked_resources"]}
    if not canonical:
        raise ContractError("ranking has no ranked_resources; cannot ground a plan")
    notes: list[str] = []

    requested_ids = [_selected_id(item) for item in plan["selected_resources"]]
    requested_ids += plan["plan_a"]["resource_ids"] + plan["plan_b"]["resource_ids"]
    requested_ids += [plan["best_first_step"]["resource_id"] or ""]
    requested_ids += [draft["resource_id"] for draft in plan["contact_drafts"]]
    unknown = unique([rid for rid in requested_ids if rid and rid not in canonical])
    if unknown:
        notes.append(f"Removed unknown resource IDs: {unknown}")
    selected_ids = unique([rid for rid in requested_ids if rid in canonical])
    if not selected_ids:
        selected_ids = list(canonical)[:3]
        notes.append("Plan named no known resources; selected the top three ranked records.")
    if len(selected_ids) > MAX_SELECTED_RESOURCES:
        notes.append(f"Trimmed selected resources to {MAX_SELECTED_RESOURCES}.")
    selected_ids = selected_ids[:MAX_SELECTED_RESOURCES]
    allowed = set(selected_ids)

    def sanitize_step(step: dict) -> dict:
        if step["resource_id"] and step["resource_id"] not in allowed:
            notes.append(f"Step '{step['action'][:40]}' lost unknown resource_id {step['resource_id']}.")
            return {**step, "resource_id": None}
        return dict(step)

    def sanitize_option(option: dict, default_ids: list[str]) -> dict:
        ids = unique([rid for rid in option["resource_ids"] if rid in allowed]) or default_ids[:1]
        return {**option, "resource_ids": ids, "steps": [sanitize_step(s) for s in option["steps"]]}

    plan_a = sanitize_option(plan["plan_a"], selected_ids[:1])
    plan_b = sanitize_option(plan["plan_b"], selected_ids[1:2] or selected_ids[:1])
    if plan_b["resource_ids"] == plan_a["resource_ids"] and len(selected_ids) > 1:
        plan_b["resource_ids"] = selected_ids[1:2]
        notes.append("Plan B reused Plan A's resources; switched it to a separate record.")

    drafts = [draft for draft in plan["contact_drafts"] if draft["resource_id"] in allowed]
    if len(drafts) < len(plan["contact_drafts"]):
        notes.append("Dropped outreach drafts for unknown resources.")
    if len(drafts) > MAX_CONTACT_DRAFTS:
        notes.append(f"Trimmed outreach drafts to {MAX_CONTACT_DRAFTS}.")

    profile = ranking["profile"]
    grounded = {
        **plan,
        "requested_needs": unique([need["category"] for need in profile["needs"]]),
        "barrier_types": unique([barrier["barrier"] for barrier in profile["barriers"]]),
        "best_first_step": sanitize_step(plan["best_first_step"]),
        "selected_resources": [canonical[rid] for rid in selected_ids],
        "plan_a": plan_a,
        "plan_b": plan_b,
        "contact_drafts": drafts[:MAX_CONTACT_DRAFTS],
        "unmet_needs": list(ranking["unmet_needs"]),
        "demo_data_notice": _notice(ranking),
    }
    return grounded, notes


def route_critique(critique: dict, plan: dict, repairs_used: int | None = None) -> dict:
    """READY / REVISE / FALLBACK. Audit findings from the Evidence Lock always block READY,
    whatever the critic said, because they are facts the critic may have missed."""
    audit = (plan.get(LOCK_KEY) or {}).get("audit", [])
    ready = (
        critique["verdict"] == "READY"
        and critique["quality_score"] >= READY_THRESHOLD
        and not critique["hallucination_risks"]
        and not audit
    )
    used = plan["revision_count"] if repairs_used is None else repairs_used
    if ready:
        route = "READY"
    elif used >= MAX_AUTOMATIC_REVISIONS:
        route = "FALLBACK"
    else:
        route = "REVISE"
    return {
        "route": route,
        "repairs_used": used,
        "required_changes": critique["required_changes"] + [f"Fix: {finding}" for finding in audit],
        "hallucination_risks": critique["hallucination_risks"],
    }


def fallback_plan(ranking: dict, plan: dict | None = None) -> dict:
    canonical = {item["resource"]["resource_id"]: item for item in ranking["ranked_resources"]}
    previous_ids = [_selected_id(item) for item in (plan or {}).get("selected_resources", [])]
    selected = [canonical[rid] for rid in unique([rid for rid in previous_ids if rid in canonical])][:3]
    if not selected:
        selected = ranking["ranked_resources"][:3]
    if not selected:
        raise ContractError("Cannot build a fallback plan without ranked resources.")
    primary = selected[0]["resource"]
    alternate = selected[1]["resource"] if len(selected) > 1 else primary
    first = {
        "order": 1,
        "action": f"Open the listed source for {primary['name']} and confirm current availability.",
        "reason": "This uses the highest-ranked record while checking details that may change.",
        "resource_id": primary["resource_id"],
        "timing": "Next",
    }
    profile = ranking["profile"]
    return {
        "headline": "A cautious, source-checked support route",
        "requested_needs": unique([need["category"] for need in profile["needs"]]),
        "barrier_types": unique([barrier["barrier"] for barrier in profile["barriers"]]),
        "best_first_step": first,
        "selected_resources": selected,
        "plan_a": {
            "title": "Verified-source first route",
            "purpose": f"Start with {primary['name']}, the highest-ranked grounded match.",
            "resource_ids": [primary["resource_id"]],
            "steps": [
                first,
                {
                    "order": 2,
                    "action": "Ask what is required to begin and whether the listed access mode is available.",
                    "reason": "The organization controls intake, eligibility, and current capacity.",
                    "resource_id": primary["resource_id"],
                    "timing": "After checking the source",
                },
            ],
            "use_when": "Use this when the top resource is available and its current terms fit.",
        },
        "plan_b": {
            "title": "Independent backup route",
            "purpose": f"Use {alternate['name']} if the first option is unavailable or unsuitable.",
            "resource_ids": [alternate["resource_id"]],
            "steps": [
                {
                    "order": 1,
                    "action": f"Check the listed source for {alternate['name']}.",
                    "reason": "This is a separate grounded option from the ranked evidence.",
                    "resource_id": alternate["resource_id"],
                    "timing": "Backup",
                }
            ],
            "use_when": "Use this when Plan A is closed, full, inaccessible, or not a fit.",
        },
        "document_backpack": [
            "Only bring documents explicitly confirmed by the organization; ask about alternatives if needed."
        ],
        "contact_drafts": [],
        "confidence_notes": [
            "The automatic quality check did not approve the richer plan, so it was replaced with this conservative fallback.",
            "Eligibility, hours, and capacity must be confirmed with the organization.",
        ],
        "shareable_summary": (
            f"Start by checking {primary['name']}; use {alternate['name']} as a backup. "
            "Confirm current availability and requirements before sharing personal information."
        ),
        "unmet_needs": list(ranking["unmet_needs"]),
        "revision_count": (plan or {}).get("revision_count", MAX_AUTOMATIC_REVISIONS),
        "demo_data_notice": _notice(ranking),
    }


# --------------------------------------------------------------------------------------
# Phase E: human gate, analytics, rendering
# --------------------------------------------------------------------------------------


def route_approval(reply: str) -> dict:
    text = str(reply).strip()
    normalized = text.lower().rstrip(".!")
    if normalized in APPROVE_WORDS or normalized.startswith("approve"):
        return {"route": "APPROVE"}
    if normalized in CANCEL_WORDS or normalized.startswith("cancel"):
        return {"route": "CANCEL", "message": "No plan was finalized. Nothing was sent and no organization was contacted."}
    return {"route": "REVISE", "feedback": text}


def gap_event(plan: dict) -> dict:
    selected = plan["selected_resources"]
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "need_categories": sorted(set(plan["requested_needs"])),
        "barrier_types": sorted(set(plan["barrier_types"])),
        "unmet_needs": list(plan["unmet_needs"]),
        "resource_ids_offered": [_selected_id(item) for item in selected],
        "demo_data": all(isinstance(item, dict) and item.get("resource", {}).get("is_demo", True) for item in selected),
    }


def gap_report(store: Path, min_count: int) -> dict:
    needs, barriers, unmet = Counter(), Counter(), Counter()
    total = 0
    if store.exists():
        for line in store.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            total += 1
            needs.update(event.get("need_categories", []))
            barriers.update(event.get("barrier_types", []))
            unmet.update(event.get("unmet_needs", []))

    def filtered(counter: Counter) -> dict:
        return {key: value for key, value in counter.most_common() if value >= min_count}

    report = {"events": total, "min_count": min_count, "needs": filtered(needs),
              "barriers": filtered(barriers), "unmet": filtered(unmet)}
    if min_count > 1:
        report["note"] = f"Categories seen fewer than {min_count} times are suppressed to protect individuals."
    return report


def _resource_block(index: int, item: dict) -> str:
    resource = item["resource"]
    reasons = "; ".join(item["why_match"][:3]) or "Matches the requested support category"
    cautions = "; ".join(item["watch_outs"][:2])
    lines = [
        f"{index}. **{resource['name']}** — match {round(item['total_score'] * 100)}%",
        f"   - Why: {reasons}",
        f"   - Access: {', '.join(resource['delivery_modes'])}; cost: {resource['cost']}",
        f"   - Eligibility estimate: {item['eligibility_label']}; source confidence: {item['confidence_label']}",
    ]
    if cautions:
        lines.append(f"   - Check first: {cautions}")
    lines.append(f"   - Source: {resource['source_url']} (last verified {resource['last_verified']})")
    return "\n".join(lines)


def render_plan(plan: dict) -> str:
    names = {
        item["resource"]["resource_id"]: item["resource"]["name"]
        for item in plan["selected_resources"] if isinstance(item, dict) and "resource" in item
    }
    step = plan["best_first_step"]
    lines = [f"# {plan['headline']}", "", "## Best first step", f"**{step['action']}**", step["reason"], "",
             "## Best matches"]
    lines += [_resource_block(i, item) for i, item in enumerate(plan["selected_resources"], start=1)
              if isinstance(item, dict) and "resource" in item]
    for label, key in (("Plan A", "plan_a"), ("Plan B", "plan_b")):
        option = plan[key]
        lines += ["", f"## {label} — {option['title']}", option["purpose"], f"*Use when:* {option['use_when']}"]
        lines += [f"{s['order']}. {s['action']} — {s['reason']}" for s in option["steps"]]
    if plan["document_backpack"]:
        lines += ["", "## Document backpack"] + [f"- {item}" for item in plan["document_backpack"]]
    if plan["contact_drafts"]:
        lines += ["", "## Ready-to-copy outreach (nothing has been sent)"]
        for draft in plan["contact_drafts"]:
            channel = draft["channel"].replace("_", " ").title()
            lines.append(f"### {channel} — {names.get(draft['resource_id'], draft['resource_id'])}")
            if draft.get("subject"):
                lines.append(f"Subject: {draft['subject']}")
            lines.append(draft["body"])
    if plan["unmet_needs"]:
        lines += ["", "## Not yet covered",
                  "No grounded match was found for: " + ", ".join(plan["unmet_needs"]) + "."]
    if plan["confidence_notes"]:
        lines += ["", "## Confidence and limits"] + [f"- {note}" for note in plan["confidence_notes"]]
    lines += ["", f"> {plan['demo_data_notice']}"]
    return "\n".join(lines) + "\n"


def render_no_results(bundle: dict) -> str:
    categories = ", ".join(need["category"] for need in bundle["profile"]["needs"]) or "the request"
    return (
        f"I could not find a verified match in the current resource data for {categories}. "
        "Try a broader neighborhood, allow online options, or add verified local records to the "
        "resource file. I did not invent an organization to fill the gap.\n"
    )


# --------------------------------------------------------------------------------------
# Schedule matching (listed hours vs the person's time window)
# --------------------------------------------------------------------------------------

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_SLOT_RE = re.compile(r"(\d{1,2}):?(\d{2})?\s*-\s*(\d{1,2}):?(\d{2})?")
_CLOCK_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", re.I)


def _expand_days(key: str) -> set[str]:
    key = key.strip().lower()
    if key in {"daily", "everyday", "every day", "evenings", "mornings", "afternoons"}:
        return set(DAYS)
    if key in {"weekdays", "weekday"}:
        return set(DAYS[:5])
    if key in {"weekends", "weekend"}:
        return {"sat", "sun"}
    days: set[str] = set()
    for part in re.split(r"[,/ ]+", key):
        if "-" in part:
            start, _, end = part.partition("-")
            if start[:3] in DAYS and end[:3] in DAYS:
                i, j = DAYS.index(start[:3]), DAYS.index(end[:3])
                days.update(DAYS[i:j + 1] if i <= j else DAYS[i:] + DAYS[:j + 1])
        elif part[:3] in DAYS:
            days.add(part[:3])
    return days or set(DAYS)


def _clock(text: str) -> int | None:
    match = _CLOCK_RE.search(text)
    if not match:
        return None
    hour, minute, ampm = int(match.group(1)), int(match.group(2) or 0), (match.group(3) or "").lower()
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    return hour * 60 + minute if 0 <= hour <= 24 else None


def parse_time_window(texts: list[str]) -> dict | None:
    """Understand simple windows: 'after 5 PM', 'before 3pm', 'evenings', 'weekend mornings'."""
    text = " ".join(texts).lower()
    start, end, days = None, None, set(DAYS)
    if "weekend" in text:
        days = {"sat", "sun"}
    elif "weekday" in text:
        days = set(DAYS[:5])
    if (match := re.search(r"after\s+([\d:]+\s*(?:am|pm)?)", text)) and (value := _clock(match.group(1))) is not None:
        start, end = value, 24 * 60
    elif (match := re.search(r"before\s+([\d:]+\s*(?:am|pm)?)", text)) and (value := _clock(match.group(1))) is not None:
        start, end = 0, value
    elif "evening" in text or "night" in text:
        start, end = 17 * 60, 24 * 60
    elif "morning" in text:
        start, end = 0, 12 * 60
    elif "afternoon" in text:
        start, end = 12 * 60, 17 * 60
    elif days != set(DAYS):
        start, end = 0, 24 * 60
    if start is None:
        return None
    return {"start": start, "end": end, "days": sorted(days, key=DAYS.index), "label": " ".join(texts)}


def schedule_matches(hours: dict, window: dict) -> list[str] | None:
    """Listed slots that overlap the window; None when the record lists no usable hours."""
    if not hours:
        return None
    matches, parsed_any = [], False
    for key, slots in hours.items():
        days = _expand_days(key) & set(window["days"])
        for slot in slots:
            match = _SLOT_RE.search(str(slot))
            if not match:
                continue
            parsed_any = True
            open_min = int(match.group(1)) * 60 + int(match.group(2) or 0)
            close_min = int(match.group(3)) * 60 + int(match.group(4) or 0)
            if days and close_min > window["start"] and open_min < window["end"]:
                matches.append(f"{key} {slot}")
    return matches if parsed_any else None


# --------------------------------------------------------------------------------------
# Plan text audit + lock stamp (what makes the Evidence Lock cover prose, not just IDs)
# --------------------------------------------------------------------------------------

_URL_RE = re.compile(r"https?://[^\s)\]>\"']+", re.I)
_AUDIT_PHONE_RE = re.compile(r"(?:\+?\d{1,2}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b")
_OVERCLAIM_RE = re.compile(
    r"\b(guarantee[sd]?|definitely (?:eligible|qualify|accepted)|you (?:will |definitely )?qualify|"
    r"you(?: are|'re) eligible|entitled to|automatically accepted)\b", re.I)
_ADDRESS_RE = re.compile(
    r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|"
    r"Court|Ct|Crescent|Cres|Way|Place|Pl)\b")
_DOB_RE = re.compile(r"\b(?:born|dob|date of birth|birthday)\b[^.\n]{0,20}?\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}", re.I)


def _plan_texts(plan: dict) -> list[tuple[str, str]]:
    texts = [("headline", plan["headline"]), ("shareable_summary", plan["shareable_summary"])]
    step = plan["best_first_step"]
    texts += [("best_first_step", f"{step['action']} {step['reason']}")]
    for key in ("plan_a", "plan_b"):
        option = plan[key]
        texts.append((key, f"{option['title']} {option['purpose']} {option['use_when']}"))
        texts += [(f"{key}.steps[{i}]", f"{s['action']} {s['reason']}") for i, s in enumerate(option["steps"])]
    texts += [(f"document_backpack[{i}]", item) for i, item in enumerate(plan["document_backpack"])]
    texts += [(f"confidence_notes[{i}]", item) for i, item in enumerate(plan["confidence_notes"])]
    texts += [(f"contact_drafts[{i}]", f"{d.get('subject') or ''} {d['body']}") for i, d in enumerate(plan["contact_drafts"])]
    return texts


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)[-10:]


def audit_plan(plan: dict, ranking: dict) -> list[str]:
    """Deterministic checks on the plan's prose. Every finding blocks READY."""
    selected = [item for item in plan["selected_resources"] if isinstance(item, dict) and "resource" in item]
    source = json.dumps([item["resource"] for item in selected], ensure_ascii=False).lower()
    phones = {_digits(m.group(0)) for m in _AUDIT_PHONE_RE.finditer(source)}
    selected_ids = {item["resource"]["resource_id"] for item in selected}
    others = [item["resource"]["name"] for item in ranking["ranked_resources"]
              if item["resource"]["resource_id"] not in selected_ids]
    findings = []
    for where, text in _plan_texts(plan):
        for match in _URL_RE.finditer(text):
            url = match.group(0).rstrip(".,;:")
            if url.lower() not in source:
                findings.append(f"{where}: URL {url} is not in any selected record")
        for match in _EMAIL_RE.finditer(text):
            if match.group(0).lower() not in source:
                findings.append(f"{where}: email {match.group(0)} is not in any selected record")
        for match in _AUDIT_PHONE_RE.finditer(text):
            if _digits(match.group(0)) not in phones:
                findings.append(f"{where}: phone {match.group(0).strip()} is not in any selected record")
        for match in _OVERCLAIM_RE.finditer(text):
            findings.append(f"{where}: overclaiming wording '{match.group(0)}'; the organization decides")
        for match in _ADDRESS_RE.finditer(text):
            if match.group(0).lower() not in source:
                findings.append(f"{where}: street address '{match.group(0)}' looks like personal information")
        if _DOB_RE.search(text):
            findings.append(f"{where}: contains a date of birth")
        for name in others:
            if name.lower() in text.lower():
                findings.append(f"{where}: names {name}, which is not one of this plan's selected resources")
    return unique(findings)


def _digest(payload: Any) -> str:
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def plan_digest(plan: dict) -> str:
    return _digest({key: value for key, value in normalize_plan(plan).items() if key != LOCK_KEY})


def ranking_digest(ranking: dict) -> str:
    return _digest(ranking["ranked_resources"])


def stamp(plan: dict, ranking: dict, source: str, audit: list[str]) -> dict:
    plan = {key: value for key, value in normalize_plan(plan).items() if key != LOCK_KEY}
    plan[LOCK_KEY] = {"source": source, "ranking": ranking_digest(ranking),
                      "plan": plan_digest(plan), "audit": audit}
    return plan


def verify_lock(plan: dict, ranking: dict | None = None) -> dict:
    lock = plan.get(LOCK_KEY)
    if not isinstance(lock, dict):
        raise ContractError("plan has not been through the Evidence Lock; run `ground` (or `fallback`) first")
    if lock.get("plan") != plan_digest(plan):
        raise ContractError("plan was edited after the Evidence Lock; save edits as a draft and run `ground` again")
    if ranking is not None and lock.get("ranking") != ranking_digest(ranking):
        raise ContractError("plan was grounded against a different ranking; run `ground` again")
    return lock


# --------------------------------------------------------------------------------------
# Session mode: standard file names, state machine, `next`
# --------------------------------------------------------------------------------------

FILES = {
    "profile": "profile.json", "candidates": "candidates.json", "eligibility": "eligibility.json",
    "barriers": "barriers.json", "ranking": "ranking.json", "draft": "draft.json",
    "plan": "plan.json", "critique": "critique.json",
}
STATE_FILE = "state.json"
NEW_STATE = {"phase": "start", "clarification_rounds": 0, "repairs_used": 0, "revisions": 0,
             "reviewed_plan": None, "approved_plan": None, "pii_flags": [], "history": []}

NEXT_STEPS = {
    "start": ("Run the safety check on the person's first message.",
              'safety --text "<message>"', None, []),
    "intake": ("Write profile.json from the story (Signal Lens), then route it.",
               "route-intake", "references/roles.md#signal-lens", ["profile"]),
    "clarify": ("Ask the person the questions route-intake returned and wait. Merge the answer into "
                "profile.json, then run route-intake again.", "route-intake", None, ["profile"]),
    "search": ("Search the resource data.", "search", None, ["profile"]),
    "assess": ("Write eligibility.json and barriers.json with one entry per candidate (in parallel if you "
               "can), then rank.", "rank",
               "references/roles.md#eligibility-lens and references/roles.md#barrier-breaker",
               ["eligibility", "barriers"]),
    "plan": ("Write draft.json from ranking.json (Plan Weaver), naming resources by ID, then ground it.",
             "ground", "references/roles.md#plan-weaver", ["draft"]),
    "critique": ("Review plan.json as an adversarial critic and write critique.json. If you can, use a "
                 "fresh subagent so the writer isn't grading itself.",
                 "route-critique", "references/roles.md#plan-critic", ["critique"]),
    "repair": ("Copy plan.json to draft.json and apply only the required changes from route-critique, "
               "then ground it.", "ground", "references/roles.md#plan-repair", ["draft"]),
    "fallback": ("Two repairs failed. Build the conservative plan.", "fallback", None, []),
    "approval": ("Show the plan (render) and wait for the person. Then pass their exact reply to "
                 "route-approval.", 'render, then route-approval --reply "<reply>"', None, []),
    "replan": ("Apply the person's change: copy plan.json to draft.json, edit it using only ranked "
               "resources, then ground it. If no ranked resource can honor the change, update "
               "profile.json preferences and run search instead.", "ground (or search)",
               "references/roles.md#human-feedback-replanner", ["draft"]),
    "finalize": ("Approved. Optionally log the anonymous gap event, then show the final plan with "
                 "render.", "log-gap, then render", None, []),
    "done": ("Finished. The final plan has been rendered.", None, None, []),
    "stopped_safety": ("Stopped. Reply with the safety message; don't plan.", None, None, []),
    "stopped_no_results": ("Stopped. Show the no-results message and don't name other organizations.",
                           "no-results", None, []),
    "stopped_cancelled": ("Stopped. Tell the person nothing was sent and no one was contacted.",
                          None, None, []),
}


def _session(args) -> Path | None:
    value = getattr(args, "session", None) or os.getenv("AIDCOMPASS_SESSION")
    return Path(value) if value else None


def _load_state(session: Path) -> dict:
    path = session / STATE_FILE
    return {**NEW_STATE, **json.loads(path.read_text(encoding="utf-8"))} if path.exists() else dict(NEW_STATE)


def _save_state(session: Path, state: dict, command: str, route: str | None = None, **changes) -> dict:
    state.update(changes)
    state["history"] = (state["history"] + [{"command": command, "route": route, "phase": state["phase"]}])[-50:]
    session.mkdir(parents=True, exist_ok=True)
    (session / STATE_FILE).write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state


def _path(args, attr: str, key: str) -> str:
    value = getattr(args, attr, None)
    if value:
        return value
    session = _session(args)
    if session is None:
        raise ContractError(f"--{attr.replace('_', '-')} is required (or pass --session DIR)")
    return str(session / FILES[key])


def _write(args, key: str, payload: Any, summary: Any) -> None:
    """In session mode, save the full payload and print a short summary; otherwise print it all."""
    session = _session(args)
    if session is None:
        dump(payload)
        return
    session.mkdir(parents=True, exist_ok=True)
    (session / FILES[key]).write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    dump({"saved": str(session / FILES[key]), **summary})


def _brief(resource: dict) -> dict:
    """The fields an assessor needs, without coordinates, keywords and other noise."""
    keep = ("resource_id", "name", "description", "categories", "service_areas", "delivery_modes", "cost",
            "min_age", "max_age", "eligibility_rules", "documents_required", "languages", "accessibility",
            "hours", "contact")
    return {key: resource[key] for key in keep if resource.get(key) not in (None, [], {})}


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def _ids(bundle: dict) -> list[str]:
    return [candidate["resource"]["resource_id"] for candidate in bundle["candidates"]]


def _bundle(path: str) -> dict:
    bundle = load_json(path)
    bundle["profile"] = normalize_profile(bundle["profile"])
    return bundle


def _ranking(path: str) -> dict:
    ranking = load_json(path)
    ranking["profile"] = normalize_profile(ranking["profile"])
    return ranking


def _today(args: argparse.Namespace) -> date:
    return parse_date(args.today) if getattr(args, "today", None) else date.today()


def cmd_safety(args):
    result = safety_gate(args.text if args.text is not None else sys.stdin.read())
    session = _session(args)
    if session:
        phase = "stopped_safety" if result["route"] == "SAFETY" else "intake"
        # The raw message is never written to the session folder; only the flags are.
        _save_state(session, dict(NEW_STATE), "safety", result["route"], phase=phase, pii_flags=result["pii_flags"])
        result = {key: value for key, value in result.items() if key != "message"}
    dump(result)


def cmd_route_intake(args):
    session = _session(args)
    state = _load_state(session) if session else None
    rounds = state["clarification_rounds"] if state else args.rounds_used
    result = route_intake(normalize_profile(load_json(_path(args, "profile", "profile"))), rounds)
    if state is not None:
        phase = "clarify" if result["route"] == "CLARIFY" else "search"
        _save_state(session, state, "route-intake", result["route"], phase=phase,
                    clarification_rounds=result["rounds_used"])
    dump(result)


def cmd_search(args):
    profile = normalize_profile(load_json(_path(args, "profile", "profile")))
    bundle = search_resources(profile, load_resources(Path(args.resources)),
                              load_locations(Path(args.locations) if args.locations else None), args.max_candidates)
    session = _session(args)
    if session:
        state = _load_state(session)
        phase = "assess" if bundle["route"] == "FOUND" else "stopped_no_results"
        _save_state(session, state, "search", bundle["route"], phase=phase, reviewed_plan=None,
                    approved_plan=None, repairs_used=0)
    _write(args, "candidates", bundle, {
        "route": bundle["route"], "search_trace": bundle["search_trace"],
        "candidates": [_brief(c["resource"]) for c in bundle["candidates"]],
    })


def cmd_evidence(args):
    bundle = _bundle(_path(args, "candidates", "candidates"))
    dump({"trust": trust_radar(bundle, _today(args)), "access": access_mapper(bundle)})


def cmd_rank(args):
    bundle = _bundle(_path(args, "candidates", "candidates"))
    ids = _ids(bundle)
    eligibility = normalize_eligibility(load_json(_path(args, "eligibility", "eligibility")), ids)
    barriers = normalize_barriers(load_json(_path(args, "barriers", "barriers")), ids)
    ranking = rank_resources(bundle, eligibility, barriers, trust_radar(bundle, _today(args)), access_mapper(bundle))
    session = _session(args)
    if session:
        _save_state(session, _load_state(session), "rank", phase="plan", reviewed_plan=None,
                    approved_plan=None, repairs_used=0)
    _write(args, "ranking", ranking, {
        "unmet_needs": ranking["unmet_needs"],
        "ranked": [{"resource_id": r["resource"]["resource_id"], "name": r["resource"]["name"],
                    "score": r["total_score"], "eligibility": r["eligibility_label"],
                    "confidence": r["confidence_label"], "why": r["why_match"][:4], "watch_outs": r["watch_outs"][:4],
                    "workarounds": r["practical_workarounds"][:2]}
                   for r in ranking["ranked_resources"]],
    })


def cmd_ground(args):
    session = _session(args)
    state = _load_state(session) if session else None
    ranking = _ranking(_path(args, "ranking", "ranking"))
    draft = normalize_plan(load_json(_path(args, "plan", "draft")))
    if state is not None:
        draft["revision_count"] = state["revisions"]  # the counter is owned by code, not the writer
    grounded, notes = ground_plan(draft, ranking)
    audit = audit_plan(grounded, ranking)
    plan = stamp(grounded, ranking, "ground", audit)
    if state is not None:
        _save_state(session, state, "ground", phase="critique", reviewed_plan=None, approved_plan=None)
    if session is None:
        for line in notes + [f"AUDIT: {finding}" for finding in audit]:
            print(f"grounding: {line}", file=sys.stderr)
    _write(args, "plan", plan, {"grounding_changes": notes, "audit_findings": audit,
                                "note": "Audit findings block READY; the critic must require fixes for them."
                                if audit else "No audit findings."})


def cmd_route_critique(args):
    session = _session(args)
    state = _load_state(session) if session else None
    plan = normalize_plan(load_json(_path(args, "plan", "plan")))
    verify_lock(plan, _ranking(_path(args, "ranking", "ranking")) if session or args.ranking else None)
    critique = normalize_critique(load_json(_path(args, "critique", "critique")))
    result = route_critique(critique, plan, state["repairs_used"] if state else None)
    if state is not None:
        if result["route"] == "READY":
            _save_state(session, state, "route-critique", "READY", phase="approval", reviewed_plan=plan_digest(plan))
        elif result["route"] == "REVISE":
            _save_state(session, state, "route-critique", "REVISE", phase="repair",
                        repairs_used=state["repairs_used"] + 1, revisions=state["revisions"] + 1)
        else:
            _save_state(session, state, "route-critique", "FALLBACK", phase="fallback")
    dump(result)


def cmd_fallback(args):
    session = _session(args)
    ranking = _ranking(_path(args, "ranking", "ranking"))
    plan_path = args.plan or (str(session / FILES["plan"]) if session and (session / FILES["plan"]).exists() else None)
    previous = normalize_plan(load_json(plan_path)) if plan_path else None
    plan = stamp(fallback_plan(ranking, previous), ranking, "fallback", [])
    if session:
        _save_state(session, _load_state(session), "fallback", phase="approval", reviewed_plan=plan_digest(plan))
    _write(args, "plan", plan, {"note": "Conservative plan saved and pre-approved by code; show it with render."})


def cmd_route_approval(args):
    reply = args.reply if args.reply is not None else sys.stdin.read()
    session = _session(args)
    if session is None:
        dump(route_approval(reply))
        return
    state = _load_state(session)
    plan = normalize_plan(load_json(session / FILES["plan"]))
    verify_lock(plan, _ranking(str(session / FILES["ranking"])))
    if state["reviewed_plan"] != plan_digest(plan):
        raise ContractError("plan.json has not passed review (route-critique READY or fallback); "
                            "don't ask for approval yet")
    result = route_approval(reply)
    if result["route"] == "APPROVE":
        _save_state(session, state, "route-approval", "APPROVE", phase="finalize", approved_plan=plan_digest(plan))
    elif result["route"] == "CANCEL":
        _save_state(session, state, "route-approval", "CANCEL", phase="stopped_cancelled")
    else:  # a person's change gets a fresh automatic-repair budget
        _save_state(session, state, "route-approval", "REVISE", phase="replan",
                    revisions=state["revisions"] + 1, repairs_used=0)
    dump(result)


def cmd_render(args):
    session = _session(args)
    plan = normalize_plan(load_json(_path(args, "plan", "plan")))
    ranking_path = args.ranking or (str(session / FILES["ranking"]) if session else None)
    verify_lock(plan, _ranking(ranking_path) if ranking_path else None)
    text = render_plan(plan)
    if session:
        state = _load_state(session)
        digest = plan_digest(plan)
        if state["approved_plan"] == digest:
            _save_state(session, state, "render", phase="done")
        elif state["reviewed_plan"] == digest:
            text += ("\n---\nReply **APPROVE**, **CANCEL**, or describe a change "
                     "(for example \"online only\", \"no phone calls\", \"after 5 PM\").\n")
        else:
            raise ContractError("plan.json has not passed review yet; run route-critique first")
    sys.stdout.write(text)


def cmd_no_results(args):
    sys.stdout.write(render_no_results(_bundle(_path(args, "candidates", "candidates"))))


def cmd_log_gap(args):
    session = _session(args)
    plan = normalize_plan(load_json(_path(args, "plan", "plan")))
    verify_lock(plan)
    if session and _load_state(session)["approved_plan"] != plan_digest(plan):
        raise ContractError("only an approved plan can be logged")
    event = gap_event(plan)
    store = Path(args.store)
    try:
        store.parent.mkdir(parents=True, exist_ok=True)
        with store.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event) + "\n")
        event["stored_at"] = str(store)
    except OSError as exc:  # analytics must never block the user's answer
        event["stored_at"] = None
        print(f"gap analytics write skipped: {exc}", file=sys.stderr)
    dump(event)


def cmd_gap_report(args):
    dump(gap_report(Path(args.store), args.min_count))


def cmd_next(args):
    session = _session(args)
    if session is None:
        raise ContractError("next needs --session DIR (or AIDCOMPASS_SESSION)")
    state = _load_state(session)
    do, command, read, needs = NEXT_STEPS[state["phase"]]
    missing = [FILES[key] for key in needs if not (session / FILES[key]).exists()]
    dump({"phase": state["phase"], "do": do, "then_run": command, "read": read,
          "files_to_write": missing, "clarification_rounds": state["clarification_rounds"],
          "repairs_used": state["repairs_used"], "pii_flags": state["pii_flags"]})


VALIDATORS = {
    "profile": normalize_profile,
    "resource": normalize_resource,
    "eligibility": normalize_eligibility,
    "barriers": normalize_barriers,
    "plan": normalize_plan,
    "critique": normalize_critique,
}


def cmd_validate(args):
    if args.kind == "resources":
        records = load_resources(Path(args.file))
        dump({"valid": True, "records": len(records)})
        return
    VALIDATORS[args.kind](load_json(args.file))
    dump({"valid": True, "kind": args.kind})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    session_help = "Session folder: standard file names, state tracking, short output (or set AIDCOMPASS_SESSION)"
    parser.add_argument("--session", help=session_help)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text, session=True):
        p = sub.add_parser(name, help=help_text, description=help_text)
        p.set_defaults(func=func)
        if session:  # accepted before or after the command name
            p.add_argument("--session", default=argparse.SUPPRESS, help=session_help)
        return p

    p = add("next", cmd_next, "Session mode: say which step comes next and what to write.")

    p = add("safety", cmd_safety, "Boundary Guardian: route immediate danger away and flag PII.")
    p.add_argument("--text", help="User message (default: read stdin)")

    p = add("route-intake", cmd_route_intake, "Decide CLARIFY vs SEARCH for a profile.")
    p.add_argument("--profile")
    p.add_argument("--rounds-used", type=int, default=0, help="Clarification rounds already asked (no session)")

    p = add("search", cmd_search, "Resource Scout: filter and pre-score curated records.")
    p.add_argument("--profile")
    p.add_argument("--resources", default=str(DEFAULT_RESOURCES))
    p.add_argument("--locations", default=str(DEFAULT_LOCATIONS))
    p.add_argument("--max-candidates", type=int, default=12)

    p = add("evidence", cmd_evidence, "Trust Radar + Access Mapper for a candidate bundle.")
    p.add_argument("--candidates")
    p.add_argument("--today", help="Override today's date (YYYY-MM-DD) for reproducible scores")

    p = add("rank", cmd_rank, "Matchmaker: combine all evidence into a ranked, explainable result.")
    p.add_argument("--candidates")
    p.add_argument("--eligibility")
    p.add_argument("--barriers")
    p.add_argument("--today")

    p = add("ground", cmd_ground, "Evidence Lock: restore canonical records, audit the prose, stamp the plan.")
    p.add_argument("--plan", help="The draft to ground (session default: draft.json)")
    p.add_argument("--ranking")

    p = add("route-critique", cmd_route_critique, "READY / REVISE / FALLBACK after a critique.")
    p.add_argument("--critique")
    p.add_argument("--plan")
    p.add_argument("--ranking", help="Also check the plan was grounded against this ranking")

    p = add("fallback", cmd_fallback, "Build a conservative, fully grounded plan.")
    p.add_argument("--ranking")
    p.add_argument("--plan", help="The plan that failed review (optional)")

    p = add("route-approval", cmd_route_approval, "Parse the user's reply at the approval gate.")
    p.add_argument("--reply", help="User reply (default: read stdin)")

    p = add("render", cmd_render, "Render a grounded plan as Markdown.")
    p.add_argument("--plan")
    p.add_argument("--ranking", help="Also check the plan was grounded against this ranking")

    p = add("no-results", cmd_no_results, "Grounded no-results message for an empty candidate bundle.")
    p.add_argument("--candidates")

    p = add("log-gap", cmd_log_gap, "Append an anonymous taxonomy-only gap event for an approved plan.")
    p.add_argument("--plan")
    p.add_argument("--store", default=str(DEFAULT_GAP_STORE))

    p = add("gap-report", cmd_gap_report, "Aggregate gap events.", session=False)
    p.add_argument("--store", default=str(DEFAULT_GAP_STORE))
    p.add_argument("--min-count", type=int, default=1, help="Suppress categories seen fewer times (use 5+ in production)")

    p = add("validate", cmd_validate, "Validate a payload against its contract.", session=False)
    p.add_argument("kind", choices=[*VALIDATORS, "resources"])
    p.add_argument("file")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except ContractError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(json.dumps({"ok": False, "error": f"missing file: {exc.filename}"}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
