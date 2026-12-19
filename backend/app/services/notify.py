"""Notification helpers. Citizen notifications form the public timeline on the tracking page;
official notifications go to the users responsible for a jurisdiction / department."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Complaint, Notification, User


def notify_citizen(db: Session, complaint: Complaint, title: str, message: str) -> None:
    db.add(Notification(audience="citizen", complaint_id=complaint.id, title=title, message=message))


def notify_users(db: Session, users: list[User], title: str, message: str, complaint_id: int | None = None) -> None:
    for u in users:
        db.add(Notification(audience="official", user_id=u.id, complaint_id=complaint_id, title=title, message=message))


def leads_for(db: Session, jurisdiction_id: int | None) -> list[User]:
    stmt = select(User).where(User.is_active.is_(True))
    if jurisdiction_id:
        stmt = stmt.where(User.role == "jurisdiction_lead", User.jurisdiction_id == jurisdiction_id)
    else:  # unrouted complaints go to state administrators
        stmt = stmt.where(User.role == "super_admin")
    return list(db.scalars(stmt))


def officers_for(db: Session, department_id: int | None) -> list[User]:
    if not department_id:
        return []
    return list(db.scalars(select(User).where(
        User.is_active.is_(True), User.role == "department_officer", User.department_id == department_id
    )))
