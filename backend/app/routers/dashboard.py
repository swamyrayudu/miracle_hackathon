"""Dashboard statistics, scoped to the logged-in official's jurisdiction / department."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CATEGORY_LABELS, Complaint, Department, DepartmentTask, Jurisdiction, User
from ..security import get_current_user, scope_complaints
from ..services.sla import as_utc

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
OPEN = {"submitted", "analyzing", "under_review", "assigned", "in_progress", "pending_closure"}


@router.get("/stats")
def stats(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(scope_complaints(select(
        Complaint.id, Complaint.status, Complaint.category, Complaint.priority, Complaint.department_id,
        Complaint.jurisdiction_id, Complaint.created_at, Complaint.closed_at, Complaint.sla_due_at, Complaint.ai_status,
    ), user)).all()
    now = datetime.now(timezone.utc)
    by_status, by_category, by_priority = Counter(), Counter(), Counter()
    by_dept: dict[int | None, Counter] = defaultdict(Counter)
    by_jur: dict[int | None, Counter] = defaultdict(Counter)
    trend = {(now - timedelta(days=i)).date().isoformat(): {"submitted": 0, "closed": 0} for i in range(29, -1, -1)}
    overdue, resolution_hours, ai_done = 0, [], 0

    for r in rows:
        created, closed, due = as_utc(r.created_at), as_utc(r.closed_at), as_utc(r.sla_due_at)
        by_status[r.status] += 1
        by_category[r.category or "unclassified"] += 1
        by_priority[r.priority] += 1
        is_open = r.status in OPEN
        is_overdue = bool(is_open and due and due < now)
        overdue += is_overdue
        for bucket in (by_dept[r.department_id], by_jur[r.jurisdiction_id]):
            bucket["total"] += 1
            bucket["open"] += is_open
            bucket["overdue"] += is_overdue
            bucket["closed"] += r.status == "closed"
        if created and created.date().isoformat() in trend:
            trend[created.date().isoformat()]["submitted"] += 1
        if closed and r.status == "closed":
            resolution_hours.append((closed - created).total_seconds() / 3600)
            if closed.date().isoformat() in trend:
                trend[closed.date().isoformat()]["closed"] += 1
        ai_done += r.ai_status == "completed"

    depts = {d.id: d for d in db.scalars(select(Department))}
    jurs = {j.id: j for j in db.scalars(select(Jurisdiction))}
    pending_closure_count = by_status.get("pending_closure", 0)
    task_stmt = select(DepartmentTask.status, DepartmentTask.due_at)
    if user.role == "department_officer":
        task_stmt = task_stmt.where(DepartmentTask.department_id == user.department_id)
    elif user.role == "jurisdiction_lead":
        task_stmt = task_stmt.join(Complaint, Complaint.id == DepartmentTask.complaint_id).where(Complaint.jurisdiction_id == user.jurisdiction_id)
    tasks = db.execute(task_stmt).all()
    open_tasks = [t for t in tasks if t.status in ("pending", "in_progress", "blocked")]

    return {
        "totals": {
            "total": len(rows), "open": sum(by_status[s] for s in OPEN), "closed": by_status.get("closed", 0),
            "under_review": by_status.get("under_review", 0), "overdue": overdue,
            "pending_closure": pending_closure_count,
            "critical_open": sum(1 for r in rows if r.priority == "critical" and r.status in OPEN),
            "avg_resolution_hours": round(sum(resolution_hours) / len(resolution_hours), 1) if resolution_hours else None,
            "ai_analyzed": ai_done, "open_tasks": len(open_tasks),
            "overdue_tasks": sum(1 for t in open_tasks if t.due_at and as_utc(t.due_at) < now),
        },
        "by_status": [{"status": k, "count": v} for k, v in by_status.most_common()],
        "by_category": [{"category": k, "label": CATEGORY_LABELS.get(k, "Unclassified"), "count": v} for k, v in by_category.most_common()],
        "by_priority": [{"priority": p, "count": by_priority.get(p, 0)} for p in ("critical", "high", "medium", "low")],
        "by_department": sorted([{"department_id": k, "name": depts[k].name if k in depts else "Unassigned",
                                  "code": depts[k].code if k in depts else "-", **v} for k, v in by_dept.items()],
                                key=lambda x: -x["total"]),
        "by_jurisdiction": sorted([{"jurisdiction_id": k, "name": jurs[k].name if k in jurs else "Unassigned", **v}
                                   for k, v in by_jur.items()], key=lambda x: -x["total"]),
        "trend": [{"date": d, **v} for d, v in trend.items()],
    }
