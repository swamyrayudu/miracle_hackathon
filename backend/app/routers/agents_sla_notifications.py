"""Agent catalogue & run history, SLA monitoring, and notifications."""
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..ai.agents import AGENT_CATALOG
from ..config import get_settings
from ..database import get_db
from ..models import DEPT_ROLES, AgentRun, Complaint, Notification, SLARecord, User
from ..schemas import agent_run_out, complaint_summary, notification_out, sla_out
from ..security import get_current_user, officer_task_filter, require_roles, scope_complaints
from ..services.sla import run_sla_check
from ..services.storage import active_provider

settings = get_settings()
agents_router = APIRouter(prefix="/api/agents", tags=["agents"])
sla_router = APIRouter(prefix="/api/sla", tags=["sla"])
notifications_router = APIRouter(prefix="/api/notifications", tags=["notifications"])


# ------------------------------------------------------------------ agents
@agents_router.get("")
def agent_catalog(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stats: dict[str, dict] = defaultdict(lambda: {"runs": 0, "success": 0, "failed": 0, "llm": 0, "total_ms": 0, "last_run_at": None})
    stmt = select(AgentRun.agent_name, AgentRun.status, AgentRun.mode, AgentRun.duration_ms, AgentRun.created_at)
    if user.role != "super_admin":
        visible = scope_complaints(select(Complaint.id), user)
        stmt = stmt.where((AgentRun.complaint_id.in_(visible)) | (AgentRun.complaint_id.is_(None)))
    for name, status, mode, ms, created in db.execute(stmt):
        s = stats[name]
        s["runs"] += 1
        s["success"] += status == "success"
        s["failed"] += status == "failed"
        s["llm"] += mode == "llm"
        s["total_ms"] += ms or 0
        if s["last_run_at"] is None or created > s["last_run_at"]:
            s["last_run_at"] = created
    agents = []
    for a in AGENT_CATALOG:
        s = stats.get(a["key"], {"runs": 0, "success": 0, "failed": 0, "llm": 0, "total_ms": 0, "last_run_at": None})
        agents.append({**a, "runs": s["runs"], "success": s["success"], "failed": s["failed"], "llm_runs": s["llm"],
                       "avg_ms": round(s["total_ms"] / s["runs"]) if s["runs"] else None,
                       "success_rate": round(100 * s["success"] / s["runs"], 1) if s["runs"] else None,
                       "last_run_at": s["last_run_at"]})
    db_kind = "sqlite (local dev)" if settings.is_sqlite else ("supabase postgres" if "supabase" in settings.sqlalchemy_url else "postgres")
    return {
        "agents": agents,
        "config": {
            "orchestrator": "LangGraph StateGraph",
            "llm_enabled": settings.llm_enabled, "llm_model": settings.llm_model or None,
            "vision_enabled": settings.vision_enabled, "vision_model": settings.vision_model or None,
            "llm_endpoint": settings.llm_base_url.split("//")[-1].split("/")[0] if settings.llm_base_url else None,
            "embeddings": settings.embedding_model or "local hashing embeddings",
            "vector_store": "Chroma", "storage": active_provider(), "database": db_kind,
        },
    }


@agents_router.get("/runs")
def agent_runs(agent: str | None = None, complaint_id: int | None = None, limit: int = Query(50, ge=1, le=200),
               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(AgentRun).order_by(AgentRun.id.desc()).limit(limit)
    if agent:
        stmt = stmt.where(AgentRun.agent_name == agent)
    if complaint_id:
        stmt = stmt.where(AgentRun.complaint_id == complaint_id)
    if user.role != "super_admin":
        visible = scope_complaints(select(Complaint.id), user)
        stmt = stmt.where((AgentRun.complaint_id.in_(visible)) | (AgentRun.complaint_id.is_(None)))
    runs = db.scalars(stmt).all()
    codes = dict(db.execute(select(Complaint.id, Complaint.tracking_code).where(
        Complaint.id.in_({r.complaint_id for r in runs if r.complaint_id})) ).all()) if runs else {}
    return [{**agent_run_out(r), "tracking_code": codes.get(r.complaint_id)} for r in runs]


# ------------------------------------------------------------------ SLA
@sla_router.get("")
def sla_records(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    visible = scope_complaints(select(Complaint.id), user)
    stmt = select(SLARecord).where(SLARecord.complaint_id.in_(visible))
    stmt = stmt.where(SLARecord.status == status) if status else stmt.where(SLARecord.status.in_(("at_risk", "breached")))
    if user.role in DEPT_ROLES:
        stmt = stmt.where(SLARecord.task_id.is_(None) | SLARecord.task.has(officer_task_filter(user)))
    out = []
    for s in db.scalars(stmt.order_by(SLARecord.escalation_level.desc(), SLARecord.due_at).limit(300)):
        out.append({**sla_out(s), "complaint": complaint_summary(s.complaint),
                    "task": {"id": s.task.id, "title": s.task.title, "status": s.task.status,
                             "department": s.task.department.name} if s.task else None})
    last = db.scalar(select(AgentRun).where(AgentRun.agent_name == "sla").order_by(AgentRun.id.desc()).limit(1))
    return {"records": out, "last_run": agent_run_out(last) if last else None}


@sla_router.post("/run")
def run_sla(db: Session = Depends(get_db), user: User = Depends(require_roles("super_admin", "jurisdiction_lead"))):
    return run_sla_check(db)


# ------------------------------------------------------------------ notifications
@notifications_router.get("")
def my_notifications(unread: bool = False, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread:
        stmt = stmt.where(Notification.is_read.is_(False))
    items = db.scalars(stmt.order_by(Notification.id.desc()).limit(100)).all()
    unread_count = len(db.scalars(select(Notification.id).where(Notification.user_id == user.id, Notification.is_read.is_(False))).all())
    return {"items": [notification_out(n) for n in items], "unread": unread_count}


@notifications_router.post("/{notification_id}/read")
def mark_read(notification_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    db.commit()
    return {"ok": True}


@notifications_router.post("/read-all")
def mark_all_read(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False)).values(is_read=True))
    db.commit()
    return {"ok": True}
