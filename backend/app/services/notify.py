"""Notification helpers. Citizen notifications form the public timeline on the tracking page;
official notifications go to the users responsible for a jurisdiction / department."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Jurisdiction, Complaint, Notification, User


def notify_citizen(db: Session, complaint: Complaint, title: str, message: str) -> None:
    db.add(Notification(audience="citizen", complaint_id=complaint.id, title=title, message=message))


def notify_users(db: Session, users: list[User], title: str, message: str, complaint_id: int | None = None) -> None:
    for u in users:
        db.add(Notification(audience="official", user_id=u.id, complaint_id=complaint_id, title=title, message=message))


def leads_for(db: Session, jurisdiction_id: int | None) -> list[User]:
    stmt = select(User).where(User.is_active.is_(True))
    if jurisdiction_id:  # leads of the place and of the bodies above it (e.g. the district)
        from .routing import ancestors

        ids = [j.id for j in ancestors(db, db.get(Jurisdiction, jurisdiction_id))] or [jurisdiction_id]
        stmt = stmt.where(User.role == "jurisdiction_lead", User.jurisdiction_id.in_(ids))
    else:  # unrouted complaints go to state administrators
        stmt = stmt.where(User.role == "super_admin")
    return list(db.scalars(stmt))


def officers_for(db: Session, department_id: int | None, office_id: int | None = None) -> list[User]:
    """Officers and supervisors of a department. With an office, only that office's and department-wide ones.
    Field staff are told only about the tasks given to them."""
    if not department_id:
        return []
    stmt = select(User).where(User.is_active.is_(True), User.role.in_(("department_officer", "supervisor")),
                              User.department_id == department_id)
    if office_id:
        stmt = stmt.where((User.office_id == office_id) | User.office_id.is_(None))
    return list(db.scalars(stmt))


def admins(db: Session) -> list[User]:
    return list(db.scalars(select(User).where(User.is_active.is_(True), User.role == "super_admin")))
