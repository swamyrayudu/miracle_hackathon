"""The specialised agents. Each agent:
  * reads what it needs from the shared LangGraph state,
  * uses the open-source LLM / vision model when configured (structured JSON, schema-validated),
  * falls back to deterministic heuristics otherwise (or when the LLM fails),
  * records an AgentRun row so officials can see exactly what each agent did.
"""
import functools
import logging
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from ..config import get_settings
from ..database import SessionLocal
from ..models import CATEGORIES, CATEGORY_LABELS, AgentRun, Complaint, Department, Jurisdiction
from ..services import routing as R
from ..services.geo import bounding_box, haversine_m, reverse_geocode, valid_coords
from . import heuristics as H
from . import vectorstore
from .llm import LLMError, chat_json

log = logging.getLogger(__name__)
settings = get_settings()

Category = Literal["roads", "water", "electricity", "sanitation", "drainage", "construction", "public_services"]
Level = Literal["low", "medium", "high", "critical"]
CLOSED_STATES = ("closed", "rejected", "duplicate")
PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}

# --------------------------------------------------------------------------- catalogue (shown in the UI)
AGENT_CATALOG = [
    {"key": "intake", "name": "Complaint Intake Agent", "uses_llm": False,
     "description": "Validates the public submission, resolves the location (device GPS -> photo EXIF GPS -> text) and checks evidence quality."},
    {"key": "text_analysis", "name": "Complaint Analysis Agent", "uses_llm": True,
     "description": "Reads the citizen's description (English / Telugu / mixed), extracts the issue, key details, location clues and urgency signals."},
    {"key": "vision", "name": "Evidence (Photo) Analysis Agent", "uses_llm": True,
     "description": "Looks at the uploaded photos with an open-source vision model: what the scene shows (road, water leak, garbage, street light ...), visible hazards and severity, and whether the photo is a genuine civic issue."},
    {"key": "routing", "name": "Location & Jurisdiction Agent", "uses_llm": False,
     "description": "Checks the official boundaries to find the district, municipality / corporation, mandal and ward or village where the complaint is, and the responsible local body."},
    {"key": "classification", "name": "Classification & Priority Agent", "uses_llm": True,
     "description": "Combines text and photo findings to decide the category (Roads, Water, Electricity, Sanitation, Drainage, Construction, Other) and recommend a priority."},
    {"key": "duplicates", "name": "Duplicate Detection Agent", "uses_llm": True,
     "description": "Finds open complaints about the same physical issue using distance, category and semantic similarity, so repeated reports are merged instead of handled twice."},
    {"key": "department", "name": "Department Identification Agent", "uses_llm": False,
     "description": "Finds the office whose official service-area boundary contains the complaint location (never just the nearest office) and routes the complaint to that office's department. Unclear cases go to the state administrator."},
    {"key": "history", "name": "Historical Retrieval Agent (RAG)", "uses_llm": True,
     "description": "Retrieves the area's complaint history and similar past cases from the vector store, flags recurring problems and how they were resolved before."},
    {"key": "evaluation", "name": "Evaluation Agent", "uses_llm": True,
     "description": "Evaluates severity, people affected, safety and health risk, estimated effort, cost range and resources needed."},
    {"key": "planning", "name": "Resolution Planning Agent", "uses_llm": True,
     "description": "Drafts the resolution plan: ordered department tasks with dependencies and time estimates, and the message for the citizen."},
    {"key": "report", "name": "Orchestrator / Report Compiler", "uses_llm": False,
     "description": "LangGraph orchestrator node that compiles all agent outputs into the investigation report and routes the complaint for official review."},
    {"key": "sla", "name": "SLA Monitoring Agent", "uses_llm": False,
     "description": "Runs periodically: tracks deadlines, marks complaints and tasks at risk or overdue, and recommends escalation."},
]
AGENT_NAMES = {a["key"]: a["name"] for a in AGENT_CATALOG}


# --------------------------------------------------------------------------- wrapper
def agent(key: str) -> Callable:
    """Decorator: time the agent, record an AgentRun row, write the output into state[key]."""

    def deco(fn: Callable[[dict], tuple[dict, str, str]]):
        @functools.wraps(fn)
        def node(state: dict) -> dict:
            started = time.perf_counter()
            status, error = "success", ""
            try:
                output, mode, model = fn(state)
            except Exception as exc:  # an agent failure must not kill the pipeline
                log.exception("Agent %s failed", key)
                output, mode, model, status, error = {"error": str(exc)}, "heuristic", "", "failed", str(exc)
            ms = int((time.perf_counter() - started) * 1000)
            with SessionLocal() as db:
                db.add(AgentRun(
                    complaint_id=state["complaint_id"], run_group=state["run_group"], agent_name=key, status=status,
                    mode=mode, model=model, input_summary=_input_summary(key, state), output=output, error=error,
                    duration_ms=ms,
                ))
                db.commit()
            return {key: output, "runs": [{"agent": key, "status": status, "mode": mode, "ms": ms}]}

        return node

    return deco


def _input_summary(key: str, state: dict) -> dict:
    c = state.get("complaint", {})
    base = {"complaint_id": state["complaint_id"]}
    if key in ("intake", "text_analysis"):
        base["description_chars"] = len(c.get("description") or "")
    if key in ("intake", "vision"):
        base["photos"] = len(state.get("images") or [])
    if key in ("routing", "duplicates", "history"):
        loc = (state.get("intake") or {}).get("location") or {}
        base["lat"], base["lng"] = loc.get("lat"), loc.get("lng")
    if key in ("department", "evaluation", "planning", "duplicates", "history"):
        base["category"] = (state.get("classification") or {}).get("category")
    return base


def _try_llm(fn: Callable[[], tuple[dict, str]], fallback: Callable[[], dict]) -> tuple[dict, str, str]:
    """Run an LLM step; on failure use the heuristic and keep the reason in the output."""
    if not settings.llm_enabled:
        return fallback(), "heuristic", ""
    try:
        out, model = fn()
        return out, "llm", model
    except LLMError as exc:
        out = fallback()
        out["llm_error"] = str(exc)[:300]
        return out, "heuristic", ""


def _text(state: dict) -> str:
    c = state["complaint"]
    return " ".join(x for x in [c.get("title"), c.get("description"), c.get("landmark"), c.get("address")] if x)


# =========================================================================== 1. intake
@agent("intake")
def intake_agent(state: dict) -> tuple[dict, str, str]:
    c = state["complaint"]
    issues: list[str] = []
    location = None
    if valid_coords(c.get("latitude"), c.get("longitude")):
        location = {"lat": c["latitude"], "lng": c["longitude"], "source": c.get("location_source") or "gps",
                    "accuracy_m": c.get("location_accuracy_m")}
    else:
        exif = next((e for e in c.get("evidence", []) if valid_coords(e.get("exif_lat"), e.get("exif_lng"))), None)
        if exif:
            location = {"lat": exif["exif_lat"], "lng": exif["exif_lng"], "source": "photo_exif", "accuracy_m": None}
        else:
            issues.append("No GPS location from device or photo; routing will rely on the address text.")
    # GPS vs photo EXIF consistency (photo taken somewhere else?)
    if location and location["source"] != "photo_exif":
        for e in c.get("evidence", []):
            if valid_coords(e.get("exif_lat"), e.get("exif_lng")):
                d = haversine_m(location["lat"], location["lng"], e["exif_lat"], e["exif_lng"])
                if d > 1000:
                    issues.append(f"Photo #{e['id']} was taken {d / 1000:.1f} km away from the reported location.")
    address = c.get("address") or ""
    if location and not address:
        address = reverse_geocode(location["lat"], location["lng"])
    photos = len(state.get("images") or [])
    if photos == 0:
        issues.append("No readable photo was submitted.")
    if len((c.get("description") or "").strip()) < 15:
        issues.append("Description is very short; analysis relies mostly on the photo.")
    quality = max(0, 100 - 25 * len(issues))
    return {"location": location, "resolved_address": address, "photo_count": photos,
            "document_count": sum(1 for e in c.get("evidence", []) if e.get("kind") == "document"),
            "quality_score": quality, "issues": issues}, "heuristic", ""


# =========================================================================== 2. text analysis
class TextAnalysisOut(BaseModel):
    summary: str = Field(description="One or two sentence neutral summary in English")
    issue_type: str = Field(description="Short label, e.g. 'pothole', 'pipeline leak', 'street light not working'")
    key_details: list[str] = Field(default_factory=list)
    location_mentions: list[str] = Field(default_factory=list)
    urgency_signals: list[str] = Field(default_factory=list)
    language: str = "en"
    suggested_category: Category | None = None
    confidence: float = Field(default=0.5, ge=0, le=1)


@agent("text_analysis")
def text_analysis_agent(state: dict) -> tuple[dict, str, str]:
    c = state["complaint"]
    text = _text(state)

    def heuristic() -> dict:
        cat, conf = H.classify_text(text)
        desc = (c.get("description") or "").strip()
        return {"summary": (desc[:220] + ("..." if len(desc) > 220 else "")) or "Photo-only complaint (no description).",
                "issue_type": CATEGORY_LABELS.get(cat, "unspecified") if cat else "unspecified",
                "key_details": [], "location_mentions": [x for x in [c.get("landmark")] if x],
                "urgency_signals": H.urgency_signals(text), "language": "unknown",
                "suggested_category": cat, "confidence": conf}

    if not (c.get("description") or "").strip():
        return heuristic(), "heuristic", ""

    def llm() -> tuple[dict, str]:
        out, model = chat_json(
            TextAnalysisOut,
            "You are the Complaint Analysis Agent of a municipal citizen-grievance system in Andhra Pradesh, India. "
            "Complaints may be written in English, Telugu or a mix. Extract facts only; never invent details. "
            "Categories: roads, water, electricity, sanitation, construction (buildings, encroachment, town planning), public_services.",
            f"Complaint title: {c.get('title') or '-'}\nDescription: {c.get('description')}\n"
            f"Landmark: {c.get('landmark') or '-'}\nCitizen-selected category: {c.get('citizen_category') or 'not given'}",
        )
        return out.model_dump(), model

    return _try_llm(llm, heuristic)


# =========================================================================== 3. vision
class VisionOut(BaseModel):
    scene_description: str = Field(description="What the photo(s) show, factually")
    detected_issue: str = Field(description="The civic problem visible, e.g. 'large pothole filled with water'")
    category: Category | None = None
    severity: Level = "medium"
    objects: list[str] = Field(default_factory=list)
    hazards: list[str] = Field(default_factory=list)
    is_civic_issue: bool = Field(default=True, description="False if the photo is unrelated (selfie, screenshot, blank, meme)")
    confidence: float = Field(default=0.5, ge=0, le=1)


@agent("vision")
def vision_agent(state: dict) -> tuple[dict, str, str]:
    images: list[bytes] = state.get("images") or []
    if not images:
        return {"available": False, "reason": "No photo submitted"}, "heuristic", ""
    if not settings.vision_enabled:
        return {"available": False, "category": None, "severity": None,
                "reason": "Vision model not configured (set VISION_MODEL). Photo stored for officials to review.",
                "photos_received": len(images)}, "heuristic", ""
    c = state["complaint"]
    try:
        out, model = chat_json(
            VisionOut,
            "You are the Evidence Analysis Agent of a municipal grievance system in India. Analyse citizen photos of "
            "public infrastructure problems. Be factual: describe only what is visible. Categories: roads (potholes, "
            "broken roads), water (leaks, broken pipes, no supply, dirty water), electricity (street lights, poles, "
            "wires, transformers), sanitation (garbage, dirty streets, dead animals), drainage (blocked or overflowing drains, sewage, open manholes, waterlogging), construction (illegal/unsafe buildings, debris, "
            "encroachment), public_services (parks, stray animals, fallen trees, public toilets).",
            f"Citizen note: {(c.get('description') or 'none')[:500]}\nAnalyse the attached photo(s) and return the JSON.",
            images=images, vision=True,
        )
        result = out.model_dump()
        result["available"] = True
        return result, "llm", model
    except LLMError as exc:
        return {"available": False, "category": None, "severity": None,
                "reason": "Vision model call failed", "llm_error": str(exc)[:300]}, "heuristic", ""


# =========================================================================== 4. routing
@agent("routing")
def routing_agent(state: dict) -> tuple[dict, str, str]:
    """Official boundaries first; the old town-centre radius only for bodies whose boundary is not drawn yet."""
    loc = (state.get("intake") or {}).get("location")
    text = _text(state).lower()
    with SessionLocal() as db:
        jurisdictions = list(db.scalars(select(Jurisdiction).where(Jurisdiction.is_active.is_(True))))
        chosen, method, distance_km, confidence = None, "unresolved", None, 0.0
        location_info: dict = {}
        if loc:
            location_info = R.locate(db, loc["lat"], loc["lng"])
            if location_info.get("jurisdiction_id"):
                chosen = db.get(Jurisdiction, location_info["jurisdiction_id"])
                method, confidence = "official_boundary", 0.97 if loc["source"] == "gps" else 0.88
            else:
                ranked = sorted(((haversine_m(loc["lat"], loc["lng"], j.center_lat, j.center_lng) / 1000, j)
                                 for j in jurisdictions if j.boundary is None and j.center_lat is not None and j.center_lng is not None),
                                key=lambda x: x[0])
                inside = [(d, j) for d, j in ranked if d <= j.radius_km]
                if inside:
                    distance_km, chosen = inside[0]
                    method, confidence = "within_town_radius", 0.9 if loc["source"] == "gps" else 0.8
        elif text:
            for j in jurisdictions:
                if j.name and j.name.lower().split()[0] in text:
                    chosen, method, confidence = j, "name_in_text", 0.5
                    break
        departments = []
        if chosen:
            owner_ids = [j.id for j in R.ancestors(db, chosen)]
            departments = [{"id": d.id, "code": d.code, "name": d.name, "category": d.category, "jurisdiction_id": d.jurisdiction_id}
                           for d in db.scalars(select(Department).where(Department.jurisdiction_id.in_(owner_ids)))]
        names = {k: v["name"] for k, v in location_info.items() if isinstance(v, dict)}
        return {
            "jurisdiction_id": chosen.id if chosen else None,
            "jurisdiction_code": chosen.code if chosen else None,
            "jurisdiction_name": chosen.name if chosen else None,
            "method": method, "distance_km": round(distance_km, 2) if distance_km is not None else None,
            "confidence": confidence, "departments": departments, "location_info": names,
            "note": None if chosen else "The location is outside every configured boundary - sent to the state administrator.",
        }, "heuristic", ""


# =========================================================================== 5. classification
class ClassificationOut(BaseModel):
    category: Category
    priority: Level
    confidence: float = Field(ge=0, le=1)
    rationale: str
    citizen_category_mismatch: bool = False


@agent("classification")
def classification_agent(state: dict) -> tuple[dict, str, str]:
    c = state["complaint"]
    ta = state.get("text_analysis") or {}
    vi = state.get("vision") or {}

    def heuristic() -> dict:
        votes: Counter = Counter()
        if vi.get("category"):
            votes[vi["category"]] += 2 * float(vi.get("confidence") or 0.5)
        if ta.get("suggested_category"):
            votes[ta["suggested_category"]] += float(ta.get("confidence") or 0.4)
        if c.get("citizen_category"):
            votes[c["citizen_category"]] += 0.6
        if votes:
            category, top = votes.most_common(1)[0]
            confidence = round(min(0.95, top / max(sum(votes.values()), 0.01) * 0.9), 2)
        else:
            category, confidence = "public_services", 0.2
        urgency = list(ta.get("urgency_signals") or []) + list(vi.get("hazards") or [])
        priority = H.priority_from(category, urgency, vi.get("severity"), 0)
        return {"category": category, "priority": priority, "confidence": confidence,
                "rationale": f"Weighted vote of photo ({vi.get('category') or 'n/a'}), text ({ta.get('suggested_category') or 'n/a'}) "
                             f"and citizen choice ({c.get('citizen_category') or 'n/a'}); urgency signals: {', '.join(urgency) or 'none'}.",
                "citizen_category_mismatch": bool(c.get("citizen_category") and c["citizen_category"] != category)}

    def llm() -> tuple[dict, str]:
        out, model = chat_json(
            ClassificationOut,
            "You are the Classification & Priority Agent. Decide the single best category and a priority. "
            "Priority guide: critical = immediate danger to life (live wires, open manholes on busy roads, sewage in drinking water, collapse risk); "
            "high = safety/health risk or many people affected; medium = significant inconvenience; low = minor/cosmetic. "
            "Trust clear photo evidence over the citizen's chosen category.",
            f"Citizen-selected category: {c.get('citizen_category') or 'not given'}\n"
            f"Text analysis: {ta}\nPhoto analysis: {vi}",
        )
        return out.model_dump(), model

    result, mode, model = _try_llm(llm, heuristic)
    if result.get("category") not in CATEGORIES:
        result["category"] = heuristic()["category"]
    return result, mode, model


# =========================================================================== 6. duplicates
class DuplicateJudgement(BaseModel):
    complaint_id: int
    same_issue: bool
    reason: str = ""


class DuplicateJudgements(BaseModel):
    judgements: list[DuplicateJudgement] = Field(default_factory=list)


@agent("duplicates")
def duplicate_agent(state: dict) -> tuple[dict, str, str]:
    c = state["complaint"]
    loc = (state.get("intake") or {}).get("location")
    category = (state.get("classification") or {}).get("category")
    jurisdiction_id = (state.get("routing") or {}).get("jurisdiction_id")
    radius = settings.duplicate_radius_meters
    since = datetime.now(timezone.utc) - timedelta(days=45)
    doc = vectorstore.complaint_document({**c, "category": category, "visual_description": (state.get("vision") or {}).get("detected_issue")})

    candidates: dict[int, dict] = {}
    with SessionLocal() as db:
        if loc:
            lat0, lat1, lng0, lng1 = bounding_box(loc["lat"], loc["lng"], radius * 3)
            rows = db.scalars(select(Complaint).where(
                Complaint.id != c["id"], Complaint.status.notin_(CLOSED_STATES), Complaint.created_at >= since,
                Complaint.latitude.between(lat0, lat1), Complaint.longitude.between(lng0, lng1),
            ).limit(50))
            for r in rows:
                d = haversine_m(loc["lat"], loc["lng"], r.latitude, r.longitude)
                candidates[r.id] = {"complaint_id": r.id, "tracking_code": r.tracking_code, "distance_m": round(d),
                                    "category": r.category, "status": r.status, "title": r.title,
                                    "description": (r.description or "")[:200], "semantic": 0.0}
        where = {"jurisdiction_id": jurisdiction_id} if jurisdiction_id else None
        for hit in vectorstore.search(doc, k=6, where=where, exclude_id=c["id"]):
            cid = hit["complaint_id"]
            if cid in candidates:
                candidates[cid]["semantic"] = hit["similarity"]
            elif hit["similarity"] >= 0.6:
                r = db.get(Complaint, cid)
                if r and r.status not in CLOSED_STATES and r.created_at and r.created_at.replace(tzinfo=r.created_at.tzinfo or timezone.utc) >= since:
                    d = haversine_m(loc["lat"], loc["lng"], r.latitude, r.longitude) if (loc and r.latitude is not None) else None
                    candidates[cid] = {"complaint_id": r.id, "tracking_code": r.tracking_code,
                                       "distance_m": round(d) if d is not None else None, "category": r.category,
                                       "status": r.status, "title": r.title, "description": (r.description or "")[:200],
                                       "semantic": hit["similarity"]}

    for cand in candidates.values():
        geo = 0.0 if cand["distance_m"] is None else max(0.0, 1 - cand["distance_m"] / (radius * 2))
        cat = 1.0 if (category and cand["category"] == category) else 0.0
        cand["score"] = round(0.5 * geo + 0.3 * cand["semantic"] + 0.2 * cat, 3)
    ranked = sorted(candidates.values(), key=lambda x: x["score"], reverse=True)[:5]

    mode, model = "heuristic", ""
    close = [x for x in ranked if x["score"] >= 0.45]
    if close and settings.llm_enabled:
        try:
            out, model = chat_json(
                DuplicateJudgements,
                "You are the Duplicate Detection Agent. Decide which candidate complaints describe the SAME physical "
                "problem at the same place as the new complaint (e.g. the same pothole or the same leaking pipe). "
                "Nearby but different problems are NOT duplicates.",
                f"New complaint: {doc}\nCandidates: {[{k: x[k] for k in ('complaint_id', 'distance_m', 'category', 'title', 'description')} for x in close]}",
            )
            verdicts = {j.complaint_id: j for j in out.judgements}
            for x in close:
                if x["complaint_id"] in verdicts:
                    v = verdicts[x["complaint_id"]]
                    x["llm_same_issue"], x["llm_reason"] = v.same_issue, v.reason
                    x["score"] = round(min(1.0, x["score"] + 0.2) if v.same_issue else x["score"] * 0.5, 3)
            mode = "llm"
        except LLMError as exc:
            log.info("Duplicate LLM check skipped: %s", exc)

    ranked.sort(key=lambda x: x["score"], reverse=True)
    best = ranked[0] if ranked and ranked[0]["score"] >= 0.75 else None
    return {"is_likely_duplicate": best is not None, "duplicate_of_id": best["complaint_id"] if best else None,
            "duplicate_of_code": best["tracking_code"] if best else None, "candidates": ranked,
            "radius_m": radius, "nearby_open_reports": len([x for x in ranked if x["distance_m"] is not None and x["distance_m"] <= radius])}, mode, model


# =========================================================================== 7. department
SUPPORTING = {"water": ["roads"], "sanitation": ["water"], "drainage": ["sanitation"], "construction": ["roads"], "electricity": []}


@agent("department")
def department_agent(state: dict) -> tuple[dict, str, str]:
    category = (state.get("classification") or {}).get("category")
    routing = state.get("routing") or {}
    loc = (state.get("intake") or {}).get("location") or {}
    with SessionLocal() as db:
        res = R.route(db, loc.get("lat"), loc.get("lng"), category, routing.get("jurisdiction_id"))
        dept = res.department
        depts = routing.get("departments") or []
        supporting = [d for d in depts if d["category"] in SUPPORTING.get(category or "", [])]
        return {"routing_status": res.status,
                "department_id": dept.id if dept else None, "department_code": dept.code if dept else None,
                "department_name": dept.name if dept else None, "department_category": dept.category if dept else None,
                "office_id": res.office.id if res.office else None, "office_name": res.office.name if res.office else None,
                "jurisdiction_id": res.jurisdiction_id,
                "candidates": res.candidates, "supporting_departments": supporting,
                "rationale": res.reason}, "heuristic", ""


# =========================================================================== 8. history (RAG)
class HistoryInsights(BaseModel):
    insights: list[str] = Field(default_factory=list)
    recurring_issue: bool = False
    recommendation: str = ""


@agent("history")
def history_agent(state: dict) -> tuple[dict, str, str]:
    c = state["complaint"]
    loc = (state.get("intake") or {}).get("location")
    category = (state.get("classification") or {}).get("category")
    since = datetime.now(timezone.utc) - timedelta(days=365)
    area: list[dict] = []
    with SessionLocal() as db:
        if loc:
            lat0, lat1, lng0, lng1 = bounding_box(loc["lat"], loc["lng"], 1000)
            for r in db.scalars(select(Complaint).where(
                Complaint.id != c["id"], Complaint.created_at >= since,
                Complaint.latitude.between(lat0, lat1), Complaint.longitude.between(lng0, lng1),
            ).limit(300)):
                d = haversine_m(loc["lat"], loc["lng"], r.latitude, r.longitude)
                if d <= 1000:
                    hours = None
                    if r.closed_at and r.created_at:
                        hours = round((r.closed_at - r.created_at).total_seconds() / 3600, 1)
                    area.append({"complaint_id": r.id, "tracking_code": r.tracking_code, "category": r.category,
                                 "status": r.status, "distance_m": round(d), "created_at": r.created_at.isoformat(),
                                 "resolution_hours": hours, "title": r.title})
        doc = vectorstore.complaint_document({**c, "category": category, "visual_description": (state.get("vision") or {}).get("detected_issue")})
        similar = []
        for hit in vectorstore.search(doc, k=5, exclude_id=c["id"]):
            r = db.get(Complaint, hit["complaint_id"])
            if not r:
                continue
            resolution = "; ".join(t.completion_notes for t in r.tasks if t.completion_notes)[:300]
            similar.append({"complaint_id": r.id, "tracking_code": r.tracking_code, "similarity": hit["similarity"],
                            "category": r.category, "status": r.status, "title": r.title,
                            "jurisdiction": r.jurisdiction.name if r.jurisdiction else None, "resolution_notes": resolution})

    by_cat = Counter(x["category"] for x in area if x["category"])
    same_cat = [x for x in area if x["category"] == category]
    resolved = [x["resolution_hours"] for x in same_cat if x["resolution_hours"]]
    stats = {"area_radius_m": 1000, "area_total_12m": len(area), "area_by_category": dict(by_cat),
             "same_category_12m": len(same_cat), "open_same_category": sum(1 for x in same_cat if x["status"] not in CLOSED_STATES),
             "avg_resolution_hours_same_category": round(sum(resolved) / len(resolved), 1) if resolved else None}

    def heuristic() -> dict:
        recurring = stats["same_category_12m"] >= 3
        insights = [f"{stats['area_total_12m']} complaints within 1 km in the last 12 months; {stats['same_category_12m']} of the same category."]
        if stats["avg_resolution_hours_same_category"]:
            insights.append(f"Similar complaints here took ~{stats['avg_resolution_hours_same_category']} hours to close on average.")
        if similar:
            insights.append(f"Most similar past case: {similar[0]['tracking_code']} ({similar[0]['status']}).")
        return {"insights": insights, "recurring_issue": recurring,
                "recommendation": "Recurring problem - consider a permanent fix instead of a temporary repair." if recurring else ""}

    def llm() -> tuple[dict, str]:
        out, model = chat_json(
            HistoryInsights,
            "You are the Historical Retrieval Agent. Using ONLY the retrieved records, give short factual insights about "
            "the area's history for this type of issue, whether it is recurring, and what past resolutions suggest.",
            f"New complaint ({category}): {doc}\nArea statistics: {stats}\nArea records: {area[:15]}\nSimilar past cases: {similar}",
        )
        return out.model_dump(), model

    insights, mode, model = _try_llm(llm, heuristic) if (area or similar) else (heuristic(), "heuristic", "")
    return {**stats, "area_records": area[:20], "similar_cases": similar, **insights}, mode, model


# =========================================================================== 9. evaluation
class EvaluationOut(BaseModel):
    severity_score: int = Field(ge=0, le=100)
    severity_level: Level
    estimated_people_affected: int = Field(ge=0)
    safety_risk: Literal["low", "medium", "high"]
    public_health_risk: Literal["low", "medium", "high"]
    risks: list[str] = Field(default_factory=list)
    estimated_effort_hours: int = Field(ge=0)
    estimated_cost_inr_min: int = Field(ge=0)
    estimated_cost_inr_max: int = Field(ge=0)
    required_resources: list[str] = Field(default_factory=list)
    rationale: str = ""
    confidence: float = Field(default=0.5, ge=0, le=1)


@agent("evaluation")
def evaluation_agent(state: dict) -> tuple[dict, str, str]:
    cls = state.get("classification") or {}
    vi = state.get("vision") or {}
    dup = state.get("duplicates") or {}
    hist = state.get("history") or {}
    category = cls.get("category") or "public_services"

    def heuristic() -> dict:
        base = H.EVALUATION_BASE.get(category, H.EVALUATION_BASE["public_services"])
        sev = base["severity"] + {"critical": 30, "high": 20, "medium": 5}.get(vi.get("severity") or "", 0)
        sev += {"critical": 25, "high": 15, "medium": 0, "low": -15}.get(cls.get("priority") or "medium", 0)
        sev += min(dup.get("nearby_open_reports") or 0, 5) * 3 + (5 if hist.get("recurring_issue") else 0)
        sev = max(5, min(100, sev))
        level = "critical" if sev >= 85 else "high" if sev >= 65 else "medium" if sev >= 40 else "low"
        safety = "high" if category in ("electricity", "roads") and sev >= 65 else "medium" if sev >= 45 else "low"
        health = "high" if category in ("sanitation", "drainage", "water") and sev >= 60 else "medium" if category in ("sanitation", "drainage", "water") else "low"
        return {"severity_score": sev, "severity_level": level, "estimated_people_affected": base["people"],
                "safety_risk": safety, "public_health_risk": health, "risks": base["risks"] + list(vi.get("hazards") or []),
                "estimated_effort_hours": base["effort_hours"], "estimated_cost_inr_min": base["cost"][0],
                "estimated_cost_inr_max": base["cost"][1], "required_resources": base["resources"],
                "rationale": "Rule-based estimate from category baseline, photo severity, priority, nearby reports and area history.",
                "confidence": 0.45}

    def llm() -> tuple[dict, str]:
        out, model = chat_json(
            EvaluationOut,
            "You are the Evaluation Agent for an Indian municipal body. Estimate severity (0-100), impact, risks, effort, "
            "a realistic cost range in INR for a local municipal repair, and resources. Be conservative and explain briefly.",
            f"Category: {category}\nClassification: {cls}\nPhoto analysis: {vi}\nText analysis: {state.get('text_analysis')}\n"
            f"Nearby open reports of possibly the same issue: {dup.get('nearby_open_reports', 0)}\n"
            f"Area history: recurring={hist.get('recurring_issue')}, same-category complaints in 12 months={hist.get('same_category_12m')}",
        )
        r = out.model_dump()
        if r["estimated_cost_inr_max"] < r["estimated_cost_inr_min"]:
            r["estimated_cost_inr_min"], r["estimated_cost_inr_max"] = r["estimated_cost_inr_max"], r["estimated_cost_inr_min"]
        return r, model

    return _try_llm(llm, heuristic)


# =========================================================================== 10. planning
class PlanTask(BaseModel):
    title: str
    department_category: Category
    description: str = ""
    estimated_hours: int = Field(default=24, ge=1, le=2160)
    depends_on: list[int] = Field(default_factory=list, description="0-based indexes of earlier tasks")
    priority: Level = "medium"


class PlanOut(BaseModel):
    resolution_summary: str
    tasks: list[PlanTask] = Field(min_length=1, max_length=8)
    citizen_message: str = Field(description="Short, polite status message for the citizen")
    preventive_measures: list[str] = Field(default_factory=list)


@agent("planning")
def planning_agent(state: dict) -> tuple[dict, str, str]:
    cls = state.get("classification") or {}
    category = cls.get("category") or "public_services"
    priority = cls.get("priority") or "medium"
    routing = state.get("routing") or {}
    dept_by_cat = {d["category"]: d for d in routing.get("departments") or []}
    routed = state.get("department") or {}
    if routed.get("department_id"):
        dept_by_cat[routed.get("department_category") or category] = {
            "id": routed["department_id"], "code": routed["department_code"], "name": routed["department_name"]}
        dept_by_cat.setdefault(category, dept_by_cat[routed.get("department_category") or category])
    hist = state.get("history") or {}

    def heuristic() -> dict:
        tasks = [{"title": t, "department_category": dc, "description": "", "estimated_hours": h, "depends_on": deps,
                  "priority": priority} for t, dc, h, deps in H.PLAN_TEMPLATES.get(category, H.PLAN_TEMPLATES["public_services"])]
        prevent = ["Schedule periodic inspection of this location."]
        if hist.get("recurring_issue"):
            prevent.insert(0, "Recurring issue: budget a permanent repair rather than a temporary fix.")
        return {"resolution_summary": f"Standard {CATEGORY_LABELS.get(category, category)} resolution workflow.",
                "tasks": tasks, "preventive_measures": prevent,
                "citizen_message": f"Your complaint has been reviewed and forwarded to the {CATEGORY_LABELS.get(category, category)} department."}

    def llm() -> tuple[dict, str]:
        out, model = chat_json(
            PlanOut,
            "You are the Resolution Planning Agent for an Indian municipal body. Draft a practical, ordered task plan "
            "(2-6 tasks) for the responsible departments. Use department_category values only from the available list. "
            "Include safety steps first when there is danger, and verification at the end. depends_on refers to earlier task indexes.",
            f"Category: {category}, priority: {priority}\nAvailable departments: {list(dept_by_cat) or list(CATEGORIES)}\n"
            f"Evaluation: {state.get('evaluation')}\nPhoto: {(state.get('vision') or {}).get('detected_issue')}\n"
            f"Summary: {(state.get('text_analysis') or {}).get('summary')}\nHistory: {hist.get('insights')}",
        )
        return out.model_dump(), model

    plan, mode, model = _try_llm(llm, heuristic)
    # Validate and attach real department ids (AI output is never trusted blindly).
    clean = []
    for i, t in enumerate(plan.get("tasks") or []):
        dept = dept_by_cat.get(t.get("department_category")) or dept_by_cat.get(category)
        clean.append({**t, "depends_on": [d for d in t.get("depends_on", []) if isinstance(d, int) and 0 <= d < i],
                      "department_id": dept["id"] if dept else None, "department_code": dept["code"] if dept else None,
                      "department_name": dept["name"] if dept else None})
    plan["tasks"] = clean
    plan["total_estimated_hours"] = sum(t["estimated_hours"] for t in clean)
    return plan, mode, model
