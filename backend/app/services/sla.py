"""SLA Monitoring Agent: deadline tracking, overdue detection and escalation recommendations.
Escalation is a *recommendation* plus notifications; officials decide what to do."""
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AgentRun, SLARecord, User
from .notify import leads_for, notify_users, officers_for

FINAL = ("met", "missed")
ESCALATION_TEXT = {
    1: "Deadline crossed. Recommend the department head prioritise this today and update the citizen.",
    2: "Overdue by more than 50% of the allowed time. Recommend escalation to the jurisdiction lead / commissioner.",
    3: "Overdue by more than twice the allowed time. Recommend escalation to the state administrator and a written explanation.",
}


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _super_admins(db: Session) -> list[User]:
    return list(db.scalars(select(User).where(User.role == "super_admin", User.is_active.is_(True))))


def run_sla_check(db: Session) -> dict:
    started = time.perf_counter()
    now = datetime.now(timezone.utc)
    counts = {"checked": 0, "on_track": 0, "at_risk": 0, "breached": 0, "newly_breached": 0, "escalated": 0, "closed_out": 0}
    records = list(db.scalars(select(SLARecord).where(SLARecord.status.notin_(FINAL))))
    for s in records:
        counts["checked"] += 1
        c = s.complaint
        due = as_utc(s.due_at)
        s.last_checked_at = now

        # finished?
        finished_at = None
        if s.task_id:
            t = s.task
            if t and t.status in ("completed", "cancelled"):
                finished_at = as_utc(t.completed_at) or now
        elif c.status in ("closed", "rejected", "duplicate"):
            finished_at = as_utc(c.closed_at) or now
        if finished_at:
            s.status = "met" if finished_at <= due else "missed"
            s.met_at = finished_at
            counts["closed_out"] += 1
            continue

        window = max(s.sla_hours * 3600, 1)
        remaining = (due - now).total_seconds()
        if remaining < 0:
            overdue_ratio = -remaining / window
            level = 3 if overdue_ratio > 1 else 2 if overdue_ratio > 0.5 else 1
            if s.status != "breached":
                s.status, s.breached_at = "breached", now
                counts["newly_breached"] += 1
            if level > s.escalation_level:
                s.escalation_level = level
                s.recommendation = ESCALATION_TEXT[level]
                counts["escalated"] += 1
                what = f"task '{s.task.title}'" if s.task_id and s.task else f"complaint {c.tracking_code}"
                dept_id = s.task.department_id if s.task_id and s.task else c.department_id
                targets = {1: officers_for(db, dept_id) + leads_for(db, c.jurisdiction_id),
                           2: leads_for(db, c.jurisdiction_id) + _super_admins(db),
                           3: _super_admins(db)}[level]
                notify_users(db, list({u.id: u for u in targets}.values()),
                             f"SLA breach (level {level}): {c.tracking_code}", f"The {what} is overdue. {ESCALATION_TEXT[level]}", c.id)
            counts["breached"] += 1
        elif remaining < 0.25 * window:
            if s.status != "at_risk":
                s.status = "at_risk"
                s.recommendation = "Less than 25% of the allowed time remains. Recommend confirming progress with the field team."
                dept_id = s.task.department_id if s.task_id and s.task else c.department_id
                notify_users(db, officers_for(db, dept_id), f"SLA at risk: {c.tracking_code}", s.recommendation, c.id)
            counts["at_risk"] += 1
        else:
            s.status = "on_track"
            counts["on_track"] += 1

    db.add(AgentRun(agent_name="sla", run_group=uuid.uuid4().hex[:12], status="success", mode="heuristic",
                    input_summary={"open_sla_records": len(records)}, output=counts,
                    duration_ms=int((time.perf_counter() - started) * 1000)))
    db.commit()
    return counts
