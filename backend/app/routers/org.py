"""Jurisdictions, departments and officials."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import DEPT_ROLES, Complaint, Department, DepartmentTask, Jurisdiction, User
from ..schemas import department_out, jurisdiction_out, user_out
from ..security import get_current_user, require_roles
from ..services.sla import as_utc

router = APIRouter(prefix="/api", tags=["organisation"])
OPEN = ("submitted", "analyzing", "under_review", "assigned", "in_progress", "pending_closure")


def _jurisdiction_scope(user: User):
    stmt = select(Jurisdiction).order_by(Jurisdiction.name)
    if user.role != "super_admin":
        stmt = stmt.where(Jurisdiction.id == user.jurisdiction_id)
    return stmt


@router.get("/jurisdictions")
def jurisdictions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    out = []
    for j in db.scalars(_jurisdiction_scope(user)):
        lead = db.scalar(select(User).where(User.role == "jurisdiction_lead", User.jurisdiction_id == j.id))
        out.append({**jurisdiction_out(j), "lead": user_out(lead), "departments": [department_out(d) for d in j.departments]})
    return out


@router.get("/departments")
def departments(jurisdiction_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Department).order_by(Department.code)
    if user.role in DEPT_ROLES:
        stmt = stmt.where(Department.id == user.department_id)
    elif user.role == "jurisdiction_lead":
        stmt = stmt.where(Department.jurisdiction_id == user.jurisdiction_id)
    if jurisdiction_id:
        stmt = stmt.where(Department.jurisdiction_id == jurisdiction_id)
    now = datetime.now(timezone.utc)
    out = []
    for d in db.scalars(stmt):
        tasks = db.scalars(select(DepartmentTask).where(DepartmentTask.department_id == d.id)).all()
        open_tasks = [t for t in tasks if t.status in ("pending", "in_progress", "blocked")]
        done = [t for t in tasks if t.status == "completed" and t.completed_at]
        hours = [(as_utc(t.completed_at) - as_utc(t.created_at)).total_seconds() / 3600 for t in done]
        complaints = db.execute(select(Complaint.status, Complaint.sla_due_at).where(Complaint.department_id == d.id)).all()
        officers = db.scalars(select(User).where(User.department_id == d.id, User.is_active.is_(True))).all()
        out.append({
            **department_out(d), "jurisdiction": jurisdiction_out(d.jurisdiction),
            "officers": [user_out(o) for o in officers],
            "stats": {
                "complaints_total": len(complaints),
                "complaints_open": sum(1 for c in complaints if c.status in OPEN),
                "complaints_overdue": sum(1 for c in complaints if c.status in OPEN and c.sla_due_at and as_utc(c.sla_due_at) < now),
                "tasks_open": len(open_tasks), "tasks_in_progress": sum(1 for t in open_tasks if t.status == "in_progress"),
                "tasks_overdue": sum(1 for t in open_tasks if t.due_at and as_utc(t.due_at) < now),
                "tasks_completed": len(done),
                "avg_task_hours": round(sum(hours) / len(hours), 1) if hours else None,
            },
        })
    return out


@router.get("/users")
def users(department_id: int | None = None, db: Session = Depends(get_db),
          user: User = Depends(require_roles("super_admin", "jurisdiction_lead", "department_officer", "supervisor"))):
    stmt = select(User).where(User.is_active.is_(True)).order_by(User.full_name)
    if user.role == "jurisdiction_lead":
        stmt = stmt.where(User.jurisdiction_id == user.jurisdiction_id)
    elif user.role in DEPT_ROLES:
        stmt = stmt.where(User.department_id == user.department_id)
    if department_id:
        stmt = stmt.where(User.department_id == department_id)
    return [user_out(u) for u in db.scalars(stmt)]
