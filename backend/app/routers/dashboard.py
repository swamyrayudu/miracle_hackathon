"""Dashboard statistics, scoped to the logged-in official's jurisdiction / department."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import CATEGORY_LABELS, DEPT_ROLES, Complaint, Department, DepartmentTask, Jurisdiction, Office, User
from ..schemas import complaint_summary, department_out, jurisdiction_out, office_out
from ..security import can_assign_tasks, get_current_user, in_jurisdiction_tree, officer_task_filter, scope_complaints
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
    if user.role in DEPT_ROLES:
        task_stmt = task_stmt.where(officer_task_filter(user))
    elif user.role == "jurisdiction_lead":
        task_stmt = task_stmt.join(Complaint, Complaint.id == DepartmentTask.complaint_id).where(
            in_jurisdiction_tree(Complaint.jurisdiction_id, user.jurisdiction_id))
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


# ------------------------------------------------------------------ department dashboard
TASK_OPEN = ("pending", "in_progress", "blocked")
PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _dashboard_department(db: Session, user: User, department_id: int | None) -> Department:
    if user.role in DEPT_ROLES:
        if user.department_id is None:
            raise HTTPException(409, "Your account is not linked to a department yet. Ask the administrator to assign one.")
        return db.get(Department, user.department_id)
    if not department_id:
        raise HTTPException(422, "Choose a department")
    dept = db.get(Department, department_id)
    if dept is None:
        raise HTTPException(404, "Department not found")
    if user.role == "jurisdiction_lead":
        visible = select(Department.id).where(Department.id == dept.id,
                                              in_jurisdiction_tree(Department.jurisdiction_id, user.jurisdiction_id))
        if db.scalar(visible) is None:
            raise HTTPException(403, "This department belongs to another jurisdiction")
    return dept


@router.get("/department")
def department_dashboard(department_id: int | None = None, office_id: int | None = None,
                         db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """One department's (or one office's) work: complaints, tasks, staff workload and common issues."""
    if user.role == "field_staff":
        raise HTTPException(403, "Field staff see their work under My tasks")
    dept = _dashboard_department(db, user, department_id)
    office = None
    if user.role in DEPT_ROLES and user.office_id:
        office = user.office  # staff of one office always see that office
    elif office_id:
        office = db.get(Office, office_id)
        if office is None or office.department_id != dept.id:
            raise HTTPException(422, "That office does not belong to this department")

    # complaints routed to the department (or office), plus those where it was given tasks
    task_cond = DepartmentTask.department_id == dept.id
    own = Complaint.department_id == dept.id
    if office is not None:
        task_cond &= (DepartmentTask.office_id == office.id) | DepartmentTask.office_id.is_(None)
        own &= (Complaint.office_id == office.id) | Complaint.office_id.is_(None)
    complaints = db.scalars(select(Complaint).where(own | Complaint.id.in_(select(DepartmentTask.complaint_id).where(task_cond)))
                            .options(selectinload(Complaint.case)).order_by(Complaint.created_at.desc()).limit(2000)).all()
    tasks = db.scalars(select(DepartmentTask).where(task_cond)).all()

    now = datetime.now(timezone.utc)
    open_c = [c for c in complaints if c.status in OPEN]
    overdue_c = [c for c in open_c if c.sla_due_at and as_utc(c.sla_due_at) < now]
    dept_tasks_by_complaint: dict[int, list] = defaultdict(list)
    for t in tasks:
        dept_tasks_by_complaint[t.complaint_id].append(t)
    needs_tasks = [c for c in open_c if c.status not in ("pending_closure",) and not [
        t for t in dept_tasks_by_complaint.get(c.id, []) if t.status != "cancelled"]]
    closed_30 = [c for c in complaints if c.status == "closed" and c.closed_at and as_utc(c.closed_at) > now - timedelta(days=30)]
    hours = [(as_utc(c.closed_at) - as_utc(c.created_at)).total_seconds() / 3600 for c in closed_30]

    open_t = [t for t in tasks if t.status in TASK_OPEN]
    overdue_t = [t for t in open_t if t.due_at and as_utc(t.due_at) < now]

    # staff and their workload
    staff_stmt = select(User).where(User.department_id == dept.id, User.is_active.is_(True), User.role.in_(DEPT_ROLES))
    if office is not None:
        staff_stmt = staff_stmt.where((User.office_id == office.id) | User.office_id.is_(None))
    staff = []
    for u in db.scalars(staff_stmt.order_by(User.role, User.full_name)):
        mine = [t for t in tasks if t.assigned_to_id == u.id]
        staff.append({"id": u.id, "full_name": u.full_name, "role": u.role, "designation": u.designation,
                      "office": u.office.name if u.office else None,
                      "open_tasks": sum(t.status in TASK_OPEN for t in mine),
                      "overdue_tasks": sum(t in overdue_t for t in mine),
                      "completed_30d": sum(1 for t in mine if t.status == "completed" and t.completed_at
                                           and as_utc(t.completed_at) > now - timedelta(days=30))})

    issues = Counter()
    for c in complaints:
        label = ((c.case.report or {}).get("text_analysis") or {}).get("issue_type") if c.case else None
        issues[(label or c.title or "Other").strip().capitalize()[:60]] += 1

    trend = {(now - timedelta(days=i)).date().isoformat(): {"submitted": 0, "closed": 0} for i in range(13, -1, -1)}
    for c in complaints:
        d = as_utc(c.created_at).date().isoformat()
        if d in trend:
            trend[d]["submitted"] += 1
        if c.status == "closed" and c.closed_at and as_utc(c.closed_at).date().isoformat() in trend:
            trend[as_utc(c.closed_at).date().isoformat()]["closed"] += 1

    def urgent(cs):
        return sorted(cs, key=lambda c: (PRIORITY_RANK.get(c.priority, 9), as_utc(c.created_at)))[:8]

    offices = db.scalars(select(Office).where(Office.department_id == dept.id).order_by(Office.name)).all()
    return {
        "department": {**department_out(dept), "jurisdiction": jurisdiction_out(dept.jurisdiction)},
        "office": office_out(office) if office else None,
        "offices": [{"id": o.id, "name": o.name, "routing_enabled": o.routing_enabled} for o in offices],
        "viewer": {"role": user.role, "office_locked": bool(user.role in DEPT_ROLES and user.office_id)},
        "totals": {
            "open": len(open_c), "needs_tasks": len(needs_tasks), "overdue": len(overdue_c),
            "in_progress": sum(c.status == "in_progress" for c in open_c),
            "pending_closure": sum(c.status == "pending_closure" for c in open_c),
            "critical_open": sum(c.priority == "critical" for c in open_c),
            "closed_30d": len(closed_30),
            "avg_resolution_hours": round(sum(hours) / len(hours), 1) if hours else None,
        },
        "tasks": {
            "open": len(open_t), "pending": sum(t.status == "pending" for t in open_t),
            "in_progress": sum(t.status == "in_progress" for t in open_t), "blocked": sum(t.status == "blocked" for t in open_t),
            "overdue": len(overdue_t), "unassigned": sum(t.assigned_to_id is None for t in open_t),
            "completed_7d": sum(1 for t in tasks if t.status == "completed" and t.completed_at
                                and as_utc(t.completed_at) > now - timedelta(days=7)),
        },
        "staff": staff,
        "issues": [{"label": k, "count": v} for k, v in issues.most_common(6)],
        "needs_tasks": [{**complaint_summary(c), "can_assign": can_assign_tasks(user, c)} for c in urgent(needs_tasks)],
        "overdue_list": [complaint_summary(c) for c in urgent(overdue_c)],
        "trend": [{"date": d, **v} for d, v in trend.items()],
        "map": [{"id": c.id, "tracking_code": c.tracking_code, "title": c.title, "latitude": c.latitude,
                 "longitude": c.longitude, "priority": c.priority, "status": c.status, "category": c.category}
                for c in open_c if c.latitude is not None and c.longitude is not None][:300],
    }
