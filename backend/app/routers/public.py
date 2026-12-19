"""Public endpoints - no login. Citizens open the public link, take a photo, share location and submit."""
import re
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.graph import run_pipeline
from ..database import get_db
from ..models import CATEGORIES, CATEGORY_LABELS, Complaint, Evidence, Jurisdiction, Notification
from ..schemas import office_out, evidence_out, iso, jurisdiction_out
from ..services import storage
from ..services.geo import read_exif, valid_coords
from ..services.notify import notify_citizen

router = APIRouter(prefix="/api/public", tags=["public"])

PHONE_RE = re.compile(r"^[6-9]\d{9}$")  # Indian mobile numbers
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAX_PHOTOS, MAX_DOCS = 5, 3

# --- very small in-memory rate limiter (per client IP) -------------------------
_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()


def _rate_limit(request: Request, limit: int = 10, window_s: int = 3600) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > window_s:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many complaints from this device. Please try again later.")
        q.append(now)


def _normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def _new_tracking_code(db: Session) -> str:
    while True:
        code = "GRV-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        if not db.scalar(select(Complaint.id).where(Complaint.tracking_code == code)):
            return code


@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    return {
        "categories": [{"value": c, "label": CATEGORY_LABELS[c]} for c in CATEGORIES],
        "jurisdictions": [jurisdiction_out(j) for j in db.scalars(select(Jurisdiction).where(Jurisdiction.is_active.is_(True)).order_by(Jurisdiction.name))],
        "limits": {"max_photos": MAX_PHOTOS, "max_documents": MAX_DOCS, "max_upload_mb": storage.settings.max_upload_mb},
    }


@router.post("/complaints", status_code=201)
async def submit_complaint(
    request: Request,
    background: BackgroundTasks,
    citizen_name: str = Form(..., min_length=2, max_length=120),
    citizen_phone: str = Form(...),
    citizen_email: str = Form("", max_length=160),
    description: str = Form("", max_length=4000),
    category: str = Form(""),
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
    location_accuracy_m: float | None = Form(None),
    address: str = Form("", max_length=300),
    landmark: str = Form("", max_length=200),
    photos: list[UploadFile] = File(...),
    documents: list[UploadFile] | None = File(None),
    db: Session = Depends(get_db),
):
    _rate_limit(request)
    phone = _normalize_phone(citizen_phone)
    if not PHONE_RE.match(phone):
        raise HTTPException(422, "Enter a valid 10-digit mobile number")
    if citizen_email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", citizen_email):
        raise HTTPException(422, "Enter a valid email address or leave it empty")
    if category and category not in CATEGORIES:
        raise HTTPException(422, "Unknown category")
    photos = [p for p in photos if p.filename]
    documents = [d for d in (documents or []) if d.filename]
    if not photos:
        raise HTTPException(422, "Please add at least one photo of the problem")
    if len(photos) > MAX_PHOTOS or len(documents) > MAX_DOCS:
        raise HTTPException(422, f"Up to {MAX_PHOTOS} photos and {MAX_DOCS} documents are allowed")
    has_gps = valid_coords(latitude, longitude)
    if (latitude is not None or longitude is not None) and not has_gps:
        raise HTTPException(422, "Invalid location coordinates")

    # Read + validate every file before writing anything.
    processed_photos = []
    for p in photos:
        raw, _ = await storage.read_upload(p, storage.IMAGE_TYPES)
        exif = read_exif(raw)
        processed_photos.append((p.filename, storage.normalize_image(raw), exif))
    processed_docs = []
    for d in documents:
        raw, ctype = await storage.read_upload(d, storage.DOCUMENT_TYPES)
        processed_docs.append((d.filename, raw, ctype))

    complaint = Complaint(
        tracking_code=_new_tracking_code(db), citizen_name=citizen_name.strip(), citizen_phone=phone,
        citizen_email=citizen_email.strip(), description=description.strip(), citizen_category=category or None,
        latitude=latitude if has_gps else None, longitude=longitude if has_gps else None,
        location_accuracy_m=location_accuracy_m, location_source="gps" if has_gps else "manual",
        address=address.strip(), landmark=landmark.strip(), status="submitted", ai_status="pending",
    )
    db.add(complaint)
    db.flush()

    images: list[bytes] = []
    for filename, data, exif in processed_photos:
        stored = await run_in_threadpool(storage.store_bytes, data, filename or "photo.jpg", "image/jpeg", f"complaints/{complaint.tracking_code}")
        db.add(Evidence(complaint_id=complaint.id, kind="photo", url=stored.url, storage_provider=stored.provider,
                        storage_key=stored.key, filename=filename or "", content_type="image/jpeg",
                        size_bytes=stored.size_bytes, exif_lat=exif.get("lat"), exif_lng=exif.get("lng"),
                        captured_at=exif.get("captured_at")))
        images.append(data)
        if not has_gps and exif.get("lat") is not None and complaint.latitude is None:
            complaint.latitude, complaint.longitude, complaint.location_source = exif["lat"], exif["lng"], "photo_exif"
    for filename, data, ctype in processed_docs:
        stored = await run_in_threadpool(storage.store_bytes, data, filename, ctype, f"complaints/{complaint.tracking_code}")
        db.add(Evidence(complaint_id=complaint.id, kind="document", url=stored.url, storage_provider=stored.provider,
                        storage_key=stored.key, filename=filename, content_type=ctype, size_bytes=stored.size_bytes))

    notify_citizen(db, complaint, "Complaint received",
                   f"Your complaint {complaint.tracking_code} has been registered. Our AI agents are analysing it now.")
    db.commit()

    background.add_task(run_pipeline, complaint.id, images[:3])
    return {"tracking_code": complaint.tracking_code, "status": complaint.status,
            "message": "Complaint registered. Save your tracking code to follow its progress.",
            "location_source": complaint.location_source}


@router.get("/complaints/{tracking_code}")
def track_complaint(tracking_code: str, phone: str, db: Session = Depends(get_db)):
    """Citizen tracking. Requires the last 4 digits (or full number) of the phone used when filing."""
    c = db.scalar(select(Complaint).where(Complaint.tracking_code == tracking_code.strip().upper()))
    digits = _normalize_phone(phone)
    if c is None or len(digits) < 4 or not c.citizen_phone.endswith(digits[-4:]):
        raise HTTPException(404, "No complaint found for this tracking code and phone number")

    timeline = db.scalars(select(Notification).where(Notification.complaint_id == c.id, Notification.audience == "citizen")
                          .order_by(Notification.created_at)).all()
    case = c.case
    return {
        "tracking_code": c.tracking_code, "status": c.status, "ai_status": c.ai_status, "title": c.title,
        "description": c.description, "category": c.category,
        "category_label": CATEGORY_LABELS.get(c.category or "", "Being classified"), "priority": c.priority,
        "jurisdiction": c.jurisdiction.name if c.jurisdiction else None,
        "department": c.department.name if c.department else None,
        "department_code": c.department.code if c.department else None,
        "office": office_out(c.office, public=True),
        "area": {k: v for k, v in (c.location_info or {}).items() if k in ("district", "municipality", "mandal", "ward", "village")},
        "progress": progress_steps(c, timeline),
        "latitude": c.latitude, "longitude": c.longitude, "address": c.address, "landmark": c.landmark,
        "created_at": iso(c.created_at), "updated_at": iso(c.updated_at), "sla_due_at": iso(c.sla_due_at),
        "closed_at": iso(c.closed_at),
        "duplicate_of": c.duplicate_of.tracking_code if c.duplicate_of else None,
        "ai_summary": case.summary if case else None,
        "evidence": [evidence_out(e) for e in c.evidence if e.kind in ("photo", "completion_photo")],
        # No employee names, phone numbers or internal notes are exposed to the public.
        "tasks": [{"title": t.title, "department": t.department.name, "office": t.office.name if t.office else None,
                   "status": t.status, "due_at": iso(t.due_at), "completed_at": iso(t.completed_at)}
                  for t in c.tasks if t.status != "cancelled"],
        "timeline": [{"title": n.title, "message": n.message, "created_at": iso(n.created_at)} for n in timeline],
    }


def _first(timeline, *titles):
    return next((iso(n.created_at) for n in timeline if n.title in titles), None)


def progress_steps(c: Complaint, timeline) -> list[dict]:
    """The eight citizen-facing milestones, worked out from the one central complaint record."""
    tasks = [t for t in c.tasks if t.status != "cancelled"]
    started = [t.started_at for t in tasks if t.started_at] or [t.updated_at for t in tasks if t.status in ("in_progress", "completed")]
    all_done = bool(tasks) and all(t.status == "completed" for t in tasks)
    done_at = max((t.completed_at for t in tasks if t.completed_at), default=None)
    closed = c.status == "closed"
    verifying = c.status == "pending_closure"
    case_at = c.case.created_at if c.case else None
    first_task_at = iso(min((t.created_at for t in tasks), default=None))
    steps = [
        ("received", "Complaint received", True, iso(c.created_at)),
        ("department", "Department identified", c.department_id is not None,
         _first(timeline, "Department identified", "Complaint analysed") or iso(case_at)),
        # department-wide complaints (no office service areas set up yet) count the office step once work is handed out
        ("office", "Office assigned", c.office_id is not None or bool(tasks),
         _first(timeline, "Office assigned") or first_task_at),
        ("task", "Employee task assigned", bool(tasks), first_task_at),
        ("started", "Work started", bool(started) or all_done or verifying or closed, iso(min(started, default=None))),
        ("completed", "Work completed", all_done or verifying or closed, iso(done_at)),
        ("verification", "Verification", verifying or closed, _first(timeline, "Work completed")),
        ("resolved", "Complaint resolved", closed, iso(c.closed_at)),
    ]
    out = [{"key": k, "label": label, "done": bool(done), "at": at if done else None} for k, label, done, at in steps]
    if c.status not in ("rejected", "duplicate"):
        nxt = next((s for s in out if not s["done"]), None)
        if nxt:
            nxt["current"] = True
    return out
