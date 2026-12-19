"""Official complaint workflow: review AI report, assign departments, reject, merge duplicates, approve closure.
Every decision here is made by a logged-in official; AI output is only an input to these decisions."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..ai.graph import run_pipeline
from ..database import get_db
from ..models import (
    SLA_HOURS_BY_PRIORITY, AgentRun, Approval, Complaint, Department, DepartmentTask, Notification, SLARecord,
    TaskDependency, User,
)
from ..schemas import (
    AssignRequest, ClosureDecision, ComplaintUpdate, DuplicateRequest, RejectRequest, agent_run_out, approval_out,
    case_out, complaint_summary, evidence_out, notification_out, sla_out, task_out,
)
from ..services.routing import ancestors, office_for_department
from ..security import (can_assign_tasks, can_manage_complaint, can_view_complaint, check_assignee, get_current_user,
                        require_roles, scope_complaints, task_permissions)
from ..services.notify import leads_for, notify_citizen, notify_users, officers_for
from ..services.sla import as_utc

router = APIRouter(prefix="/api/complaints", tags=["complaints"])
manager = require_roles("super_admin", "jurisdiction_lead")
OPEN_STATES = ("submitted", "analyzing", "under_review", "assigned", "in_progress", "pending_closure")


def _load(db: Session, complaint_id: int) -> Complaint:
    c = db.scalar(select(Complaint).where(Complaint.id == complaint_id).options(
        selectinload(Complaint.evidence), selectinload(Complaint.tasks).selectinload(DepartmentTask.dependencies))
        .execution_options(populate_existing=True))
    if c is None:
        raise HTTPException(404, "Complaint not found")
    return c


def _get_for_view(db: Session, complaint_id: int, user: User) -> Complaint:
    c = _load(db, complaint_id)
    if not can_view_complaint(user, c):
        raise HTTPException(403, "This complaint belongs to another jurisdiction or department")
    return c


def _get_for_manage(db: Session, complaint_id: int, user: User) -> Complaint:
    c = _load(db, complaint_id)
    if not can_manage_complaint(user, c):
        raise HTTPException(403, "Only the jurisdiction lead or an administrator can do this")
    return c


@router.get("")
def list_complaints(
    status: str | None = None, category: str | None = None, priority: str | None = None,
    department_id: int | None = None, jurisdiction_id: int | None = None, q: str | None = None,
    routing_status: str | None = None, office_id: int | None = None,
    overdue: bool = False, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    stmt = scope_complaints(select(Complaint), user)
    if status == "open":
        stmt = stmt.where(Complaint.status.in_(OPEN_STATES))
    elif status:
        stmt = stmt.where(Complaint.status == status)
    if category:
        stmt = stmt.where(Complaint.category == category)
    if priority:
        stmt = stmt.where(Complaint.priority == priority)
    if department_id:
        stmt = stmt.where(Complaint.department_id == department_id)
    if jurisdiction_id:
        stmt = stmt.where(Complaint.jurisdiction_id == jurisdiction_id)
    if routing_status:
        stmt = stmt.where(Complaint.routing_status == routing_status)
    if office_id:
        stmt = stmt.where(Complaint.office_id == office_id)
    if overdue:
        stmt = stmt.where(Complaint.sla_due_at < datetime.now(timezone.utc), Complaint.status.in_(OPEN_STATES))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Complaint.tracking_code.ilike(like), Complaint.title.ilike(like),
                              Complaint.description.ilike(like), Complaint.address.ilike(like),
                              Complaint.citizen_phone.ilike(like), Complaint.landmark.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.options(selectinload(Complaint.evidence)).order_by(Complaint.created_at.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [complaint_summary(c) for c in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/map")
def complaint_map(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(scope_complaints(select(
        Complaint.id, Complaint.tracking_code, Complaint.title, Complaint.category, Complaint.priority,
        Complaint.status, Complaint.latitude, Complaint.longitude), user)
        .where(Complaint.latitude.is_not(None)).order_by(Complaint.created_at.desc()).limit(1000)).all()
    return [dict(r._mapping) for r in rows]


@router.get("/{complaint_id}")
def complaint_detail(complaint_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _get_for_view(db, complaint_id, user)
    runs = db.scalars(select(AgentRun).where(AgentRun.complaint_id == c.id).order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(100)).all()
    latest_group = runs[0].run_group if runs else None
    merged = db.scalars(select(Complaint).where(Complaint.duplicate_of_id == c.id)).all()
    return {
        **complaint_summary(c),
        "citizen_email": c.citizen_email, "location_source": c.location_source,
        "location_accuracy_m": c.location_accuracy_m, "ai_error": c.ai_error, "resolved_at": c.resolved_at,
        "duplicate_of": complaint_summary(c.duplicate_of) if c.duplicate_of else None,
        "merged_reports": [complaint_summary(m) for m in merged],
        "evidence": [evidence_out(e) for e in c.evidence],
        "case": case_out(c.case),
        "tasks": [{**task_out(t), **task_permissions(user, t)} for t in c.tasks],
        "agent_runs": [agent_run_out(r) for r in sorted([r for r in runs if r.run_group == latest_group], key=lambda r: r.id)],
        "agent_run_history": len({r.run_group for r in runs}),
        "approvals": [approval_out(a) for a in db.scalars(select(Approval).where(Approval.complaint_id == c.id).order_by(Approval.created_at.desc()))],
        "sla": [sla_out(s) for s in db.scalars(select(SLARecord).where(SLARecord.complaint_id == c.id).order_by(SLARecord.id))],
        "timeline": [notification_out(n) for n in db.scalars(select(Notification).where(
            Notification.complaint_id == c.id, Notification.audience == "citizen").order_by(Notification.created_at))],
        "can_manage": can_manage_complaint(user, c),
        "can_assign": can_assign_tasks(user, c),
    }


@router.patch("/{complaint_id}")
def update_complaint(complaint_id: int, body: ComplaintUpdate, db: Session = Depends(get_db), user: User = Depends(manager)):
    c = _get_for_manage(db, complaint_id, user)
    data = body.model_dump(exclude_unset=True)
    if "jurisdiction_id" in data and user.role != "super_admin":
        raise HTTPException(403, "Only the state administrator can move a complaint to another jurisdiction")
    if data.get("department_id"):
        dept = db.get(Department, data["department_id"])
        target_j = data.get("jurisdiction_id", c.jurisdiction_id)
        if dept is None or (target_j and dept.jurisdiction_id != target_j):
            raise HTTPException(422, "Department does not belong to this complaint's jurisdiction")
    for k, v in data.items():
        setattr(c, k, v)
    if "priority" in data and data["priority"]:
        hours = SLA_HOURS_BY_PRIORITY[data["priority"]]
        c.sla_due_at = as_utc(c.created_at) + timedelta(hours=hours)
        for s in db.scalars(select(SLARecord).where(SLARecord.complaint_id == c.id, SLARecord.task_id.is_(None))):
            if s.status not in ("met", "missed"):
                s.sla_hours, s.due_at, s.status, s.escalation_level = hours, c.sla_due_at, "on_track", 0
    if c.case and c.case.review_status == "pending_review":
        c.case.review_status = "modified"
        c.case.reviewed_by_id, c.case.reviewed_at = user.id, datetime.now(timezone.utc)
    db.commit()
    return complaint_detail(c.id, db, user)


@router.post("/{complaint_id}/reanalyze", status_code=202)
def reanalyze(complaint_id: int, background: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(manager)):
    c = _get_for_manage(db, complaint_id, user)
    if c.ai_status == "processing":
        raise HTTPException(409, "Analysis is already running")
    c.ai_status = "processing"
    db.commit()
    background.add_task(run_pipeline, c.id)
    return {"status": "started"}


def _lead_may_use(db: Session, user: User, c: Complaint, dept: Department) -> bool:
    """A lead may assign their own (or subordinate) bodies' departments, or a parent body's department that
    serves this complaint's area (e.g. a district electricity department for a town complaint)."""
    dept_chain = [j.id for j in ancestors(db, dept.jurisdiction)]
    complaint_chain = [j.id for j in ancestors(db, c.jurisdiction)]
    return user.jurisdiction_id in dept_chain or dept.jurisdiction_id in complaint_chain


@router.post("/{complaint_id}/assign")
def assign(complaint_id: int, body: AssignRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _load(db, complaint_id)
    if not can_assign_tasks(user, c):
        raise HTTPException(403, "Only the lead, an administrator or this department's officer can assign work on this complaint")
    if c.status not in ("under_review", "assigned", "in_progress", "submitted", "analyzing"):
        raise HTTPException(409, f"Cannot assign tasks to a complaint that is {c.status}")
    now = datetime.now(timezone.utc)
    start_seq = max((t.sequence for t in c.tasks), default=0)
    created: list[DepartmentTask] = []
    for i, t in enumerate(body.tasks):
        dept = db.get(Department, t.department_id)
        if dept is None:
            raise HTTPException(422, f"Task {i + 1}: department not found")
        if user.role == "department_officer":
            if dept.id != user.department_id:
                raise HTTPException(403, f"Task {i + 1}: department officers can create tasks only for their own department. "
                                         "Ask the lead to involve another department.")
        elif user.role != "super_admin" and not _lead_may_use(db, user, c, dept):
            raise HTTPException(403, f"Task {i + 1}: department belongs to another jurisdiction")
        if dept.id == c.department_id and c.office_id:
            office_id = c.office_id
        elif user.role == "department_officer" and user.office_id:
            office_id = user.office_id
        else:
            office = office_for_department(db, dept.id, c.latitude, c.longitude)
            office_id = office.id if office else None
        if t.assigned_to_id:
            check_assignee(db, dept.id, office_id, t.assigned_to_id, f"Task {i + 1}")
        task = DepartmentTask(
            complaint_id=c.id, department_id=dept.id, office_id=office_id, title=t.title, description=t.description, priority=t.priority,
            sequence=start_seq + i + 1, ai_generated=t.ai_generated, assigned_to_id=t.assigned_to_id,
            assigned_by_id=user.id, due_at=now + timedelta(hours=t.due_in_hours),
        )
        db.add(task)
        db.flush()
        for d in t.depends_on:
            db.add(TaskDependency(task_id=task.id, depends_on_task_id=created[d].id))
        db.add(SLARecord(complaint_id=c.id, task_id=task.id, sla_hours=t.due_in_hours, due_at=task.due_at))
        created.append(task)

    if c.status in ("submitted", "analyzing", "under_review"):
        c.status = "assigned"
    if not c.department_id:
        c.department_id = created[0].department_id
    if c.case:
        c.case.review_status = "accepted" if all(t.ai_generated for t in body.tasks) else "modified"
        c.case.reviewed_by_id, c.case.reviewed_at = user.id, now
        c.case.review_notes = body.notes

    for dept_id, office_id in {(t.department_id, t.office_id) for t in created}:
        dept_tasks = [t.title for t in created if t.department_id == dept_id and t.office_id == office_id]
        notify_users(db, [u for u in officers_for(db, dept_id, office_id) if u.id != user.id],
                     f"New task(s) for {c.tracking_code}", "; ".join(dept_tasks), c.id)
    for t in created:
        if t.assigned_to_id and t.assigned_to_id != user.id:
            notify_users(db, [db.get(User, t.assigned_to_id)], f"Task given to you: {c.tracking_code}", t.title, c.id)
    dept_names = sorted({db.get(Department, t.department_id).name for t in created})
    notify_citizen(db, c, "Employee task assigned", f"Work on your complaint has been assigned to: {', '.join(dept_names)}.")
    db.commit()
    return complaint_detail(c.id, db, user)


@router.post("/{complaint_id}/reject")
def reject(complaint_id: int, body: RejectRequest, db: Session = Depends(get_db), user: User = Depends(manager)):
    c = _get_for_manage(db, complaint_id, user)
    if c.status in ("closed", "rejected", "duplicate"):
        raise HTTPException(409, f"Complaint is already {c.status}")
    now = datetime.now(timezone.utc)
    db.add(Approval(complaint_id=c.id, approval_type="rejection", requested_by_id=user.id, decided_by_id=user.id,
                    decision="approved", request_notes=body.reason, decision_notes=body.reason, decided_at=now))
    c.status, c.closed_at = "rejected", now
    for t in c.tasks:
        if t.status not in ("completed", "cancelled"):
            t.status = "cancelled"
    if c.case:
        c.case.review_status, c.case.reviewed_by_id, c.case.reviewed_at = "rejected", user.id, now
    notify_citizen(db, c, "Complaint not taken up", f"Reason: {body.reason}")
    db.commit()
    return complaint_detail(c.id, db, user)


@router.post("/{complaint_id}/mark-duplicate")
def mark_duplicate(complaint_id: int, body: DuplicateRequest, db: Session = Depends(get_db), user: User = Depends(manager)):
    c = _get_for_manage(db, complaint_id, user)
    parent = db.get(Complaint, body.duplicate_of_id)
    if parent is None or parent.id == c.id:
        raise HTTPException(422, "Choose a different, existing complaint")
    if parent.status == "duplicate":
        parent = parent.duplicate_of or parent
    if not can_manage_complaint(user, parent):
        raise HTTPException(403, "The original complaint belongs to another jurisdiction")
    if c.status in ("closed", "rejected", "duplicate"):
        raise HTTPException(409, f"Complaint is already {c.status}")
    now = datetime.now(timezone.utc)
    c.duplicate_of_id, c.status, c.closed_at = parent.id, "duplicate", now
    parent.duplicate_count = (parent.duplicate_count or 0) + 1 + (c.duplicate_count or 0)
    for child in db.scalars(select(Complaint).where(Complaint.duplicate_of_id == c.id)):
        child.duplicate_of_id = parent.id
    if c.case:
        c.case.review_status, c.case.reviewed_by_id, c.case.reviewed_at = "accepted", user.id, now
    notify_citizen(db, c, "Merged with an existing complaint",
                   f"The same issue was already reported as {parent.tracking_code}. Work on it will resolve your complaint too. {body.notes}".strip())
    notify_citizen(db, parent, "Another citizen reported this issue", f"{parent.duplicate_count} additional report(s) are now linked.")
    db.commit()
    return complaint_detail(c.id, db, user)


@router.post("/{complaint_id}/closure/request")
def request_closure(complaint_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _load(db, complaint_id)
    if not can_assign_tasks(user, c):
        raise HTTPException(403, "Only the department officer, the lead or an administrator can ask for closure")
    if c.status not in ("assigned", "in_progress"):
        raise HTTPException(409, "Closure can be requested only while work is assigned or in progress")
    open_tasks = [t for t in c.tasks if t.status not in ("completed", "cancelled")]
    if open_tasks:
        raise HTTPException(409, f"{len(open_tasks)} task(s) are still open")
    _create_closure_request(db, c, user, "Closure requested")
    db.commit()
    return complaint_detail(c.id, db, user)


def _create_closure_request(db: Session, c: Complaint, user: User | None, notes: str) -> None:
    if db.scalar(select(Approval.id).where(Approval.complaint_id == c.id, Approval.approval_type == "closure", Approval.decision == "pending")):
        return
    c.status, c.resolved_at = "pending_closure", datetime.now(timezone.utc)
    db.add(Approval(complaint_id=c.id, approval_type="closure", requested_by_id=user.id if user else None, request_notes=notes))
    notify_users(db, leads_for(db, c.jurisdiction_id), f"Closure approval needed: {c.tracking_code}",
                 "All tasks are completed. Please verify the work and approve or reject closure.", c.id)
    notify_citizen(db, c, "Work completed", "The department has reported the work as completed. An official will verify it shortly.")


@router.post("/{complaint_id}/closure/decision")
def closure_decision(complaint_id: int, body: ClosureDecision, db: Session = Depends(get_db), user: User = Depends(manager)):
    c = _get_for_manage(db, complaint_id, user)
    approval = db.scalar(select(Approval).where(Approval.complaint_id == c.id, Approval.approval_type == "closure", Approval.decision == "pending"))
    if approval is None:
        raise HTTPException(409, "There is no pending closure request for this complaint")
    now = datetime.now(timezone.utc)
    approval.decision, approval.decided_by_id, approval.decision_notes, approval.decided_at = body.decision, user.id, body.notes, now
    if body.decision == "approved":
        c.status, c.closed_at = "closed", now
        notify_citizen(db, c, "Complaint resolved and closed", body.notes or "Thank you for reporting. The issue has been verified as resolved.")
        for child in db.scalars(select(Complaint).where(Complaint.duplicate_of_id == c.id)):
            notify_citizen(db, child, "Linked complaint resolved", f"{c.tracking_code} has been resolved and closed.")
    else:
        c.status, c.resolved_at = "in_progress", None
        for t in c.tasks:
            if t.status == "completed":
                t.status, t.completed_at = "in_progress", None
                t.completion_notes = f"[Reopened: {body.notes}] {t.completion_notes}".strip()
        for dept_id in {t.department_id for t in c.tasks}:
            notify_users(db, officers_for(db, dept_id), f"Closure rejected: {c.tracking_code}", body.notes or "Work needs to be redone.", c.id)
        notify_citizen(db, c, "Work re-opened", "The official review found the work incomplete; the department will continue.")
    db.commit()
    return complaint_detail(c.id, db, user)
