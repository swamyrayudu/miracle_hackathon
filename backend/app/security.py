"""Password hashing, JWT tokens and role-based access helpers for officials."""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import ASSIGNABLE_ROLES, DEPT_ROLES, Complaint, Department, DepartmentTask, Jurisdiction, User

settings = get_settings()
bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account disabled or not found")
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this action")
        return user

    return checker


# ---- data scoping -------------------------------------------------------------
# super_admin        -> everything
# jurisdiction_lead  -> complaints in their jurisdiction and the bodies under it (a district lead sees its
#                       municipalities and mandals)
# department_officer -> complaints routed to their department; staff tied to an office only see that
#                       office's complaints (plus department-level ones), and tasks for their department/office.
#                       Manages those complaints: creates tasks for the department and gives them to staff.
# supervisor         -> same view as the department officer, read-only (monitors tasks and staff)
# field_staff        -> only the tasks given to them and those tasks' complaints; updates and completes them

def in_jurisdiction_tree(column, jurisdiction_id: int | None):
    child = select(Jurisdiction.id).where(Jurisdiction.parent_id == jurisdiction_id)
    grandchild = select(Jurisdiction.id).where(Jurisdiction.parent_id.in_(child))
    return (column == jurisdiction_id) | column.in_(child) | column.in_(grandchild)


def officer_task_filter(user: User):
    if user.role == "field_staff":
        return DepartmentTask.assigned_to_id == user.id
    cond = DepartmentTask.department_id == user.department_id
    if user.office_id:
        cond = cond & ((DepartmentTask.office_id == user.office_id) | DepartmentTask.office_id.is_(None))
    return cond


def scope_complaints(stmt: Select, user: User) -> Select:
    if user.role == "super_admin":
        return stmt
    if user.role == "jurisdiction_lead":
        # complaints located in the lead's area, plus those handled by a department of the lead's area
        own_depts = select(Department.id).where(in_jurisdiction_tree(Department.jurisdiction_id, user.jurisdiction_id))
        return stmt.where(in_jurisdiction_tree(Complaint.jurisdiction_id, user.jurisdiction_id) | Complaint.department_id.in_(own_depts))
    task_subq = select(DepartmentTask.complaint_id).where(officer_task_filter(user))
    if user.role == "field_staff":
        return stmt.where(Complaint.id.in_(task_subq))
    if user.office_id:
        own = (Complaint.office_id == user.office_id) | (
            (Complaint.department_id == user.department_id) & Complaint.office_id.is_(None))
    else:
        own = Complaint.department_id == user.department_id
    return stmt.where(own | Complaint.id.in_(task_subq))


def _jurisdiction_chain(j) -> list[int]:
    ids = []
    while j is not None and len(ids) < 5:
        ids.append(j.id)
        j = j.parent
    return ids


def lead_covers(user: User, complaint: Complaint) -> bool:
    if user.jurisdiction_id is None:
        return False
    dept_jur = complaint.department.jurisdiction if complaint.department else None
    return user.jurisdiction_id in _jurisdiction_chain(complaint.jurisdiction) + _jurisdiction_chain(dept_jur)


def officer_covers_task(user: User, task: DepartmentTask) -> bool:
    if user.role == "field_staff":
        return task.assigned_to_id == user.id
    if task.department_id != user.department_id:
        return False
    return not user.office_id or task.office_id in (None, user.office_id)


def can_view_complaint(user: User, complaint: Complaint) -> bool:
    if user.role == "super_admin":
        return True
    if user.role == "jurisdiction_lead":
        return lead_covers(user, complaint)
    if user.role != "field_staff" and in_department_scope(user, complaint):
        return True
    return any(officer_covers_task(user, t) for t in complaint.tasks)


def in_department_scope(user: User, complaint: Complaint) -> bool:
    """The complaint is routed to the user's department (and to their office, or to no particular office)."""
    return (user.role in DEPT_ROLES and user.department_id is not None and complaint.department_id == user.department_id
            and (not user.office_id or complaint.office_id in (None, user.office_id)))


def can_manage_complaint(user: User, complaint: Complaint) -> bool:
    """Assigning, approving and rejecting are lead / admin decisions."""
    if user.role == "super_admin":
        return True
    return user.role == "jurisdiction_lead" and lead_covers(user, complaint)


def can_assign_tasks(user: User, complaint: Complaint) -> bool:
    """Leads and admins plan work for any department; a department officer for their own department."""
    return can_manage_complaint(user, complaint) or (user.role == "department_officer" and in_department_scope(user, complaint))


def can_update_task(user: User, task: DepartmentTask) -> bool:
    """Start, block or complete a task, add notes and completion photos. Supervisors only watch."""
    if user.role == "super_admin":
        return True
    if user.role == "jurisdiction_lead":
        return lead_covers(user, task.complaint)
    if user.role in ("department_officer", "field_staff"):
        return officer_covers_task(user, task)
    return False


def can_reassign_task(user: User, task: DepartmentTask) -> bool:
    """Give a task to a staff member, or cancel it."""
    if user.role in ("super_admin", "jurisdiction_lead"):
        return can_update_task(user, task)
    return user.role == "department_officer" and officer_covers_task(user, task)


def task_permissions(user: User, task: DepartmentTask) -> dict:
    return {"can_update": can_update_task(user, task), "can_reassign": can_reassign_task(user, task)}


def check_assignee(db: Session, department_id: int, office_id: int | None, assignee_id: int, label: str = "") -> User:
    """A task can go to an active department officer or field staff member of the task's department and office."""
    from fastapi import HTTPException as _E
    u = db.get(User, assignee_id)
    prefix = f"{label}: " if label else ""
    if u is None or not u.is_active:
        raise _E(422, f"{prefix}that staff account does not exist or is disabled")
    if u.department_id != department_id or u.role not in ASSIGNABLE_ROLES:
        raise _E(422, f"{prefix}{u.full_name} is not a department officer or field staff member of this department")
    if office_id and u.office_id and u.office_id != office_id:
        raise _E(422, f"{prefix}{u.full_name} works at another office of this department")
    return u
