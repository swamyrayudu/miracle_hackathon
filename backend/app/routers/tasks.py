"""Department task tracking."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import Complaint, DepartmentTask, Evidence, User
from ..schemas import TaskUpdate, complaint_summary, evidence_out, task_out
from ..security import (can_reassign_task, can_update_task, check_assignee, get_current_user, in_jurisdiction_tree,
                        officer_task_filter, task_permissions)
from ..services import storage
from ..services.notify import notify_citizen, notify_users
from .complaints import _create_closure_request

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _scoped(stmt, user: User):
    if user.role == "super_admin":
        return stmt
    if user.role == "jurisdiction_lead":
        return stmt.join(Complaint, Complaint.id == DepartmentTask.complaint_id).where(
            in_jurisdiction_tree(Complaint.jurisdiction_id, user.jurisdiction_id))
    return stmt.where(officer_task_filter(user))


@router.get("")
def list_tasks(status: str | None = None, department_id: int | None = None, complaint_id: int | None = None,
               mine: bool = False, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = _scoped(select(DepartmentTask), user)
    if status == "open":
        stmt = stmt.where(DepartmentTask.status.in_(("pending", "in_progress", "blocked")))
    elif status:
        stmt = stmt.where(DepartmentTask.status == status)
    if department_id:
        stmt = stmt.where(DepartmentTask.department_id == department_id)
    if complaint_id:
        stmt = stmt.where(DepartmentTask.complaint_id == complaint_id)
    if mine:
        stmt = stmt.where(DepartmentTask.assigned_to_id == user.id)
    rows = db.scalars(stmt.options(selectinload(DepartmentTask.dependencies), selectinload(DepartmentTask.complaint).selectinload(Complaint.evidence))
                      .order_by(DepartmentTask.due_at.asc().nulls_last()).limit(500)).all()
    now = datetime.now(timezone.utc)
    out = []
    for t in rows:
        due = t.due_at if (t.due_at is None or t.due_at.tzinfo) else t.due_at.replace(tzinfo=timezone.utc)
        out.append({**task_out(t), **task_permissions(user, t), "complaint": complaint_summary(t.complaint),
                    "is_overdue": bool(due and due < now and t.status not in ("completed", "cancelled"))})
    return out


@router.patch("/{task_id}")
def update_task(task_id: int, body: TaskUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = db.get(DepartmentTask, task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    reassigning = body.assigned_to_id is not None
    cancelling = body.status == "cancelled"
    if (reassigning or cancelling) and not can_reassign_task(user, task):
        raise HTTPException(403, "Only the department officer or the lead can give a task to someone or cancel it")
    if (body.status or body.completion_notes is not None) and not can_update_task(user, task):
        raise HTTPException(403, "You can only update tasks given to you or your department" if user.role != "supervisor"
                            else "Supervisors can monitor tasks but not change them")
    c = task.complaint
    if c.status in ("closed", "rejected", "duplicate"):
        raise HTTPException(409, f"Complaint is {c.status}; tasks can no longer change")
    now = datetime.now(timezone.utc)

    if reassigning:
        if body.assigned_to_id == 0:
            task.assigned_to_id = None
        elif body.assigned_to_id != task.assigned_to_id:
            assignee = check_assignee(db, task.department_id, task.office_id, body.assigned_to_id)
            task.assigned_to_id = assignee.id
            if assignee.id != user.id:
                notify_users(db, [assignee], f"Task given to you: {c.tracking_code}", task.title, c.id)
    if body.completion_notes is not None:
        task.completion_notes = body.completion_notes

    if body.status and body.status != task.status:
        if body.status in ("in_progress", "completed"):
            blocking = [d.depends_on for d in task.dependencies if d.depends_on.status not in ("completed", "cancelled")]
            if blocking:
                names = ", ".join(f"'{b.title}' ({b.department.code})" for b in blocking)
                raise HTTPException(409, f"Waiting for dependent task(s) to finish first: {names}")
        if body.status == "completed" and not (task.completion_notes or "").strip():
            raise HTTPException(422, "Add completion notes describing the work done")
        task.status = body.status
        if body.status == "in_progress" and not task.started_at:
            task.started_at = now
        if body.status == "completed":
            task.completed_at = now
            notify_citizen(db, c, "Progress update", f"{task.department.name} completed: {task.title}")
        if body.status == "in_progress" and c.status == "assigned":
            c.status = "in_progress"
            notify_citizen(db, c, "Work started", f"{task.department.name} has started work on your complaint.")

    db.flush()
    active = [t for t in c.tasks if t.status != "cancelled"]
    if active and all(t.status == "completed" for t in active) and c.status in ("assigned", "in_progress"):
        _create_closure_request(db, c, user, "All department tasks completed")
    db.commit()
    db.refresh(task)
    return {**task_out(task), **task_permissions(user, task)}


@router.post("/{task_id}/evidence", status_code=201)
async def upload_completion_photo(task_id: int, photo: UploadFile = File(...), db: Session = Depends(get_db),
                                  user: User = Depends(get_current_user)):
    task = db.get(DepartmentTask, task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    if not can_update_task(user, task):
        raise HTTPException(403, "You can only add photos to tasks given to you or your department")
    raw, _ = await storage.read_upload(photo, storage.IMAGE_TYPES)
    data = storage.normalize_image(raw)
    stored = await run_in_threadpool(storage.store_bytes, data, photo.filename or "completion.jpg", "image/jpeg",
                                     f"complaints/{task.complaint.tracking_code}/completion")
    ev = Evidence(complaint_id=task.complaint_id, kind="completion_photo", url=stored.url, storage_provider=stored.provider,
                  storage_key=stored.key, filename=photo.filename or "", content_type="image/jpeg",
                  size_bytes=stored.size_bytes, uploaded_by_id=user.id, ai_analysis={"task_id": task.id})
    db.add(ev)
    db.commit()
    return evidence_out(ev)
