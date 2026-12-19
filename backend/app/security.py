"""Password hashing, JWT tokens and role-based access helpers for officials."""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import Complaint, DepartmentTask, User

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
# jurisdiction_lead  -> complaints in their jurisdiction (e.g. all of Kakinada)
# department_officer -> complaints routed to their department or with a task for their department

def scope_complaints(stmt: Select, user: User) -> Select:
    if user.role == "super_admin":
        return stmt
    if user.role == "jurisdiction_lead":
        return stmt.where(Complaint.jurisdiction_id == user.jurisdiction_id)
    task_subq = DepartmentTask.__table__.select().with_only_columns(DepartmentTask.complaint_id).where(
        DepartmentTask.department_id == user.department_id
    )
    return stmt.where((Complaint.department_id == user.department_id) | (Complaint.id.in_(task_subq)))


def can_view_complaint(user: User, complaint: Complaint) -> bool:
    if user.role == "super_admin":
        return True
    if user.role == "jurisdiction_lead":
        return complaint.jurisdiction_id == user.jurisdiction_id
    if complaint.department_id == user.department_id:
        return True
    return any(t.department_id == user.department_id for t in complaint.tasks)


def can_manage_complaint(user: User, complaint: Complaint) -> bool:
    """Assigning, approving and rejecting are lead / admin decisions."""
    if user.role == "super_admin":
        return True
    return user.role == "jurisdiction_lead" and complaint.jurisdiction_id == user.jurisdiction_id
