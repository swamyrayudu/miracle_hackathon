"""Location & Department Management (state administrator only).

Excel import, local bodies / wards / villages and their boundaries, departments, offices with their
service areas and staff, a routing test tool, and the queue of complaints waiting for manual routing."""
import re
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..database import get_db
from ..models import (DEPT_ROLES, CATEGORIES, CATEGORY_LABELS, AdminArea, Complaint, Department, DepartmentTask, Jurisdiction, Office, User,
)
from ..schemas import complaint_summary, department_out, jurisdiction_out, office_out
from ..security import hash_password, require_roles
from ..services import excel_import as X
from ..services.geo import BoundaryError, boundary_area, normalize_boundary, point_in_boundary
from ..services.notify import leads_for, notify_citizen, notify_users, officers_for
from ..services.routing import ancestors, level_of, locate, route

router = APIRouter(prefix="/api/admin/geo", tags=["location management"])
admin = require_roles("super_admin")
settings = get_settings()
OPEN = ("submitted", "analyzing", "under_review", "assigned", "in_progress", "pending_closure")
MAX_IMPORT_BYTES = 10 * 1024 * 1024
Category = Literal["roads", "water", "electricity", "sanitation", "drainage", "construction", "public_services"]


def _boundary(value):
    try:
        return normalize_boundary(value)
    except BoundaryError as exc:
        raise HTTPException(422, str(exc))


# =========================================================================== overview
def _office_full(o: Office, staff: list[User]) -> dict:
    return {**office_out(o), "service_area": o.service_area, "department_name": o.department.name,
            "department_code": o.department.code, "category": o.department.category,
            "jurisdiction_id": o.department.jurisdiction_id,
            "service_area_km2": round(boundary_area(o.service_area), 2) if o.service_area else None,
            "area_name": o.area.name if o.area else None, "source": o.source, "notes": o.notes,
            "staff": [{"id": u.id, "full_name": u.full_name, "email": u.email, "designation": u.designation, "role": u.role}
                      for u in staff]}


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: User = Depends(admin)):
    jurs = db.scalars(select(Jurisdiction).order_by(Jurisdiction.name)).all()
    depts = db.scalars(select(Department).options(selectinload(Department.jurisdiction)).order_by(Department.code)).all()
    offices = db.scalars(select(Office).options(selectinload(Office.department), selectinload(Office.area))
                         .order_by(Office.name)).all()
    officers = db.scalars(select(User).where(User.role.in_(DEPT_ROLES), User.is_active.is_(True))
                          .order_by(User.full_name)).all()
    staff_by_office: dict[int, list[User]] = {}
    for u in officers:
        if u.office_id:
            staff_by_office.setdefault(u.office_id, []).append(u)
    office_count: dict[int, int] = {}
    for o in offices:
        office_count[o.department_id] = office_count.get(o.department_id, 0) + 1
    manual = db.scalar(select(func.count()).select_from(Complaint).where(
        Complaint.routing_status == "manual_review", Complaint.status.in_(OPEN)))
    return {
        "categories": [{"key": c, "label": CATEGORY_LABELS[c]} for c in CATEGORIES],
        "jurisdictions": [{**jurisdiction_out(j), "level": level_of(j), "boundary": j.boundary, "source": j.source,
                           "is_active": j.is_active} for j in jurs],
        "areas": [{"id": a.id, "kind": a.kind, "name": a.name, "code": a.code, "jurisdiction_id": a.jurisdiction_id,
                   "boundary": a.boundary} for a in db.scalars(select(AdminArea).order_by(AdminArea.name))],
        "departments": [{**department_out(d), "jurisdiction_name": d.jurisdiction.name, "office_count": office_count.get(d.id, 0),
                         "officer_count": sum(1 for u in officers if u.department_id == d.id)} for d in depts],
        "offices": [_office_full(o, staff_by_office.get(o.id, [])) for o in offices],
        "officers": [{"id": u.id, "full_name": u.full_name, "email": u.email, "department_id": u.department_id,
                      "office_id": u.office_id, "designation": u.designation} for u in officers],
        "stats": {
            "offices": len(offices),
            "offices_located": sum(1 for o in offices if o.latitude is not None),
            "offices_verified": sum(1 for o in offices if o.location_verified),
            "offices_with_area": sum(1 for o in offices if o.service_area),
            "offices_routing": sum(1 for o in offices if o.routing_enabled),
            "departments": len(depts), "jurisdictions": len(jurs),
            "manual_review": manual or 0,
        },
    }


# =========================================================================== Excel import
class ImportRecords(BaseModel):
    records: list[dict] = Field(min_length=1, max_length=20000)


@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...), db: Session = Depends(get_db), _: User = Depends(admin)):
    data = await file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "The file is larger than 10 MB. Split it into smaller workbooks.")
    if not data:
        raise HTTPException(422, "The file is empty")
    try:
        parsed = await run_in_threadpool(X.read_workbook, data, file.filename or "")
    except X.ImportError_ as exc:
        raise HTTPException(422, str(exc))
    checked = X.check_records(db, parsed["records"])
    return {"filename": file.filename, "sheets": parsed["sheets"], "fields": X.FIELDS, "field_labels": X.FIELD_LABELS, **checked}


@router.post("/import/check")
def import_check(body: ImportRecords, db: Session = Depends(get_db), _: User = Depends(admin)):
    return X.check_records(db, body.records)


@router.post("/import/commit")
def import_commit(body: ImportRecords, db: Session = Depends(get_db), _: User = Depends(admin)):
    try:
        return X.save_records(db, body.records)
    except X.ImportError_ as exc:
        db.rollback()
        raise HTTPException(422, str(exc))


@router.get("/import/template")
def import_template(_: User = Depends(admin)):
    return Response(X.template_workbook(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="location-department-template.xlsx"'})


# =========================================================================== search & routing test
@router.get("/search")
def search(q: str, db: Session = Depends(get_db), _: User = Depends(admin)):
    q = q.strip()
    if len(q) < 2:
        return []
    like = f"%{q.lower()}%"
    out = []
    for j in db.scalars(select(Jurisdiction).where(func.lower(Jurisdiction.name).like(like)).limit(8)):
        out.append({"type": "jurisdiction", "id": j.id, "label": f"{j.name} ({j.body_type})",
                    "lat": j.center_lat, "lng": j.center_lng, "has_boundary": j.boundary is not None})
    for a in db.scalars(select(AdminArea).where(func.lower(AdminArea.name).like(like)).limit(8)):
        out.append({"type": "area", "id": a.id, "label": f"{a.name} ({a.kind})", "lat": None, "lng": None,
                    "has_boundary": a.boundary is not None})
    for o in db.scalars(select(Office).where(func.lower(Office.name).like(like)).limit(8)):
        out.append({"type": "office", "id": o.id, "label": o.name, "lat": o.latitude, "lng": o.longitude})
    if settings.map_search_provider == "nominatim":
        try:
            resp = httpx.get("https://nominatim.openstreetmap.org/search",
                             params={"q": q, "format": "jsonv2", "limit": 6, "countrycodes": "in"},
                             headers={"User-Agent": settings.nominatim_user_agent}, timeout=8)
            resp.raise_for_status()
            for r in resp.json():
                out.append({"type": "place", "id": None, "label": r.get("display_name", "")[:160],
                            "lat": float(r["lat"]), "lng": float(r["lon"])})
        except Exception:
            out.append({"type": "notice", "id": None, "label": "Map place search is unavailable right now", "lat": None, "lng": None})
    return out


class TestRoute(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    category: Category



@router.post("/test-route")
def test_route(body: TestRoute, db: Session = Depends(get_db), _: User = Depends(admin)):
    info = locate(db, body.lat, body.lng)
    jur_id = info.get("jurisdiction_id")
    if jur_id is None:  # same fallback the complaint pipeline uses for bodies without a drawn boundary
        from ..services.geo import haversine_m
        for j in db.scalars(select(Jurisdiction).where(Jurisdiction.boundary.is_(None), Jurisdiction.center_lat.is_not(None))):
            if haversine_m(body.lat, body.lng, j.center_lat, j.center_lng) / 1000 <= j.radius_km:
                jur_id = j.id
                break
    res = route(db, body.lat, body.lng, body.category, jur_id)
    return {"status": res.status, "reason": res.reason,
            "office": office_out(res.office), "department": department_out(res.department),
            "location": {k: v["name"] for k, v in info.items() if isinstance(v, dict)},
            "candidates": res.candidates}


# =========================================================================== local bodies & areas
class JurisdictionIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    body_type: str = Field(default="Municipality", max_length=60)
    parent_id: int | None = None
    code: str | None = Field(default=None, max_length=16)
    center_lat: float | None = Field(default=None, ge=-90, le=90)
    center_lng: float | None = Field(default=None, ge=-180, le=180)
    boundary: dict | None = None


class JurisdictionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    body_type: str | None = Field(default=None, max_length=60)
    parent_id: int | None = None
    center_lat: float | None = Field(default=None, ge=-90, le=90)
    center_lng: float | None = Field(default=None, ge=-180, le=180)
    boundary: dict | None = None
    is_active: bool | None = None


def _apply_jurisdiction(db: Session, j: Jurisdiction, data: dict) -> None:
    if "parent_id" in data and data["parent_id"] is not None:
        parent = db.get(Jurisdiction, data["parent_id"])
        if parent is None or (j.id is not None and any(a.id == j.id for a in ancestors(db, parent))):
            raise HTTPException(422, "Choose a valid parent (a place cannot be inside itself)")
    if "boundary" in data:
        data["boundary"] = _boundary(data["boundary"])
    for k, v in data.items():
        setattr(j, k, v)
    if j.parent_id:
        parent = db.get(Jurisdiction, j.parent_id)
        j.district = parent.name if level_of(parent) == "district" else parent.district


@router.post("/jurisdictions", status_code=201)
def create_jurisdiction(body: JurisdictionIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    data = body.model_dump()
    code = (data.pop("code") or "").strip().upper() or X._code(db, Jurisdiction, X._abbr(body.name))
    if db.scalar(select(Jurisdiction).where(Jurisdiction.code == code)):
        raise HTTPException(409, f"Code {code} is already used")
    j = Jurisdiction(code=code, name=body.name.strip(), body_type=body.body_type, source="map")
    _apply_jurisdiction(db, j, data)
    db.add(j)
    db.commit()
    return {"id": j.id}


@router.patch("/jurisdictions/{jid}")
def update_jurisdiction(jid: int, body: JurisdictionPatch, db: Session = Depends(get_db), _: User = Depends(admin)):
    j = db.get(Jurisdiction, jid) or _404("Local body")
    _apply_jurisdiction(db, j, body.model_dump(exclude_unset=True))
    db.commit()
    return {"ok": True}


@router.delete("/jurisdictions/{jid}")
def delete_jurisdiction(jid: int, db: Session = Depends(get_db), _: User = Depends(admin)):
    j = db.get(Jurisdiction, jid) or _404("Local body")
    blockers = {
        "departments": db.scalar(select(func.count()).select_from(Department).where(Department.jurisdiction_id == jid)),
        "complaints": db.scalar(select(func.count()).select_from(Complaint).where(Complaint.jurisdiction_id == jid)),
        "sub-areas": db.scalar(select(func.count()).select_from(Jurisdiction).where(Jurisdiction.parent_id == jid)),
        "staff accounts": db.scalar(select(func.count()).select_from(User).where(User.jurisdiction_id == jid)),
    }
    used = [f"{n} {k}" for k, n in blockers.items() if n]
    if used:
        raise HTTPException(409, f"{j.name} still has {', '.join(used)}. Move or remove them first, or mark it inactive.")
    db.delete(j)
    db.commit()
    return {"ok": True}


class AreaIn(BaseModel):
    kind: Literal["ward", "village"] = "ward"
    name: str = Field(min_length=1, max_length=160)
    code: str = Field(default="", max_length=40)
    jurisdiction_id: int | None = None
    boundary: dict | None = None


class AreaPatch(BaseModel):
    kind: Literal["ward", "village"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=160)
    code: str | None = Field(default=None, max_length=40)
    jurisdiction_id: int | None = None
    boundary: dict | None = None


@router.post("/areas", status_code=201)
def create_area(body: AreaIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    if body.jurisdiction_id and db.get(Jurisdiction, body.jurisdiction_id) is None:
        raise HTTPException(422, "Choose a valid local body")
    a = AdminArea(kind=body.kind, name=body.name.strip(), code=body.code, jurisdiction_id=body.jurisdiction_id,
                  boundary=_boundary(body.boundary), source="map")
    db.add(a)
    db.commit()
    return {"id": a.id}


@router.patch("/areas/{aid}")
def update_area(aid: int, body: AreaPatch, db: Session = Depends(get_db), _: User = Depends(admin)):
    a = db.get(AdminArea, aid) or _404("Area")
    data = body.model_dump(exclude_unset=True)
    if "boundary" in data:
        data["boundary"] = _boundary(data["boundary"])
    for k, v in data.items():
        setattr(a, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/areas/{aid}")
def delete_area(aid: int, db: Session = Depends(get_db), _: User = Depends(admin)):
    a = db.get(AdminArea, aid) or _404("Area")
    db.delete(a)
    db.commit()
    return {"ok": True}


# =========================================================================== departments
class DepartmentIn(BaseModel):
    jurisdiction_id: int
    name: str = Field(min_length=2, max_length=160)
    category: Category
    code: str | None = Field(default=None, max_length=24)
    head_name: str = Field(default="", max_length=120)
    contact_phone: str = Field(default="", max_length=32)
    contact_email: str = Field(default="", max_length=160)


class DepartmentPatch(BaseModel):
    jurisdiction_id: int | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    category: Category | None = None
    head_name: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = Field(default=None, max_length=32)
    contact_email: str | None = Field(default=None, max_length=160)


@router.post("/departments", status_code=201)
def create_department(body: DepartmentIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    j = db.get(Jurisdiction, body.jurisdiction_id) or _404("Local body")
    code = (body.code or "").strip().upper() or X._code(db, Department, f"{j.code}-{X._abbr(body.name)}")
    if db.scalar(select(Department).where(Department.code == code)):
        raise HTTPException(409, f"Department code {code} is already used")
    d = Department(jurisdiction_id=j.id, name=body.name.strip(), category=body.category, code=code, head_name=body.head_name,
                   contact_phone=body.contact_phone, contact_email=body.contact_email, source="map")
    db.add(d)
    db.commit()
    return {"id": d.id, "code": d.code}


@router.patch("/departments/{did}")
def update_department(did: int, body: DepartmentPatch, db: Session = Depends(get_db), _: User = Depends(admin)):
    d = db.get(Department, did) or _404("Department")
    data = body.model_dump(exclude_unset=True)
    if data.get("jurisdiction_id") and db.get(Jurisdiction, data["jurisdiction_id"]) is None:
        raise HTTPException(422, "Choose a valid local body")
    for k, v in data.items():
        if v is not None:
            setattr(d, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/departments/{did}")
def delete_department(did: int, db: Session = Depends(get_db), _: User = Depends(admin)):
    d = db.get(Department, did) or _404("Department")
    complaints = db.scalar(select(func.count()).select_from(Complaint).where(Complaint.department_id == did))
    tasks = db.scalar(select(func.count()).select_from(DepartmentTask).where(DepartmentTask.department_id == did))
    if complaints or tasks:
        raise HTTPException(409, f"{d.name} has {complaints} complaint(s) and {tasks} task(s) and cannot be deleted.")
    for u in db.scalars(select(User).where(User.department_id == did)):
        u.department_id, u.office_id = None, None
    db.delete(d)
    db.commit()
    return {"ok": True}


# =========================================================================== offices
class OfficeIn(BaseModel):
    department_id: int
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(default="", max_length=40)
    address: str = Field(default="", max_length=400)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=160)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    service_area: dict | None = None
    area_id: int | None = None
    location_verified: bool = False
    notes: str = Field(default="", max_length=2000)



class OfficePatch(BaseModel):
    department_id: int | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    code: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=400)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=160)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    service_area: dict | None = None
    area_id: int | None = None
    location_verified: bool | None = None
    routing_enabled: bool | None = None
    notes: str | None = Field(default=None, max_length=2000)



def _routing_blockers(o: Office) -> list[str]:
    missing = []
    if o.latitude is None or o.longitude is None:
        missing.append("place the office on the map")
    if not o.location_verified:
        missing.append("confirm the location is verified")
    if not o.service_area:
        missing.append("draw or upload its service area")
    return missing


@router.post("/offices", status_code=201)
def create_office(body: OfficeIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    db.get(Department, body.department_id) or _404("Department")
    data = body.model_dump()
    data["service_area"] = _boundary(data["service_area"])
    o = Office(**data, source="map")
    db.add(o)
    db.commit()
    return {"id": o.id}


@router.patch("/offices/{oid}")
def update_office(oid: int, body: OfficePatch, db: Session = Depends(get_db), _: User = Depends(admin)):
    o = db.get(Office, oid) or _404("Office")
    data = body.model_dump(exclude_unset=True)
    if "service_area" in data:
        data["service_area"] = _boundary(data["service_area"])
    if data.get("department_id") and db.get(Department, data["department_id"]) is None:
        raise HTTPException(422, "Choose a valid department")
    enable = data.pop("routing_enabled", None)
    for k, v in data.items():
        if k in ("name", "department_id") and v is None:
            continue
        setattr(o, k, v)
    if enable is True:
        missing = _routing_blockers(o)
        if missing:
            raise HTTPException(422, "Before switching routing on, " + ", ".join(missing) + ".")
        o.routing_enabled = True
    elif enable is False:
        o.routing_enabled = False
    if o.routing_enabled and _routing_blockers(o):  # e.g. boundary removed: routing must stop
        o.routing_enabled = False
    if "department_id" in data:
        for u in db.scalars(select(User).where(User.office_id == o.id)):
            u.department_id = o.department_id
    db.commit()
    return {"ok": True, "routing_enabled": o.routing_enabled}


@router.delete("/offices/{oid}")
def delete_office(oid: int, db: Session = Depends(get_db), _: User = Depends(admin)):
    o = db.get(Office, oid) or _404("Office")
    open_count = db.scalar(select(func.count()).select_from(Complaint).where(Complaint.office_id == oid, Complaint.status.in_(OPEN)))
    if open_count:
        raise HTTPException(409, f"{o.name} has {open_count} open complaint(s). Route them to another office first.")
    for u in db.scalars(select(User).where(User.office_id == oid)):
        u.office_id = None
    db.delete(o)
    db.commit()
    return {"ok": True}


class StaffIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=160)
    password: str = Field(min_length=8, max_length=200)
    designation: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=32)
    role: Literal["department_officer", "supervisor", "field_staff"] = "department_officer"

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("enter a valid email address")
        return v


@router.post("/offices/{oid}/staff", status_code=201)
def create_staff(oid: int, body: StaffIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    o = db.get(Office, oid) or _404("Office")
    if db.scalar(select(User).where(func.lower(User.email) == body.email)):
        raise HTTPException(409, "An account with this email already exists. Link it to the office instead.")
    u = User(email=body.email, full_name=body.full_name.strip(), phone=body.phone, designation=body.designation,
             password_hash=hash_password(body.password), role=body.role,
             department_id=o.department_id, jurisdiction_id=o.department.jurisdiction_id, office_id=o.id)
    db.add(u)
    db.commit()
    return {"id": u.id}


class StaffOffice(BaseModel):
    office_id: int | None


@router.patch("/staff/{uid}")
def set_staff_office(uid: int, body: StaffOffice, db: Session = Depends(get_db), _: User = Depends(admin)):
    u = db.get(User, uid) or _404("Account")
    if u.role not in DEPT_ROLES:
        raise HTTPException(422, "Only department staff accounts (officer, supervisor, field staff) can be linked to an office")
    if body.office_id is None:
        u.office_id = None
    else:
        o = db.get(Office, body.office_id) or _404("Office")
        u.office_id, u.department_id, u.jurisdiction_id = o.id, o.department_id, o.department.jurisdiction_id
    db.commit()
    return {"ok": True}


# =========================================================================== manual routing
@router.get("/manual-review")
def manual_review(db: Session = Depends(get_db), _: User = Depends(admin)):
    rows = db.scalars(select(Complaint).where(Complaint.routing_status == "manual_review", Complaint.status.in_(OPEN))
                      .order_by(Complaint.created_at.desc()).limit(200)).all()
    out = []
    for c in rows:
        dept_out = (c.case.report or {}).get("department", {}) if c.case else {}
        suggestions = []
        if c.latitude is not None and c.category:
            for o in db.scalars(select(Office).join(Department).where(Department.category == c.category)):
                if point_in_boundary(c.latitude, c.longitude, o.service_area):
                    suggestions.append({"office_id": o.id, "name": o.name, "routing_enabled": o.routing_enabled})
        out.append({**complaint_summary(c), "reason": dept_out.get("rationale") or "", "suggested_offices": suggestions[:5]})
    return out


class RouteIn(BaseModel):
    office_id: int | None = None
    department_id: int | None = None
    notes: str = Field(default="", max_length=1000)


@router.post("/complaints/{cid}/route")
def route_complaint(cid: int, body: RouteIn, db: Session = Depends(get_db), user: User = Depends(admin)):
    c = db.get(Complaint, cid) or _404("Complaint")
    if c.status not in OPEN:
        raise HTTPException(409, f"This complaint is {c.status} and cannot be re-routed")
    office = db.get(Office, body.office_id) if body.office_id else None
    if body.office_id and office is None:
        raise HTTPException(422, "Office not found")
    dept = office.department if office else (db.get(Department, body.department_id) if body.department_id else None)
    if dept is None:
        raise HTTPException(422, "Choose an office or a department")
    c.office_id = office.id if office else None
    c.department_id = dept.id
    c.jurisdiction_id = c.jurisdiction_id or dept.jurisdiction_id  # keep the place the complaint is in
    c.routing_status = "admin"
    if c.case:
        c.case.recommended_department_id = dept.id
    notify_citizen(db, c, "Department identified", f"Your complaint has been sent to the {dept.name} department.")
    if office:
        notify_citizen(db, c, "Office assigned", f"{office.name} is responsible for your area and will handle it.")
    notify_users(db, {u.id: u for u in leads_for(db, c.jurisdiction_id) + leads_for(db, dept.jurisdiction_id)
                      + officers_for(db, dept.id, c.office_id)}.values(),
                 f"Complaint {c.tracking_code} routed to you", body.notes or f"Routed by {user.full_name}.", c.id)
    db.commit()
    return {"ok": True}


def _404(what: str):
    raise HTTPException(404, f"{what} not found")
