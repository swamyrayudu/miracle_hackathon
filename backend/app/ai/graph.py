"""Central LangGraph orchestrator.

    intake ─┬─> text_analysis ─┐
            ├─> vision ────────┼─> classification ─┬─> duplicates ─┐
            └─> routing ───────┘                   ├─> department ─┼─> evaluation ─> planning ─> report
                                                   └─> history ────┘

Independent agents run in parallel; joins wait for all their inputs."""
import logging
import operator
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..database import SessionLocal
from ..models import (CATEGORY_LABELS, SLA_HOURS_BY_PRIORITY, AgentRun, Complaint, Department, InvestigationCase, Office,
                      SLARecord)
from ..services import storage
from ..services.notify import admins, leads_for, notify_citizen, notify_users, officers_for
from . import agents as A
from . import vectorstore

log = logging.getLogger(__name__)
PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


class GrievanceState(TypedDict, total=False):
    complaint_id: int
    run_group: str
    complaint: dict
    images: list[bytes]
    intake: dict
    text_analysis: dict
    vision: dict
    routing: dict
    classification: dict
    duplicates: dict
    department: dict
    history: dict
    evaluation: dict
    planning: dict
    report: dict
    runs: Annotated[list[dict], operator.add]


@A.agent("report")
def report_node(state: dict) -> tuple[dict, str, str]:
    """Compile the investigation report and route the complaint for official review."""
    ta, vi = state.get("text_analysis") or {}, state.get("vision") or {}
    rt, cls = state.get("routing") or {}, state.get("classification") or {}
    dup, dept = state.get("duplicates") or {}, state.get("department") or {}
    hist, ev, plan = state.get("history") or {}, state.get("evaluation") or {}, state.get("planning") or {}
    intake = state.get("intake") or {}

    category = cls.get("category")
    priority = cls.get("priority") or "medium"
    sev_level = ev.get("severity_level")
    if sev_level and PRIORITY_RANK.get(sev_level, 0) > PRIORITY_RANK[priority] and ev.get("severity_score", 0) >= 80:
        priority = sev_level  # escalate when evaluation finds a clearly higher severity
    runs = state.get("runs") or []
    modes = {r["mode"] for r in runs if r["agent"] in ("text_analysis", "vision", "classification", "evaluation", "planning", "history")}
    mode = "llm" if modes == {"llm"} else "mixed" if "llm" in modes else "heuristic"

    parts = [CATEGORY_LABELS.get(category or "", "Unclassified") + " issue"
             + (": " + vi["detected_issue"] if vi.get("detected_issue") else "")
             + " reported in " + (rt.get("jurisdiction_name") or "an unassigned area") + "."]
    if ta.get("summary"):
        parts.append(ta["summary"])
    sev = ev.get("severity_score")
    parts.append(f"Recommended priority: {priority.upper()}" + (f" (severity {sev}/100)." if sev is not None else "."))
    if dup.get("is_likely_duplicate"):
        parts.append(f"Possible duplicate of {dup['duplicate_of_code']}.")
    if hist.get("recurring_issue"):
        parts.append("Recurring problem in this area.")
    if dept.get("office_name"):
        parts.append(f"Routed to {dept['office_name']} ({dept.get('department_name')}) by service area.")
    elif dept.get("department_name"):
        parts.append(f"Routed to {dept['department_name']}.")
    else:
        parts.append("Sent to the state administrator for manual routing: " + (dept.get("rationale") or "office not identified."))
    summary = " ".join(parts)

    report = {
        "intake": intake, "text_analysis": ta, "vision": vi, "routing": {k: v for k, v in rt.items() if k != "departments"},
        "classification": cls, "duplicates": dup, "department": dept, "history": hist, "evaluation": ev, "planning": plan,
        "agents_run": runs, "generated_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": "AI-generated recommendations. Officials must review before assigning, rejecting or closing.",
    }

    with SessionLocal() as db:
        c = db.get(Complaint, state["complaint_id"])
        case = c.case or InvestigationCase(complaint_id=c.id, version=0)
        case.summary, case.ai_category, case.ai_priority = summary, category, priority
        case.confidence = float(cls.get("confidence") or 0)
        case.severity_score = int(ev.get("severity_score") or 0)
        case.recommended_department_id = dept.get("department_id")
        case.report, case.recommended_tasks, case.mode = report, plan.get("tasks") or [], mode
        case.version = (case.version or 0) + 1
        case.review_status = "pending_review"
        db.add(case)

        # Routing data the officials need to see the complaint in their portal. Not an official decision:
        # assignment, rejection and closure stay with the jurisdiction lead.
        first_run = c.status in ("submitted", "analyzing")
        c.category = category or c.citizen_category
        c.priority = priority
        if intake.get("location") and c.latitude is None:
            c.latitude, c.longitude = intake["location"]["lat"], intake["location"]["lng"]
            c.location_source = intake["location"]["source"]
        if intake.get("resolved_address") and not c.address:
            c.address = intake["resolved_address"]
        if not c.title:
            c.title = _make_title(vi, ta, runs, c.description, category)
        c.location_info = rt.get("location_info") or {}
        routed_before = (c.office_id, c.department_id)
        if c.routing_status != "admin":  # never undo a manual routing decision by the administrator
            c.routing_status = dept.get("routing_status") or "manual_review"
            c.office_id = dept.get("office_id")
            c.department_id = dept.get("department_id")
            # the complaint belongs to the place where it is; the handling department may sit higher up (e.g. district)
            c.jurisdiction_id = rt.get("jurisdiction_id") or dept.get("jurisdiction_id")
        c.ai_status, c.ai_error = "completed", ""
        if first_run:
            c.status = "under_review"
        created = c.created_at if c.created_at.tzinfo else c.created_at.replace(tzinfo=timezone.utc)
        hours = SLA_HOURS_BY_PRIORITY[priority]
        c.sla_due_at = created + timedelta(hours=hours)
        sla = next((s for s in db.query(SLARecord).filter_by(complaint_id=c.id, task_id=None)), None)
        if sla is None:
            db.add(SLARecord(complaint_id=c.id, sla_hours=hours, due_at=c.sla_due_at))
        elif sla.status not in ("met",):
            sla.sla_hours, sla.due_at = hours, c.sla_due_at
        db.flush()
        db.query(AgentRun).filter(AgentRun.run_group == state["run_group"]).update({"case_id": case.id})

        if first_run or routed_before != (c.office_id, c.department_id):
            if c.department_id:
                d_obj = db.get(Department, c.department_id)
                o_obj = db.get(Office, c.office_id) if c.office_id else None
                notify_citizen(db, c, "Department identified",
                               f"Your complaint was identified as {CATEGORY_LABELS.get(category or '', 'a civic')} issue and sent to the "
                               f"{d_obj.name} department.")
                if o_obj:
                    notify_citizen(db, c, "Office assigned", f"{o_obj.name} is responsible for your area and will handle it.")
                targets = leads_for(db, c.jurisdiction_id) + officers_for(db, c.department_id, c.office_id)
                notify_users(db, targets, f"New {priority} complaint {c.tracking_code}", f"{summary[:300]}", c.id)
            else:
                notify_citizen(db, c, "Complaint analysed",
                               "Your complaint is being checked by an administrator to find the responsible office.")
                notify_users(db, admins(db), f"Manual routing needed: {c.tracking_code}",
                             (dept.get("rationale") or "The responsible office could not be identified.")[:300], c.id)
        db.commit()

        vectorstore.upsert_complaint(c.id, vectorstore.complaint_document({
            "category": category, "title": c.title, "description": c.description,
            "visual_description": vi.get("detected_issue"), "address": c.address, "landmark": c.landmark}), {
            "jurisdiction_id": c.jurisdiction_id, "category": category, "status": c.status,
            "lat": c.latitude, "lng": c.longitude, "created_at": created.isoformat()})

    return {"case_summary": summary, "priority": priority, "mode": mode, "tasks_recommended": len(plan.get("tasks") or [])}, "heuristic", ""


def _make_title(vi: dict, ta: dict, runs: list[dict], description: str, category: str | None) -> str:
    text_mode = next((r["mode"] for r in runs if r["agent"] == "text_analysis"), "heuristic")
    if vi.get("detected_issue"):
        title = vi["detected_issue"]
    elif text_mode == "llm" and ta.get("issue_type"):
        title = ta["issue_type"]
    elif (description or "").strip():
        first = re.split(r"(?<=[.!?])\s|,\s", description.strip())[0]
        title = first if len(first) <= 80 else first[:77].rsplit(" ", 1)[0] + "..."
    else:
        title = f"{CATEGORY_LABELS.get(category or '', 'Civic')} issue"
    title = title.strip()
    return (title[:1].upper() + title[1:])[:200]


def build_graph():
    g = StateGraph(GrievanceState)
    g.add_node("intake", A.intake_agent)
    g.add_node("text_analysis", A.text_analysis_agent)
    g.add_node("vision", A.vision_agent)
    g.add_node("routing", A.routing_agent)
    g.add_node("classification", A.classification_agent)
    g.add_node("duplicates", A.duplicate_agent)
    g.add_node("department", A.department_agent)
    g.add_node("history", A.history_agent)
    g.add_node("evaluation", A.evaluation_agent)
    g.add_node("planning", A.planning_agent)
    g.add_node("report", report_node)

    g.add_edge(START, "intake")
    for n in ("text_analysis", "vision", "routing"):
        g.add_edge("intake", n)
    g.add_edge(["text_analysis", "vision", "routing"], "classification")
    for n in ("duplicates", "department", "history"):
        g.add_edge("classification", n)
    g.add_edge(["duplicates", "department", "history"], "evaluation")
    g.add_edge("evaluation", "planning")
    g.add_edge("planning", "report")
    g.add_edge("report", END)
    return g.compile()


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def _snapshot(c: Complaint) -> tuple[dict, list[bytes]]:
    evidence, images = [], []
    for e in c.evidence:
        evidence.append({"id": e.id, "kind": e.kind, "exif_lat": e.exif_lat, "exif_lng": e.exif_lng})
        if e.kind == "photo" and len(images) < 3:
            data = storage.load_bytes(e.storage_provider, e.storage_key, e.url)
            if data:
                images.append(data)
    snap = {
        "id": c.id, "tracking_code": c.tracking_code, "title": c.title, "description": c.description,
        "citizen_category": c.citizen_category, "latitude": c.latitude, "longitude": c.longitude,
        "location_accuracy_m": c.location_accuracy_m, "location_source": c.location_source,
        "address": c.address, "landmark": c.landmark, "evidence": evidence,
    }
    return snap, images


def run_pipeline(complaint_id: int, images: list[bytes] | None = None) -> dict[str, Any] | None:
    """Run every agent for one complaint. Safe to call from a background thread."""
    with SessionLocal() as db:
        c = db.get(Complaint, complaint_id)
        if c is None:
            return None
        c.ai_status = "processing"
        if c.status == "submitted":
            c.status = "analyzing"
        db.commit()
        snap, stored_images = _snapshot(c)

    state: GrievanceState = {"complaint_id": complaint_id, "run_group": uuid.uuid4().hex[:12], "complaint": snap,
                             "images": images if images else stored_images, "runs": []}
    try:
        result = get_graph().invoke(state)
        return {k: v for k, v in result.items() if k != "images"}
    except Exception as exc:
        log.exception("Pipeline failed for complaint %s", complaint_id)
        with SessionLocal() as db:
            c = db.get(Complaint, complaint_id)
            c.ai_status, c.ai_error = "failed", str(exc)[:1000]
            if c.status in ("submitted", "analyzing"):
                c.status = "under_review"
            notify_users(db, leads_for(db, c.jurisdiction_id), f"AI analysis failed for {c.tracking_code}",
                         "Please review this complaint manually.", c.id)
            db.commit()
        return None
