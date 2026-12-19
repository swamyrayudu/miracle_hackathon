"""Request models (validated input) and serializers (output dicts)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from . import models as m

Category = Literal["roads", "water", "electricity", "sanitation", "drainage", "construction", "public_services"]
Priority = Literal["low", "medium", "high", "critical"]


# ============================================================ requests ==========
class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=200)


class TaskInput(BaseModel):
    department_id: int
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=4000)
    priority: Priority = "medium"
    due_in_hours: int = Field(default=72, ge=1, le=24 * 90)
    assigned_to_id: int | None = None
    depends_on: list[int] = Field(default_factory=list, description="Indexes (0-based) of earlier tasks in this list")
    ai_generated: bool = False


class AssignRequest(BaseModel):
    tasks: list[TaskInput] = Field(min_length=1, max_length=20)
    notes: str = Field(default="", max_length=2000)

    @field_validator("tasks")
    @classmethod
    def check_dependencies(cls, tasks: list[TaskInput]) -> list[TaskInput]:
        for i, t in enumerate(tasks):
            for d in t.depends_on:
                if d < 0 or d >= i:
                    raise ValueError(f"Task {i + 1} can only depend on earlier tasks in the list")
        return tasks


class ComplaintUpdate(BaseModel):
    category: Category | None = None
    priority: Priority | None = None
    department_id: int | None = None
    jurisdiction_id: int | None = None


class RejectRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class DuplicateRequest(BaseModel):
    duplicate_of_id: int
    notes: str = Field(default="", max_length=2000)


class ClosureDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    notes: str = Field(default="", max_length=2000)


class TaskUpdate(BaseModel):
    status: Literal["pending", "in_progress", "blocked", "completed", "cancelled"] | None = None
    completion_notes: str | None = Field(default=None, max_length=4000)
    assigned_to_id: int | None = None


# ============================================================ serializers =======
def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def jurisdiction_out(j: m.Jurisdiction | None) -> dict | None:
    if j is None:
        return None
    return {
        "id": j.id, "code": j.code, "name": j.name, "district": j.district, "body_type": j.body_type,
        "center_lat": j.center_lat, "center_lng": j.center_lng, "radius_km": j.radius_km,
        "parent_id": j.parent_id, "has_boundary": j.boundary is not None,
    }


def office_out(o: m.Office | None, public: bool = False) -> dict | None:
    if o is None:
        return None
    if public:  # citizens see the office name and public address only
        return {"name": o.name, "address": o.address}
    return {
        "id": o.id, "code": o.code, "name": o.name, "department_id": o.department_id, "address": o.address,
        "phone": o.phone, "email": o.email, "latitude": o.latitude, "longitude": o.longitude,
        "area_id": o.area_id, "location_verified": o.location_verified, "routing_enabled": o.routing_enabled,
        "has_service_area": o.service_area is not None,
    }


def department_out(d: m.Department | None) -> dict | None:
    if d is None:
        return None
    return {
        "id": d.id, "code": d.code, "name": d.name, "category": d.category,
        "category_label": m.CATEGORY_LABELS.get(d.category, d.category),
        "jurisdiction_id": d.jurisdiction_id, "head_name": d.head_name,
        "contact_phone": d.contact_phone, "contact_email": d.contact_email,
    }


def user_out(u: m.User | None) -> dict | None:
    if u is None:
        return None
    return {
        "id": u.id, "email": u.email, "full_name": u.full_name, "phone": u.phone, "role": u.role,
        "designation": u.designation, "jurisdiction_id": u.jurisdiction_id, "department_id": u.department_id,
        "office_id": u.office_id, "office": office_out(u.office),
        "jurisdiction": jurisdiction_out(u.jurisdiction), "department": department_out(u.department),
    }


def evidence_out(e: m.Evidence) -> dict:
    return {
        "id": e.id, "kind": e.kind, "url": e.url, "filename": e.filename, "content_type": e.content_type,
        "size_bytes": e.size_bytes, "exif_lat": e.exif_lat, "exif_lng": e.exif_lng,
        "captured_at": iso(e.captured_at), "ai_analysis": e.ai_analysis or {}, "created_at": iso(e.created_at),
    }


def mask_phone(phone: str) -> str:
    return ("*" * max(len(phone) - 4, 0)) + phone[-4:] if phone else ""


def complaint_summary(c: m.Complaint) -> dict:
    return {
        "id": c.id, "tracking_code": c.tracking_code, "title": c.title, "description": c.description,
        "category": c.category, "category_label": m.CATEGORY_LABELS.get(c.category or "", "Unclassified"),
        "citizen_category": c.citizen_category, "priority": c.priority, "status": c.status,
        "ai_status": c.ai_status, "latitude": c.latitude, "longitude": c.longitude,
        "address": c.address, "landmark": c.landmark,
        "jurisdiction": jurisdiction_out(c.jurisdiction), "department": department_out(c.department),
        "office": office_out(c.office), "routing_status": c.routing_status, "location_info": c.location_info or {},
        "duplicate_of_id": c.duplicate_of_id, "duplicate_count": c.duplicate_count,
        "citizen_name": c.citizen_name, "citizen_phone": c.citizen_phone,
        "sla_due_at": iso(c.sla_due_at), "created_at": iso(c.created_at), "updated_at": iso(c.updated_at),
        "closed_at": iso(c.closed_at),
        "thumbnail": next((e.url for e in c.evidence if e.kind == "photo"), None),
    }


def case_out(case: m.InvestigationCase | None) -> dict | None:
    if case is None:
        return None
    return {
        "id": case.id, "summary": case.summary, "ai_category": case.ai_category, "ai_priority": case.ai_priority,
        "confidence": case.confidence, "severity_score": case.severity_score,
        "recommended_department": department_out(case.recommended_department),
        "report": case.report or {}, "recommended_tasks": case.recommended_tasks or [],
        "mode": case.mode, "version": case.version, "review_status": case.review_status,
        "reviewed_by": user_out(case.reviewed_by), "reviewed_at": iso(case.reviewed_at),
        "review_notes": case.review_notes, "created_at": iso(case.created_at), "updated_at": iso(case.updated_at),
    }


def task_out(t: m.DepartmentTask) -> dict:
    return {
        "id": t.id, "complaint_id": t.complaint_id, "title": t.title, "description": t.description,
        "status": t.status, "priority": t.priority, "sequence": t.sequence, "ai_generated": t.ai_generated,
        "department": department_out(t.department), "office": office_out(t.office), "assigned_to": user_out(t.assigned_to),
        "assigned_by": user_out(t.assigned_by), "due_at": iso(t.due_at), "started_at": iso(t.started_at),
        "completed_at": iso(t.completed_at), "completion_notes": t.completion_notes,
        "depends_on": [d.depends_on_task_id for d in t.dependencies],
        "created_at": iso(t.created_at), "updated_at": iso(t.updated_at),
    }


def agent_run_out(r: m.AgentRun) -> dict:
    return {
        "id": r.id, "complaint_id": r.complaint_id, "case_id": r.case_id, "run_group": r.run_group,
        "agent_name": r.agent_name, "status": r.status, "mode": r.mode, "model": r.model,
        "input_summary": r.input_summary or {}, "output": r.output or {}, "error": r.error,
        "duration_ms": r.duration_ms, "created_at": iso(r.created_at),
    }


def approval_out(a: m.Approval) -> dict:
    return {
        "id": a.id, "complaint_id": a.complaint_id, "approval_type": a.approval_type, "decision": a.decision,
        "request_notes": a.request_notes, "decision_notes": a.decision_notes,
        "requested_by": user_out(a.requested_by), "decided_by": user_out(a.decided_by),
        "created_at": iso(a.created_at), "decided_at": iso(a.decided_at),
    }


def sla_out(s: m.SLARecord) -> dict:
    return {
        "id": s.id, "complaint_id": s.complaint_id, "task_id": s.task_id, "sla_hours": s.sla_hours,
        "due_at": iso(s.due_at), "status": s.status, "escalation_level": s.escalation_level,
        "recommendation": s.recommendation, "breached_at": iso(s.breached_at), "met_at": iso(s.met_at),
        "last_checked_at": iso(s.last_checked_at),
    }


def notification_out(n: m.Notification) -> dict:
    return {
        "id": n.id, "audience": n.audience, "complaint_id": n.complaint_id, "title": n.title,
        "message": n.message, "is_read": n.is_read, "created_at": iso(n.created_at),
    }
