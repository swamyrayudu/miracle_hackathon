"""User accounts for government staff, managed by the state administrator.

Each account gets one role and the place it works for: a district or local body, and for department staff a
department and optionally one office of it. These decide what the person sees after signing in."""
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Department, DepartmentTask, Jurisdiction, Office, User
from ..schemas import iso, user_out
from ..security import hash_password, require_roles
from ..services.routing import ancestors, level_of

router = APIRouter(prefix="/api/admin/users", tags=["user management"])
admin = require_roles("super_admin")
Role = Literal["super_admin", "jurisdiction_lead", "department_officer", "supervisor", "field_staff"]


def _check_password(v: str) -> str:
    if len(v) < 8 or not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
        raise ValueError("use at least 8 characters with letters and numbers")
    return v


class UserIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=160)
    phone: str = Field(default="", max_length=32)
    designation: str = Field(default="", max_length=120)
    role: Role
    jurisdiction_id: int | None = None
    department_id: int | None = None
    office_id: int | None = None
    password: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("enter a valid email address")
        return v

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _check_password(v)


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, min_length=5, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    designation: str | None = Field(default=None, max_length=120)
    role: Role | None = None
    jurisdiction_id: int | None = None
    department_id: int | None = None
    office_id: int | None = None
    is_active: bool | None = None

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str | None) -> str | None:
        return UserIn.check_email(v) if v is not None else v


class PasswordIn(BaseModel):
    password: str = Field(max_length=200)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _check_password(v)


def _account(u: User) -> dict:
    return {**user_out(u), "is_active": u.is_active, "last_login_at": iso(u.last_login_at), "created_at": iso(u.created_at)}


def _resolve_scope(db: Session, role: str, jurisdiction_id: int | None, department_id: int | None,
                   office_id: int | None) -> tuple[int | None, int | None, int | None]:
    """Check the place / department / office for a role and return the values to store."""
    if role == "super_admin":
        return None, None, None
    jur = db.get(Jurisdiction, jurisdiction_id) if jurisdiction_id else None
    if jurisdiction_id and jur is None:
        raise HTTPException(422, "Choose an existing district, municipality or mandal")
    if role == "jurisdiction_lead":
        if jur is None:
            raise HTTPException(422, "A lead must be given the district, municipality or mandal they lead")
        return jur.id, None, None

    dept = db.get(Department, department_id) if department_id else None
    if dept is None:
        raise HTTPException(422, "Department staff must be given a department")
    if jur is None:
        jur = dept.jurisdiction
    elif dept.jurisdiction_id not in [j.id for j in ancestors(db, jur)]:
        raise HTTPException(422, f"{dept.name} does not serve {jur.name}. Choose a department of {jur.name} "
                                 "or of the district above it.")
    if office_id:
        office = db.get(Office, office_id)
        if office is None or office.department_id != dept.id:
            raise HTTPException(422, f"That office is not part of {dept.name}")
    return jur.id, dept.id, office_id or None


def _email_taken(db: Session, email: str, except_id: int | None = None) -> bool:
    stmt = select(User.id).where(func.lower(User.email) == email.lower())
    if except_id:
        stmt = stmt.where(User.id != except_id)
    return db.scalar(stmt) is not None


@router.get("/options")
def options(db: Session = Depends(get_db), _: User = Depends(admin)):
    """Places, departments and offices to choose from when creating an account."""
    jurs = db.scalars(select(Jurisdiction).order_by(Jurisdiction.name)).all()
    return {
        "jurisdictions": [{"id": j.id, "name": j.name, "code": j.code, "body_type": j.body_type, "parent_id": j.parent_id,
                           "level": level_of(j)} for j in jurs],
        "departments": [{"id": d.id, "name": d.name, "code": d.code, "category": d.category, "jurisdiction_id": d.jurisdiction_id}
                        for d in db.scalars(select(Department).order_by(Department.code))],
        "offices": [{"id": o.id, "name": o.name, "department_id": o.department_id}
                    for o in db.scalars(select(Office).order_by(Office.name))],
    }


@router.get("")
def list_users(role: str | None = None, jurisdiction_id: int | None = None, department_id: int | None = None,
               q: str | None = None, active: bool | None = None, db: Session = Depends(get_db), _: User = Depends(admin)):
    stmt = select(User).order_by(User.role, User.full_name)
    if role:
        stmt = stmt.where(User.role == role)
    if jurisdiction_id:
        stmt = stmt.where(User.jurisdiction_id == jurisdiction_id)
    if department_id:
        stmt = stmt.where(User.department_id == department_id)
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(func.lower(User.full_name).like(like) | func.lower(User.email).like(like)
                          | func.lower(User.designation).like(like))
    return [_account(u) for u in db.scalars(stmt.limit(1000))]


@router.post("", status_code=201)
def create_user(body: UserIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    if _email_taken(db, body.email):
        raise HTTPException(409, "An account with this email already exists")
    jid, did, oid = _resolve_scope(db, body.role, body.jurisdiction_id, body.department_id, body.office_id)
    u = User(email=body.email, full_name=body.full_name.strip(), phone=body.phone.strip(), designation=body.designation.strip(),
             role=body.role, jurisdiction_id=jid, department_id=did, office_id=oid,
             password_hash=hash_password(body.password), is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return _account(u)


def _active_admins(db: Session, except_id: int) -> int:
    return db.scalar(select(func.count()).select_from(User).where(
        User.role == "super_admin", User.is_active.is_(True), User.id != except_id)) or 0


@router.patch("/{uid}")
def update_user(uid: int, body: UserPatch, db: Session = Depends(get_db), me: User = Depends(admin)):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "Account not found")
    data = body.model_dump(exclude_unset=True)
    if u.id == me.id and (data.get("is_active") is False or data.get("role", "super_admin") != "super_admin"):
        raise HTTPException(409, "You cannot disable your own account or remove your own administrator role")
    losing_admin = u.role == "super_admin" and (data.get("is_active") is False or data.get("role", "super_admin") != "super_admin")
    if losing_admin and _active_admins(db, u.id) == 0:
        raise HTTPException(409, "Keep at least one active state administrator")
    if "email" in data and data["email"] and _email_taken(db, data["email"], u.id):
        raise HTTPException(409, "An account with this email already exists")

    if {"role", "jurisdiction_id", "department_id", "office_id"} & data.keys():
        role = data.get("role", u.role)
        old_dept = u.department_id
        u.jurisdiction_id, u.department_id, u.office_id = _resolve_scope(
            db, role, data.get("jurisdiction_id", u.jurisdiction_id), data.get("department_id", u.department_id),
            data.get("office_id", u.office_id))
        u.role = role
        if old_dept and old_dept != u.department_id:
            # open tasks stay with the old department, not with someone who has moved on
            for t in db.scalars(select(DepartmentTask).where(DepartmentTask.assigned_to_id == u.id,
                                                             DepartmentTask.status.in_(("pending", "in_progress", "blocked")))):
                t.assigned_to_id = None
    for field in ("full_name", "email", "phone", "designation", "is_active"):
        if field in data and data[field] is not None:
            setattr(u, field, data[field].strip() if isinstance(data[field], str) else data[field])
    if data.get("is_active") is False:
        for t in db.scalars(select(DepartmentTask).where(DepartmentTask.assigned_to_id == u.id,
                                                         DepartmentTask.status.in_(("pending", "in_progress", "blocked")))):
            t.assigned_to_id = None
    db.commit()
    db.refresh(u)
    return _account(u)


@router.post("/{uid}/password")
def set_password(uid: int, body: PasswordIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "Account not found")
    u.password_hash = hash_password(body.password)
    db.commit()
    return {"ok": True}
