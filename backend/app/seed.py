"""Create tables and load sample data for testing.

    python -m app.seed            # create tables + seed if the database is empty
    python -m app.seed --reset    # DROP all tables, clear the vector store, re-seed
    python -m app.seed --with-llm # also run the configured LLM for the sample complaints (slower, uses API credits)

Sample complaints are run through the real LangGraph pipeline so reports, agent runs, duplicates and
history are genuine outputs, then moved through the official workflow (assign, progress, close)."""
import argparse
import io
import random
import shutil
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageDraw

from .config import get_settings
from .database import Base, SessionLocal, engine, init_db
from .models import (
    CATEGORY_LABELS, Approval, Complaint, Department, DepartmentTask, Evidence, Jurisdiction, Notification,
    SLARecord, TaskDependency, User,
)
from .security import hash_password
from .services import storage

settings = get_settings()
DEMO_PASSWORD = "Password@123"
ADMIN_PASSWORD = "Admin@123"

JURISDICTIONS = [
    # code, name, body type, lat, lng, radius km
    ("KKD", "Kakinada", "Municipal Corporation", 16.9891, 82.2475, 8.0),
    ("KRG", "Korangi", "Gram Panchayat", 16.8160, 82.2310, 5.0),
    ("SMK", "Samalkot", "Municipality", 17.0531, 82.1695, 3.5),
    ("PDP", "Peddapuram", "Municipality", 17.0779, 82.1381, 3.5),
    ("PTP", "Pithapuram", "Municipality", 17.1167, 82.2563, 4.0),
]
DEPARTMENTS = [
    # suffix, category, name
    ("RD", "roads", "Roads & Buildings (Engineering)"),
    ("WS", "water", "Water Supply"),
    ("EL", "electricity", "Electricity & Street Lighting"),
    ("SN", "sanitation", "Sanitation & Public Health"),
    ("DR", "drainage", "Drainage & Sewerage"),
    ("TP", "construction", "Town Planning & Construction"),
    ("PS", "public_services", "Public Services"),
]
OFFICER_NAMES = ["Ravi Kumar", "Lakshmi Devi", "Srinivas Rao", "Padma Priya", "Venkatesh Babu", "Anjali Reddy",
                 "Suresh Varma", "Kavitha Naidu", "Prasad Raju", "Swathi Chowdary", "Ramesh Goud", "Divya Sri"]

# jurisdiction, category (citizen choice or None), title, description, (dlat, dlng) offset, days ago, final state
SAMPLES = [
    ("KKD", "roads", "", "Big pothole near Main Road junction, two-wheelers are falling at night. Very dangerous, an accident happened yesterday.", (0.002, 0.001), 3, "under_review"),
    ("KKD", None, "", "Pothole near Main Road junction is still there, water is filled and bikes are slipping.", (0.0021, 0.0011), 2, "under_review"),
    ("KKD", "water", "", "Drinking water pipeline leaking on Temple Street for 4 days, lot of water wastage and road is muddy.", (-0.004, 0.003), 6, "in_progress"),
    ("KKD", "electricity", "", "Street lights not working in Ramanayyapeta for one week, women are afraid to walk at night.", (0.006, -0.004), 9, "assigned"),
    ("KKD", "sanitation", "", "Garbage not collected near the vegetable market, heavy smell and mosquitoes. Children school nearby.", (-0.002, -0.005), 12, "closed"),
    ("KKD", "sanitation", "", "Drainage overflow on Bhanugudi road, sewage water entering houses.", (0.008, 0.006), 20, "in_progress"),
    ("KKD", "roads", "", "Road completely damaged near the bus stand, large cracks and potholes.", (-0.006, 0.007), 35, "closed"),
    ("KKD", "roads", "", "Potholes again on the bus stand road after last repair.", (-0.0061, 0.0071), 15, "pending_closure"),
    ("KKD", "electricity", "", "Live electric wire hanging low from pole near the park, sparks seen during rain.", (0.003, 0.008), 1, "under_review"),
    ("KKD", "construction", "", "Illegal construction encroaching on the footpath on Cinema Road.", (0.009, -0.002), 25, "assigned"),
    ("KKD", "water", "", "No water supply in Gandhi Nagar for 3 days.", (-0.009, -0.003), 40, "closed"),
    ("KKD", "public_services", "", "Stray dogs attacking children near the municipal school.", (0.001, -0.007), 5, "under_review"),
    ("KKD", None, "", "This is a test", (0.0, 0.0), 8, "rejected"),
    ("KKD", "water", "", "Pipeline leak on Temple Street again, same place as before.", (-0.00405, 0.00302), 5, "duplicate"),
    ("KRG", "roads", "", "Korangi main road near the panchayat office has deep potholes, auto rickshaws are getting damaged.", (0.002, 0.002), 7, "assigned"),
    ("KRG", "water", "", "Muddy and dirty water coming from the public tap near the temple in Korangi.", (-0.003, 0.001), 4, "under_review"),
    ("KRG", "sanitation", "", "Drain near the Korangi fishing harbour road is blocked, waste water stagnating.", (0.004, -0.002), 18, "closed"),
    ("KRG", "electricity", "", "Transformer making loud noise and sparking near the school in Korangi.", (-0.001, -0.003), 2, "under_review"),
    ("SMK", "roads", "", "Samalkot railway station road is broken with potholes.", (0.001, 0.002), 10, "in_progress"),
    ("PDP", "sanitation", "", "Garbage dumped on the roadside near Peddapuram bus stand for a week.", (0.0, 0.002), 14, "assigned"),
    ("PTP", "water", "", "Water tank leaking near the temple in Pithapuram.", (0.002, -0.001), 22, "in_progress"),
    ("KKD", "roads", "", "Speed breaker broken near the hospital causing traffic issues.", (0.005, 0.004), 30, "in_progress"),
]
COLORS = {"roads": (90, 90, 90), "water": (40, 110, 200), "electricity": (230, 170, 20), "sanitation": (100, 140, 60), "drainage": (60, 120, 120),
          "construction": (170, 100, 60), "public_services": (120, 80, 160), None: (100, 100, 120)}


def placeholder_photo(category: str | None, text: str) -> bytes:
    img = Image.new("RGB", (800, 600), COLORS.get(category, (100, 100, 120)))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, 780, 580], outline=(255, 255, 255), width=4)
    d.text((40, 40), "SAMPLE PHOTO (seed data)", fill=(255, 255, 255))
    d.text((40, 80), CATEGORY_LABELS.get(category or "", "Unclassified"), fill=(255, 255, 255))
    for i in range(0, len(text), 60):
        d.text((40, 130 + i // 60 * 24), text[i:i + 60], fill=(255, 255, 255))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=80)
    return out.getvalue()


def seed_organisation(db) -> dict:
    admin = User(email="admin@grievance.gov.in", full_name="State Administrator", role="super_admin",
                 designation="State Grievance Cell", password_hash=hash_password(ADMIN_PASSWORD))
    db.add(admin)
    names = iter(OFFICER_NAMES * 10)
    jurs = {}
    for code, name, body, lat, lng, radius in JURISDICTIONS:
        j = Jurisdiction(code=code, name=name, district="Kakinada", body_type=body, center_lat=lat, center_lng=lng, radius_km=radius)
        db.add(j)
        db.flush()
        jurs[code] = j
        db.add(User(email=f"lead.{name.lower()}@grievance.gov.in", full_name=f"{next(names)}", role="jurisdiction_lead",
                    designation=f"Commissioner, {name} {body}", jurisdiction_id=j.id, phone="9000000000",
                    password_hash=hash_password(DEMO_PASSWORD)))
        for suffix, cat, dname in DEPARTMENTS:
            d = Department(jurisdiction_id=j.id, code=f"{code}-{suffix}", name=f"{name} {dname}", category=cat,
                           head_name=next(names), contact_phone="0884-2370000", contact_email=f"{suffix.lower()}.{name.lower()}@grievance.gov.in")
            db.add(d)
            db.flush()
            db.add(User(email=f"{suffix.lower()}.{name.lower()}@grievance.gov.in", full_name=d.head_name, role="department_officer",
                        designation=f"Assistant Engineer, {dname}", jurisdiction_id=j.id, department_id=d.id,
                        password_hash=hash_password(DEMO_PASSWORD)))
    db.commit()
    seed_department_teams(db)
    return jurs


TEAM_CATEGORIES = ("electricity", "water", "sanitation", "roads", "drainage")
FIELD_NAMES = ["Ravi Teja", "Suresh Babu", "Lakshmi Prasanna", "Naga Raju", "Durga Rao", "Padma Kumari",
               "Satish Varma", "Anil Kumar", "Bhavani Devi", "Kiran Kumar", "Srinivas Rao", "Mounika"]


def seed_department_teams(db, town_code: str = "KKD", give_tasks: bool = False) -> list[str]:
    """Sample supervisor + two field staff for each main department of one town. Safe to run again."""
    from sqlalchemy import select as _select
    from .models import DepartmentTask
    town = db.scalar(_select(Jurisdiction).where(Jurisdiction.code == town_code))
    if town is None:
        return []
    names = iter(FIELD_NAMES * 4)
    created = []
    for d in db.scalars(_select(Department).where(Department.jurisdiction_id == town.id,
                                                  Department.category.in_(TEAM_CATEGORIES)).order_by(Department.code)).all():
        suffix = d.code.split("-", 1)[-1].lower()
        accounts = [("supervisor", f"sup.{suffix}.{town.name.lower()}@grievance.gov.in", "Supervisor"),
                    ("field_staff", f"field1.{suffix}.{town.name.lower()}@grievance.gov.in", "Field Technician"),
                    ("field_staff", f"field2.{suffix}.{town.name.lower()}@grievance.gov.in", "Field Technician")]
        for role, email, title in accounts:
            if db.scalar(_select(User).where(User.email == email)):
                continue
            db.add(User(email=email, full_name=next(names), role=role, designation=f"{title}, {d.name}",
                        jurisdiction_id=town.id, department_id=d.id, password_hash=hash_password(DEMO_PASSWORD)))
            created.append(email)
        db.flush()
        if give_tasks:  # sample data: hand a couple of unassigned open tasks to the first field staff member
            field1 = db.scalar(_select(User).where(User.email == accounts[1][1]))
            for t in db.scalars(_select(DepartmentTask).where(
                    DepartmentTask.department_id == d.id, DepartmentTask.assigned_to_id.is_(None),
                    DepartmentTask.status.in_(("pending", "in_progress", "blocked"))).limit(2)).all():
                t.assigned_to_id = field1.id
    db.commit()
    return created


def seed_complaints(jurs: dict) -> None:
    from .ai.graph import run_pipeline

    rng = random.Random(42)
    now = datetime.now(timezone.utc)
    parents: dict[str, int] = {}
    for idx, (jcode, cat, title, desc, (dlat, dlng), days_ago, final) in enumerate(SAMPLES):
        j = jurs[jcode]
        created = now - timedelta(days=days_ago, hours=rng.randint(0, 10))
        photo = placeholder_photo(cat, desc)
        with SessionLocal() as db:
            c = Complaint(tracking_code=f"GRV-SEED{idx + 1:04d}", citizen_name=rng.choice(["Ramu", "Sita", "Kiran", "Bhavani", "Naresh", "Jyothi"]),
                          citizen_phone=f"98{rng.randint(10000000, 99999999)}", description=desc, title=title,
                          citizen_category=cat, latitude=j.center_lat + dlat, longitude=j.center_lng + dlng,
                          location_source="gps", location_accuracy_m=12, created_at=created, updated_at=created)
            db.add(c)
            db.flush()
            stored = storage.store_bytes(photo, "photo.jpg", "image/jpeg", f"complaints/{c.tracking_code}")
            db.add(Evidence(complaint_id=c.id, kind="photo", url=stored.url, storage_provider=stored.provider,
                            storage_key=stored.key, filename="photo.jpg", content_type="image/jpeg", size_bytes=stored.size_bytes))
            db.add(Notification(audience="citizen", complaint_id=c.id, title="Complaint received",
                                message=f"Your complaint {c.tracking_code} has been registered.", created_at=created))
            db.commit()
            cid = c.id
        run_pipeline(cid, [photo])
        apply_workflow(cid, final, created, parents, rng)
        print(f"  {jcode} {final:15s} complaint #{cid}")


def apply_workflow(cid: int, final: str, created: datetime, parents: dict, rng: random.Random) -> None:
    """Move a seeded complaint through the official workflow with realistic timestamps."""
    with SessionLocal() as db:
        c = db.get(Complaint, cid)
        case = c.case
        lead = db.query(User).filter_by(role="jurisdiction_lead", jurisdiction_id=c.jurisdiction_id).first()
        key = f"{c.jurisdiction_id}:{c.category}"
        if final in ("under_review",):
            parents.setdefault(key, cid)
            db.commit()
            return
        if final == "rejected":
            c.status, c.closed_at = "rejected", created + timedelta(hours=6)
            db.add(Approval(complaint_id=c.id, approval_type="rejection", requested_by_id=lead.id, decided_by_id=lead.id,
                            decision="approved", request_notes="Not a genuine complaint (test submission).",
                            decision_notes="Not a genuine complaint (test submission).", decided_at=c.closed_at))
            if case:
                case.review_status, case.reviewed_by_id, case.reviewed_at = "rejected", lead.id, c.closed_at
            db.add(Notification(audience="citizen", complaint_id=c.id, title="Complaint not taken up",
                                message="Reason: Not a genuine complaint (test submission).", created_at=c.closed_at))
            db.commit()
            return
        if final == "duplicate":
            parent_id = (case.report.get("duplicates", {}) or {}).get("duplicate_of_id") if case else None
            parent_id = parent_id or parents.get(key)
            if parent_id:
                parent = db.get(Complaint, parent_id)
                c.duplicate_of_id, c.status, c.closed_at = parent.id, "duplicate", created + timedelta(hours=3)
                parent.duplicate_count += 1
                if case:
                    case.review_status, case.reviewed_by_id, case.reviewed_at = "accepted", lead.id, c.closed_at
                db.add(Notification(audience="citizen", complaint_id=c.id, title="Merged with an existing complaint",
                                    message=f"The same issue was already reported as {parent.tracking_code}.", created_at=c.closed_at))
                db.commit()
                return
            final = "assigned"

        parents.setdefault(key, cid)
        assigned_at = created + timedelta(hours=rng.randint(2, 12))
        tasks: list[DepartmentTask] = []
        for i, t in enumerate((case.recommended_tasks if case else []) or []):
            if not t.get("department_id"):
                continue
            task = DepartmentTask(complaint_id=c.id, department_id=t["department_id"], title=t["title"],
                                  description=t.get("description", ""), priority=c.priority, sequence=i + 1, ai_generated=True,
                                  assigned_by_id=lead.id, created_at=assigned_at, updated_at=assigned_at,
                                  due_at=assigned_at + timedelta(hours=t.get("estimated_hours", 48)))
            db.add(task)
            db.flush()
            for d in t.get("depends_on", []):
                if d < len(tasks):
                    db.add(TaskDependency(task_id=task.id, depends_on_task_id=tasks[d].id))
            db.add(SLARecord(complaint_id=c.id, task_id=task.id, sla_hours=t.get("estimated_hours", 48), due_at=task.due_at, created_at=assigned_at))
            tasks.append(task)
        c.status = "assigned"
        if case:
            case.review_status, case.reviewed_by_id, case.reviewed_at = "accepted", lead.id, assigned_at
        db.add(Notification(audience="citizen", complaint_id=c.id, title="Work assigned",
                            message=f"Your complaint has been assigned to {c.department.name if c.department else 'the department'}.", created_at=assigned_at))

        if final in ("in_progress", "pending_closure", "closed") and tasks:
            c.status = "in_progress"
            done_count = len(tasks) if final in ("pending_closure", "closed") else max(1, len(tasks) // 2)
            cursor = assigned_at
            for t in tasks[:done_count]:
                t.status, t.started_at = "completed", cursor + timedelta(hours=2)
                cursor = cursor + timedelta(hours=rng.randint(6, 30))
                t.completed_at = min(cursor, datetime.now(timezone.utc) - timedelta(hours=1))
                t.completion_notes = rng.choice(["Work completed and site cleaned.", "Repaired and verified on site.",
                                                 "Completed; photos attached in field register.", "Done with available material; monitoring."])
            if done_count < len(tasks):
                tasks[done_count].status, tasks[done_count].started_at = "in_progress", cursor
            if final in ("pending_closure", "closed"):
                c.status, c.resolved_at = "pending_closure", cursor
                appr = Approval(complaint_id=c.id, approval_type="closure", requested_by_id=lead.id,
                                request_notes="All department tasks completed", created_at=cursor)
                db.add(appr)
                if final == "closed":
                    closed_at = min(cursor + timedelta(hours=8), datetime.now(timezone.utc))
                    appr.decision, appr.decided_by_id, appr.decided_at = "approved", lead.id, closed_at
                    appr.decision_notes = "Verified on site. Closing."
                    c.status, c.closed_at = "closed", closed_at
                    db.add(Notification(audience="citizen", complaint_id=c.id, title="Complaint resolved and closed",
                                        message="Thank you for reporting. The issue has been verified as resolved.", created_at=closed_at))
        db.commit()

    # keep the vector store's status metadata in sync for RAG
    from .ai import vectorstore
    with SessionLocal() as db:
        c = db.get(Complaint, cid)
        vectorstore.upsert_complaint(c.id, vectorstore.complaint_document({
            "category": c.category, "title": c.title, "description": c.description, "address": c.address, "landmark": c.landmark}),
            {"jurisdiction_id": c.jurisdiction_id, "category": c.category, "status": c.status, "lat": c.latitude, "lng": c.longitude})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="drop all tables and re-seed")
    parser.add_argument("--with-llm", action="store_true", help="use the configured LLM while seeding")
    parser.add_argument("--no-complaints", action="store_true", help="only create jurisdictions, departments and users")
    parser.add_argument("--teams", action="store_true",
                        help="add sample supervisor and field staff accounts to an existing database, then stop")
    args = parser.parse_args()

    if args.teams:
        init_db()
        with SessionLocal() as db:
            created = seed_department_teams(db, give_tasks=True)
        print(f"Added {len(created)} sample staff accounts (password {DEMO_PASSWORD}):")
        for e in created:
            print("  ", e)
        return

    if not args.with_llm:  # keep seeding fast and free
        settings.llm_base_url = ""
    if args.reset:
        print("Dropping all tables ...")
        Base.metadata.drop_all(bind=engine)
        shutil.rmtree(settings.chroma_dir, ignore_errors=True)
    init_db()
    with SessionLocal() as db:
        if db.query(Jurisdiction).count():
            print("Database already has data. Use --reset to re-seed.")
            return
        print("Creating jurisdictions, departments and users ...")
        jurs = seed_organisation(db)
    if not args.no_complaints:
        print("Creating sample complaints (running the agent pipeline for each) ...")
        seed_complaints(jurs)
    from .services.sla import run_sla_check
    with SessionLocal() as db:
        print("SLA check:", run_sla_check(db))
    print(f"\nDone. Admin login: admin@grievance.gov.in / {ADMIN_PASSWORD}")
    print(f"Kakinada lead: lead.kakinada@grievance.gov.in / {DEMO_PASSWORD}")
    print(f"Kakinada roads officer: rd.kakinada@grievance.gov.in / {DEMO_PASSWORD}")
    print(f"Kakinada electricity supervisor: sup.el.kakinada@grievance.gov.in / {DEMO_PASSWORD}")
    print(f"Kakinada electricity field staff: field1.el.kakinada@grievance.gov.in / {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
