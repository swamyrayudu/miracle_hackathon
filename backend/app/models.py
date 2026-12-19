"""Database tables.

Hierarchy:  Jurisdiction (district, municipal corporation, municipality, mandal; nested with parent_id)
            ->  Departments (Roads, Water, ...)  ->  Offices (location + official service-area boundary)  ->  Officers.
Wards and villages are AdminAreas inside a jurisdiction. Boundaries are GeoJSON Polygon / MultiPolygon geometries.
Citizens do NOT have accounts: complaints are filed through the public link and tracked by code + phone.
AI output (InvestigationCase, AgentRun) is kept separate from official decisions (DepartmentTask, Approval).
"""
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
# Note: departments are no longer unique per (jurisdiction, category): a district can have several road
# departments (R&B, Panchayat Raj, municipal engineering); offices and their service areas decide routing.
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---- enumerations (stored as strings for portability) ------------------------
CATEGORIES = ["roads", "water", "electricity", "sanitation", "drainage", "construction", "public_services"]
CATEGORY_LABELS = {
    "roads": "Roads",
    "water": "Water Supply",
    "electricity": "Electricity",
    "sanitation": "Sanitation",
    "drainage": "Drainage",
    "construction": "Construction & Town Planning",
    "public_services": "Other / Public Services",
}
PRIORITIES = ["low", "medium", "high", "critical"]
SLA_HOURS_BY_PRIORITY = {"critical": 24, "high": 72, "medium": 168, "low": 336}
ROLES = ["super_admin", "jurisdiction_lead", "department_officer", "supervisor", "field_staff"]
# Roles that belong to one department (and optionally one office of it).
DEPT_ROLES = ("department_officer", "supervisor", "field_staff")
# Roles a department task can be given to.
ASSIGNABLE_ROLES = ("department_officer", "field_staff")
# When no routing-enabled office exists for a category, offices of these categories may take it.
CATEGORY_FALLBACK = {"drainage": ["sanitation"], "sanitation": ["drainage"]}
JURISDICTION_KINDS = {  # body_type -> level used when describing a location
    "District": "district", "Mandal": "mandal", "Revenue Division": "district",
}
ROUTING_STATUSES = ["office", "department", "manual_review", "admin"]
COMPLAINT_STATUSES = [
    "submitted",      # just filed
    "analyzing",      # AI agents running
    "under_review",   # AI report ready, waiting for the jurisdiction lead
    "assigned",       # tasks assigned to departments
    "in_progress",    # department working
    "pending_closure",  # department says done, waiting for official approval
    "closed",         # approved closure
    "rejected",       # invalid / not actionable
    "duplicate",      # merged into another complaint
]
TASK_STATUSES = ["pending", "in_progress", "blocked", "completed", "cancelled"]


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Jurisdiction(TimestampMixin, Base):
    __tablename__ = "jurisdictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    district: Mapped[str] = mapped_column(String(120), default="")
    body_type: Mapped[str] = mapped_column(String(60), default="Municipal Corporation")
    # Centre and radius are optional: bodies imported from Excel have none until the admin places them.
    center_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    center_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    radius_km: Mapped[float] = mapped_column(Float, default=8.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("jurisdictions.id", ondelete="SET NULL"), index=True)
    boundary: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # official boundary (GeoJSON geometry)
    source: Mapped[str] = mapped_column(String(16), default="seed")  # seed | excel | map

    departments: Mapped[list["Department"]] = relationship(back_populates="jurisdiction", order_by="Department.code")
    parent: Mapped["Jurisdiction | None"] = relationship(remote_side="Jurisdiction.id")


class Department(TimestampMixin, Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    jurisdiction_id: Mapped[int] = mapped_column(ForeignKey("jurisdictions.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True)  # e.g. KKD-RD
    name: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(32), index=True)
    head_name: Mapped[str] = mapped_column(String(120), default="")
    contact_phone: Mapped[str] = mapped_column(String(32), default="")
    contact_email: Mapped[str] = mapped_column(String(160), default="")
    source: Mapped[str] = mapped_column(String(16), default="seed")

    jurisdiction: Mapped[Jurisdiction] = relationship(back_populates="departments")
    offices: Mapped[list["Office"]] = relationship(back_populates="department", order_by="Office.name")


class AdminArea(TimestampMixin, Base):
    """Ward (inside a municipality) or village (inside a mandal). Used to describe where a complaint is."""

    __tablename__ = "admin_areas"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="ward", index=True)  # ward | village
    name: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(40), default="")
    jurisdiction_id: Mapped[int | None] = mapped_column(ForeignKey("jurisdictions.id", ondelete="CASCADE"), index=True)
    boundary: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="excel")

    jurisdiction: Mapped[Jurisdiction | None] = relationship()


class Office(TimestampMixin, Base):
    """A department office (e.g. an electricity section office). Complaints whose location falls inside its
    service area are routed to it - but only once the admin has verified its location and enabled routing."""

    __tablename__ = "offices"

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40), default="")
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(400), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    service_area: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # GeoJSON Polygon / MultiPolygon
    area_id: Mapped[int | None] = mapped_column(ForeignKey("admin_areas.id", ondelete="SET NULL"), index=True)
    location_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    routing_enabled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(16), default="map")  # excel | map
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    department: Mapped[Department] = relationship(back_populates="offices")
    area: Mapped[AdminArea | None] = relationship()


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(32), default="")
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(32), index=True)
    designation: Mapped[str] = mapped_column(String(120), default="")
    jurisdiction_id: Mapped[int | None] = mapped_column(ForeignKey("jurisdictions.id", ondelete="SET NULL"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    # Officers tied to an office only see that office's complaints; without one they see the whole department.
    office_id: Mapped[int | None] = mapped_column(ForeignKey("offices.id", ondelete="SET NULL"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    jurisdiction: Mapped[Jurisdiction | None] = relationship()
    department: Mapped[Department | None] = relationship()
    office: Mapped[Office | None] = relationship()


class Complaint(TimestampMixin, Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(primary_key=True)
    tracking_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)

    # Citizen (no account)
    citizen_name: Mapped[str] = mapped_column(String(120))
    citizen_phone: Mapped[str] = mapped_column(String(20), index=True)
    citizen_email: Mapped[str] = mapped_column(String(160), default="")

    title: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    citizen_category: Mapped[str | None] = mapped_column(String(32))
    category: Mapped[str | None] = mapped_column(String(32), index=True)
    priority: Mapped[str] = mapped_column(String(16), default="medium", index=True)
    status: Mapped[str] = mapped_column(String(24), default="submitted", index=True)

    # Location
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    location_accuracy_m: Mapped[float | None] = mapped_column(Float)
    location_source: Mapped[str] = mapped_column(String(16), default="gps")  # gps | photo_exif | manual
    address: Mapped[str] = mapped_column(String(300), default="")
    landmark: Mapped[str] = mapped_column(String(200), default="")

    # Routing
    jurisdiction_id: Mapped[int | None] = mapped_column(ForeignKey("jurisdictions.id", ondelete="SET NULL"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id", ondelete="SET NULL"), index=True)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)  # how many reports were merged into this one
    office_id: Mapped[int | None] = mapped_column(ForeignKey("offices.id", ondelete="SET NULL"), index=True)
    # office = matched a service area; department = department-level (office routing not set up yet);
    # manual_review = waiting for the state administrator; admin = routed by hand
    routing_status: Mapped[str] = mapped_column(String(24), default="", index=True)
    location_info: Mapped[dict] = mapped_column(JSONType, default=dict)  # district / municipality / mandal / ward names

    # AI processing state
    ai_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | processing | completed | failed
    ai_error: Mapped[str] = mapped_column(Text, default="")

    source: Mapped[str] = mapped_column(String(16), default="web")
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    jurisdiction: Mapped[Jurisdiction | None] = relationship()
    department: Mapped[Department | None] = relationship()
    office: Mapped[Office | None] = relationship()
    duplicate_of: Mapped["Complaint | None"] = relationship(remote_side="Complaint.id")
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="complaint", order_by="Evidence.id", cascade="all, delete-orphan")
    case: Mapped["InvestigationCase | None"] = relationship(back_populates="complaint", uselist=False, cascade="all, delete-orphan")
    tasks: Mapped[list["DepartmentTask"]] = relationship(back_populates="complaint", order_by="DepartmentTask.sequence", cascade="all, delete-orphan")


class InvestigationCase(TimestampMixin, Base):
    """The AI-generated investigation report. Recommendations only - never an official decision."""

    __tablename__ = "investigation_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), unique=True, index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    ai_category: Mapped[str | None] = mapped_column(String(32))
    ai_priority: Mapped[str | None] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    severity_score: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    recommended_department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    report: Mapped[dict] = mapped_column(JSONType, default=dict)  # full structured report from every agent
    recommended_tasks: Mapped[list] = mapped_column(JSONType, default=list)
    mode: Mapped[str] = mapped_column(String(16), default="heuristic")  # llm | heuristic | mixed
    version: Mapped[int] = mapped_column(Integer, default=1)

    review_status: Mapped[str] = mapped_column(String(16), default="pending_review")  # pending_review | accepted | modified | rejected
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    complaint: Mapped[Complaint] = relationship(back_populates="case")
    recommended_department: Mapped[Department | None] = relationship()
    reviewed_by: Mapped[User | None] = relationship()


class Evidence(TimestampMixin, Base):
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24), default="photo")  # photo | document | completion_photo
    url: Mapped[str] = mapped_column(String(600))
    storage_provider: Mapped[str] = mapped_column(String(16), default="local")
    storage_key: Mapped[str] = mapped_column(String(300), default="")
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_type: Mapped[str] = mapped_column(String(80), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    exif_lat: Mapped[float | None] = mapped_column(Float)
    exif_lng: Mapped[float | None] = mapped_column(Float)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ai_analysis: Mapped[dict] = mapped_column(JSONType, default=dict)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    complaint: Mapped[Complaint] = relationship(back_populates="evidence")


class AgentRun(TimestampMixin, Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("investigation_cases.id", ondelete="CASCADE"), index=True)
    run_group: Mapped[str] = mapped_column(String(40), default="", index=True)  # one id per orchestrator run
    agent_name: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(16), default="success")  # success | failed | skipped
    mode: Mapped[str] = mapped_column(String(16), default="heuristic")  # llm | heuristic
    model: Mapped[str] = mapped_column(String(120), default="")
    input_summary: Mapped[dict] = mapped_column(JSONType, default=dict)
    output: Mapped[dict] = mapped_column(JSONType, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class DepartmentTask(TimestampMixin, Base):
    """Official work item, created only when an official assigns it (optionally from an AI recommendation)."""

    __tablename__ = "department_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    office_id: Mapped[int | None] = mapped_column(ForeignKey("offices.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    sequence: Mapped[int] = mapped_column(Integer, default=1)
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    assigned_to_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assigned_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completion_notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    complaint: Mapped[Complaint] = relationship(back_populates="tasks")
    department: Mapped[Department] = relationship()
    office: Mapped[Office | None] = relationship()
    assigned_to: Mapped[User | None] = relationship(foreign_keys=[assigned_to_id])
    assigned_by: Mapped[User | None] = relationship(foreign_keys=[assigned_by_id])
    dependencies: Mapped[list["TaskDependency"]] = relationship(
        foreign_keys="TaskDependency.task_id", back_populates="task", cascade="all, delete-orphan"
    )


class TaskDependency(TimestampMixin, Base):
    __tablename__ = "task_dependencies"
    __table_args__ = (UniqueConstraint("task_id", "depends_on_task_id", name="uq_task_dependency"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("department_tasks.id", ondelete="CASCADE"), index=True)
    depends_on_task_id: Mapped[int] = mapped_column(ForeignKey("department_tasks.id", ondelete="CASCADE"), index=True)

    task: Mapped[DepartmentTask] = relationship(foreign_keys=[task_id], back_populates="dependencies")
    depends_on: Mapped[DepartmentTask] = relationship(foreign_keys=[depends_on_task_id])


class SLARecord(TimestampMixin, Base):
    __tablename__ = "sla_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("department_tasks.id", ondelete="CASCADE"), index=True)
    sla_hours: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), default="on_track", index=True)  # on_track | at_risk | breached | met | missed (finished late)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0)
    recommendation: Mapped[str] = mapped_column(Text, default="")  # SLA agent advice (not an official action)
    breached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    met_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    complaint: Mapped[Complaint] = relationship()
    task: Mapped[DepartmentTask | None] = relationship()


class Approval(TimestampMixin, Base):
    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True)
    approval_type: Mapped[str] = mapped_column(String(24))  # closure | rejection | ai_report
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decision: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending | approved | rejected
    request_notes: Mapped[str] = mapped_column(Text, default="")
    decision_notes: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    complaint: Mapped[Complaint] = relationship()
    requested_by: Mapped[User | None] = relationship(foreign_keys=[requested_by_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])


class Notification(TimestampMixin, Base):
    """In-app notifications. audience='citizen' rows form the public timeline on the tracking page."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    audience: Mapped[str] = mapped_column(String(16), default="official", index=True)  # citizen | official
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(16), default="in_app")
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text, default="")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
