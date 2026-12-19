"""Boundary-first complaint routing.

1. Describe the location: which district, municipality / corporation, mandal and ward or village
   boundaries contain the point.
2. Find the responsible office: offices with routing switched on whose department handles the
   complaint category AND whose official service-area boundary contains the point. Distance to an
   office is never used to pick it.
3. If a department has no routing-enabled offices yet, the complaint goes to that department as a whole
   (the previous behaviour). If offices exist but none covers the point, or nothing can be identified,
   the complaint is sent to the state administrator for manual review.
"""
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import CATEGORY_FALLBACK, AdminArea, Department, Jurisdiction, Office
from .geo import boundary_area, haversine_m, point_in_boundary

LEVELS = ("district", "municipality", "mandal")


def level_of(j: Jurisdiction) -> str:
    bt = (j.body_type or "").lower()
    if "district" in bt or "division" in bt:
        return "district"
    if "mandal" in bt:
        return "mandal"
    return "municipality"


def ancestors(db: Session, j: Jurisdiction | None) -> list[Jurisdiction]:
    out, seen = [], set()
    while j is not None and j.id not in seen:
        out.append(j)
        seen.add(j.id)
        j = db.get(Jurisdiction, j.parent_id) if j.parent_id else None
    return out


def locate(db: Session, lat: float, lng: float) -> dict:
    """Names of the administrative areas containing the point, from their official boundaries."""
    info: dict = {}
    best_area: dict[str, float] = {}
    for j in db.scalars(select(Jurisdiction).where(Jurisdiction.is_active.is_(True), Jurisdiction.boundary.is_not(None))):
        if point_in_boundary(lat, lng, j.boundary):
            lvl, area = level_of(j), boundary_area(j.boundary)
            if lvl not in info or area < best_area[lvl]:
                info[lvl] = {"id": j.id, "name": j.name, "type": j.body_type}
                best_area[lvl] = area
    for a in db.scalars(select(AdminArea).where(AdminArea.boundary.is_not(None))):
        if point_in_boundary(lat, lng, a.boundary):
            area = boundary_area(a.boundary)
            if a.kind not in info or area < best_area[a.kind]:
                info[a.kind] = {"id": a.id, "name": a.name, "type": a.kind}
                best_area[a.kind] = area
    # most specific local body that contains the point
    for lvl in ("municipality", "mandal", "district"):
        if lvl in info:
            info["jurisdiction_id"] = info[lvl]["id"]
            break
    return info


def _categories(category: str | None) -> list[str]:
    return [category] + CATEGORY_FALLBACK.get(category, []) if category else []


@dataclass
class RouteResult:
    status: str  # office | department | manual_review
    reason: str
    office: Office | None = None
    department: Department | None = None
    jurisdiction_id: int | None = None
    candidates: list[dict] = field(default_factory=list)


def route(db: Session, lat: float | None, lng: float | None, category: str | None,
          jurisdiction_id: int | None = None) -> RouteResult:
    """Pick the office (or department) responsible for a complaint at (lat, lng) of this category."""
    if lat is None or lng is None:
        return RouteResult("manual_review", "The complaint location is not known.", jurisdiction_id=jurisdiction_id)
    if not category:
        return RouteResult("manual_review", "The complaint category could not be identified.", jurisdiction_id=jurisdiction_id)

    cats = _categories(category)
    offices = db.scalars(select(Office).join(Department).options(selectinload(Office.department))
                         .where(Office.routing_enabled.is_(True), Department.category.in_(cats))).all()
    for cat in cats:  # exact category first, then its fallback
        inside = [o for o in offices if o.department.category == cat and point_in_boundary(lat, lng, o.service_area)]
        if inside:
            inside.sort(key=lambda o: boundary_area(o.service_area))
            chosen = inside[0]
            note = f"The location is inside the service area of {chosen.name}."
            if len(inside) > 1:
                note += f" {len(inside)} service areas overlap here; the smallest was chosen."
            return RouteResult("office", note, chosen, chosen.department, chosen.department.jurisdiction_id,
                               [_candidate(o, lat, lng, True) for o in inside])

    # No office covers the point. Department-level routing is allowed only where office routing is not set
    # up yet for this category in this area (no department of the category here has routing-enabled offices).
    jur = db.get(Jurisdiction, jurisdiction_id) if jurisdiction_id else None
    owner_ids = [j.id for j in ancestors(db, jur)]
    for cat in cats:
        depts = db.scalars(select(Department).where(Department.jurisdiction_id.in_(owner_ids), Department.category == cat)
                           .order_by(Department.id)).all() if owner_ids else []
        if not depts:
            continue
        dept_ids = {d.id for d in depts}
        enabled = [o for o in offices if o.department_id in dept_ids]
        if enabled:
            return RouteResult("manual_review",
                               "Offices for this type of complaint have service areas here, but none of them covers "
                               "this exact location.", jurisdiction_id=jurisdiction_id,
                               candidates=[_candidate(o, lat, lng, False) for o in enabled][:5])
        dept = sorted(depts, key=lambda d: owner_ids.index(d.jurisdiction_id))[0]  # most local body first
        return RouteResult("department", f"Office routing is not set up yet for {dept.name}; the complaint goes to "
                                         f"the department as a whole.", None, dept, dept.jurisdiction_id)
    if offices:
        return RouteResult("manual_review", "No routing-enabled office of this type covers this location.",
                           jurisdiction_id=jurisdiction_id)
    return RouteResult("manual_review", "No department for this category was found for this location.",
                       jurisdiction_id=jurisdiction_id)


def _candidate(o: Office, lat: float, lng: float, inside: bool) -> dict:
    dist = haversine_m(lat, lng, o.latitude, o.longitude) / 1000 if o.latitude is not None and o.longitude is not None else None
    return {"office_id": o.id, "office_name": o.name, "department": o.department.name, "inside_service_area": inside,
            "distance_km": round(dist, 2) if dist is not None else None}


def office_for_department(db: Session, department_id: int, lat: float | None, lng: float | None) -> Office | None:
    """The routing-enabled office of a department whose service area covers the point (for supporting tasks)."""
    if lat is None or lng is None:
        return None
    inside = [o for o in db.scalars(select(Office).where(Office.department_id == department_id, Office.routing_enabled.is_(True)))
              if point_in_boundary(lat, lng, o.service_area)]
    inside.sort(key=lambda o: boundary_area(o.service_area))
    return inside[0] if inside else None
