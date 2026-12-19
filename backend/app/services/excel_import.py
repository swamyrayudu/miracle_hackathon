"""Read a district workbook (Excel .xlsx or CSV) into editable records, check them, and save them.

Sheets and columns are recognised by their headings, so the workbook does not need a fixed layout:
a sheet can be a flat list (District | Mandal | Department | Office | Address | Phone | Lat | Long) or a
simple list such as a sheet called "Mandals" with a "Name" column. Nothing is invented: coordinates
are taken only from the file, and imported offices never have routing switched on.
"""
import csv
import io
import re
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CATEGORIES, AdminArea, Department, Jurisdiction, Office
from .routing import level_of

FIELDS = ["district", "local_body", "local_body_type", "mandal", "ward", "village", "department", "category",
          "office", "office_code", "address", "phone", "email", "latitude", "longitude", "notes"]
FIELD_LABELS = {
    "district": "District", "local_body": "Municipality / Corporation", "local_body_type": "Local body type",
    "mandal": "Mandal", "ward": "Ward", "village": "Village / Panchayat", "department": "Department",
    "category": "Category", "office": "Office name", "office_code": "Office code", "address": "Address",
    "phone": "Phone", "email": "Email", "latitude": "Latitude", "longitude": "Longitude", "notes": "Notes",
}
SYNONYMS: dict[str, list[str]] = {
    "district": ["district", "district name", "dist", "zilla"],
    "local_body": ["municipality", "municipal corporation", "corporation", "ulb", "ulb name", "urban local body",
                   "local body", "local body name", "municipal", "nagar panchayat", "town", "city"],
    "local_body_type": ["ulb type", "body type", "local body type", "type of ulb", "municipality type", "grade"],
    "mandal": ["mandal", "mandal name", "mandalam", "tehsil", "taluk", "block"],
    "ward": ["ward", "ward no", "ward number", "ward name", "election ward"],
    "village": ["village", "village name", "gram panchayat", "panchayat", "gp", "habitation", "revenue village"],
    "department": ["department", "department name", "dept", "dept name", "organisation", "organization", "agency"],
    "category": ["category", "service", "service type", "complaint type", "sector"],
    "office": ["office", "office name", "section", "section office", "sub division", "subdivision", "sub station",
               "substation", "unit", "circle office", "division office"],
    "office_code": ["office code", "section code", "office id", "code"],
    "address": ["address", "office address", "postal address", "full address"],
    "phone": ["phone", "phone no", "phone number", "mobile", "mobile no", "mobile number", "contact", "contact no",
              "contact number", "telephone", "landline", "cell", "helpline"],
    "email": ["email", "e mail", "email id", "mail id", "mail"],
    "latitude": ["latitude", "lat"],
    "longitude": ["longitude", "long", "lng", "lon"],
    "_coords": ["coordinates", "gps", "lat long", "latlong", "lat lng", "geo location", "geolocation", "location coordinates"],
    "_name": ["name"],
    "notes": ["notes", "note", "remarks", "comments", "coordinate source status", "coordinate source", "location source",
              "source status", "location notes"],
    "_skip": ["s no", "sl no", "sr no", "s no.", "serial no", "sno", "slno", "sl"],
}
SHEET_HINTS = [  # sheet name word -> field used for a plain "Name" column
    ("district", "district"), ("mandal", "mandal"), ("municipal", "local_body"), ("ulb", "local_body"),
    ("corporation", "local_body"), ("ward", "ward"), ("village", "village"), ("panchayat", "village"),
    ("department", "department"), ("dept", "department"), ("office", "office"), ("section", "office"),
]
CATEGORY_WORDS = [
    ("electricity", ["electric", "power", "apepdcl", "apspdcl", "apcpdcl", "transco", "discom", "street light", "vidyut"]),
    ("drainage", ["drain", "sewer", "sewerage", "ugd", "underground drainage", "storm water"]),
    ("water", ["water", "rws", "rwss", "drinking", "irrigation", "ground water"]),
    ("sanitation", ["sanitation", "public health", "solid waste", "swm", "health", "conservancy"]),
    ("construction", ["town planning", "planning", "building", "construction", "urban development", "tp"]),
    ("roads", ["road", "r&b", "r & b", "rnb", "highway", "engineering", "panchayat raj", "pr engg", "pwd", "works"]),
]
NAME_NOISE = re.compile(r"\b(municipal corporation|municipality|corporation|nagar panchayat|mandal|district|"
                        r"gram panchayat|village|ward|m\.?c\.?|\(m\)|\(mc\)|\(u\)|\(r\))\b", re.I)


# A department column holding just the type of work ("Electricity") means "this town's department for that work".
GENERIC_DEPARTMENT_NAMES = {
    "roads", "road", "roads and buildings", "water", "water supply", "electricity", "power", "sanitation", "drainage",
    "construction", "town planning", "public services", "other", "other public services",
}


class ImportError_(ValueError):
    pass


# ---------------------------------------------------------------------------- reading
def _norm_header(v) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9& ]+", " ", str(v or "").lower())).strip()


def _match_field(header: str) -> tuple[str | None, float]:
    h = _norm_header(header)
    if not h:
        return None, 0
    best, score = None, 0.0
    for field, syns in SYNONYMS.items():
        for syn in syns:
            if h == syn:
                s = 3 + len(syn) / 100
            elif re.search(rf"(^| ){re.escape(syn)}( |$)", h):
                s = 2 + len(syn) / 100
            else:
                continue
            if s > score:
                best, score = field, s
    return best, score


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):  # whole numbers (ward numbers, phone numbers) without ".0"
        return str(int(v)) if v.is_integer() else repr(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _sheet_rows_xlsx(data: bytes) -> list[tuple[str, list[list[str]]]]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:
        raise ImportError_("This file could not be opened as an Excel workbook (.xlsx). If it is an old .xls file, "
                           "open it in Excel and save it as .xlsx first.") from exc
    out = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        rows = [[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)]
        for rng in ws.merged_cells.ranges:  # merged cells: copy the value into every covered cell
            value = rows[rng.min_row - 1][rng.min_col - 1] if rng.min_row - 1 < len(rows) else ""
            for r in range(rng.min_row - 1, min(rng.max_row, len(rows))):
                for c in range(rng.min_col - 1, rng.max_col):
                    while len(rows[r]) <= c:
                        rows[r].append("")
                    rows[r][c] = value
        out.append((ws.title, rows))
    return out


def _sheet_rows_csv(data: bytes) -> list[tuple[str, list[list[str]]]]:
    text = data.decode("utf-8-sig", errors="replace")
    return [("CSV", [[_cell(v) for v in row] for row in csv.reader(io.StringIO(text))])]


def _header(rows: list[list[str]], sheet: str) -> tuple[int, dict[int, str]] | None:
    hint = next((f for word, f in SHEET_HINTS if word in sheet.lower()), None)
    best = None
    for i, row in enumerate(rows[:15]):
        mapping: dict[int, tuple[str, float]] = {}
        for j, cell in enumerate(row):
            field, score = _match_field(cell)
            if field == "_name":
                field = hint
            if field and field != "_skip":
                mapping[j] = (field, score)
        # one column per field: keep the best-scoring column
        by_field: dict[str, tuple[int, float]] = {}
        for j, (f, s) in mapping.items():
            if f not in by_field or s > by_field[f][1]:
                by_field[f] = (j, s)
        cols = {j: f for f, (j, _) in by_field.items()}
        useful = [f for f in cols.values() if not f.startswith("_") or f == "_coords"]
        if len(useful) >= 2 or (len(useful) == 1 and hint):
            if best is None or len(useful) > len(best[1]):
                best = (i, cols)
    return best


def _split_coords(v: str) -> tuple[str, str]:
    nums = re.findall(r"-?\d+(?:\.\d+)?", v or "")
    return (nums[0], nums[1]) if len(nums) >= 2 else ("", "")


def read_workbook(data: bytes, filename: str) -> dict:
    name = (filename or "").lower()
    if name.endswith(".csv"):
        sheets = _sheet_rows_csv(data)
    elif name.endswith((".xlsx", ".xlsm")):
        sheets = _sheet_rows_xlsx(data)
    elif name.endswith(".xls"):
        raise ImportError_("Old .xls files are not supported. Open the file in Excel and save it as .xlsx.")
    else:
        raise ImportError_("Upload an Excel workbook (.xlsx) or a CSV file.")

    records, sheet_info = [], []
    for sheet, rows in sheets:
        found = _header(rows, sheet)
        if not found:
            sheet_info.append({"sheet": sheet, "used": False, "rows": 0,
                               "reason": "No recognisable column headings (district, mandal, department, office ...)"})
            continue
        head_idx, cols = found
        count = 0
        last_district = ""
        for r_i in range(head_idx + 1, len(rows)):
            row = rows[r_i]
            rec = {f: "" for f in FIELDS}
            for j, field in cols.items():
                val = row[j] if j < len(row) else ""
                if field == "_coords":
                    lat, lng = _split_coords(val)
                    rec["latitude"] = rec["latitude"] or lat
                    rec["longitude"] = rec["longitude"] or lng
                elif field in rec:
                    rec[field] = val
            if not any(rec[f] for f in FIELDS):
                continue
            # a district written once at the top of a group applies to the rows below it
            if rec["district"]:
                last_district = rec["district"]
            elif last_district and any(rec[f] for f in ("local_body", "mandal", "ward", "village", "department", "office")):
                rec["district"] = last_district
            records.append({"id": f"{sheet}!{r_i + 1}", "sheet": sheet, "row": r_i + 1, "include": True, **rec})
            count += 1
        sheet_info.append({"sheet": sheet, "used": True, "rows": count, "header_row": head_idx + 1,
                           "columns": {FIELD_LABELS.get(f, "Coordinates"): rows[head_idx][j] for j, f in cols.items()
                                       if not f.startswith("_") or f == "_coords"}})
    if not records:
        raise ImportError_("No usable rows were found. Check that the sheets have column headings such as "
                           "District, Mandal, Department, Office, Address.")
    return {"records": records, "sheets": sheet_info}


# ---------------------------------------------------------------------------- checking
def norm_name(v: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", NAME_NOISE.sub(" ", (v or "").lower()))).strip()


def guess_category(department: str, category: str) -> tuple[str, bool]:
    text = f"{category} {department}".lower()
    c = (category or "").strip().lower().replace(" ", "_")
    if c in CATEGORIES:
        return c, True
    if c in ("other", "others", "general"):
        return "public_services", True
    for cat, words in CATEGORY_WORDS:
        if any(w in text for w in words):
            return cat, True
    return "public_services", False


def _float(v: str) -> float | None:
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def kind_of(r: dict) -> str:
    if r.get("office"):
        return "office"
    if r.get("department") and any(r.get(k) for k in ("address", "phone", "email", "latitude", "office_code")):
        return "office"
    if r.get("department"):
        return "department"
    for k in ("village", "ward", "mandal", "local_body", "district"):
        if r.get(k):
            return k
    return "empty"


def owner_of(r: dict) -> tuple[str, str] | None:
    """Which body a department belongs to: the municipality if given, else the district, else the mandal."""
    for k in ("local_body", "district", "mandal"):
        if r.get(k):
            return k, r[k]
    return None


def _entity_key(r: dict, kind: str) -> str:
    owner = owner_of(r)
    o = f"{owner[0]}:{norm_name(owner[1])}" if owner else ""
    if kind == "office":
        return f"office|{o}|{norm_name(r.get('department', ''))}|{norm_name(r.get('office') or r.get('village') or r.get('ward') or r.get('mandal') or '')}"
    if kind == "department":
        return f"dept|{o}|{norm_name(r['department'])}"
    parent = norm_name(r.get("local_body") or r.get("mandal") or r.get("district") or "")
    return f"{kind}|{parent}|{norm_name(r.get(kind, ''))}"


def _existing_index(db: Session) -> dict:
    jur = {(level_of(j), norm_name(j.name)): j for j in db.scalars(select(Jurisdiction))}
    depts = {(d.jurisdiction_id, norm_name(d.name)): d for d in db.scalars(select(Department))}
    offices = {(o.department_id, norm_name(o.name)): o for o in db.scalars(select(Office))}
    return {"jur": jur, "dept": depts, "office": offices}


def check_records(db: Session, records: list[dict]) -> dict:
    idx = _existing_index(db)
    seen: dict[str, str] = {}
    counts: dict = defaultdict(int)
    for r in records:
        for f in FIELDS:
            r[f] = _cell(r.get(f))
        kind = kind_of(r)
        issues: list[dict] = []
        r["kind"] = kind
        if kind == "empty":
            issues.append({"level": "error", "field": "", "message": "Row has no district, municipality, mandal, ward, department or office"})
        if kind in ("office", "department"):
            if not r["department"]:
                issues.append({"level": "error", "field": "department", "message": "Office has no department"})
            if not owner_of(r):
                issues.append({"level": "error", "field": "district", "message": "Add the district or municipality this belongs to"})
            cat, known = guess_category(r["department"], r["category"])
            r["category_resolved"] = cat
            if not known:
                issues.append({"level": "warning", "field": "category",
                               "message": "Category not recognised - set to Other. Choose the right one if needed."})
        lat, lng = _float(r["latitude"]), _float(r["longitude"])
        if (r["latitude"] or r["longitude"]) and (lat is None or lng is None):
            issues.append({"level": "error", "field": "latitude", "message": "Latitude and longitude must both be numbers"})
        elif lat is not None and lng is not None and not (6 <= lat <= 38 and 68 <= lng <= 98):
            issues.append({"level": "error", "field": "latitude", "message": "Coordinates are outside India - check the order (latitude first)"})
        elif kind == "office" and lat is None:
            issues.append({"level": "warning", "field": "latitude", "message": "No map location - place the office on the map before enabling routing"})
        if r["email"] and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", r["email"]):
            issues.append({"level": "warning", "field": "email", "message": "Email address looks wrong"})

        if kind != "empty":
            key = _entity_key(r, kind)
            if key in seen and r.get("include", True):
                issues.append({"level": "warning", "field": "", "message": f"Duplicate of row {seen[key]} - the two rows will be merged"})
                r["duplicate_of"] = seen[key]
                counts["duplicates"] += 1
            elif r.get("include", True):
                seen[key] = f"{r['sheet']} {r['row']}"
                r.pop("duplicate_of", None)
            r["exists"] = _exists(idx, r, kind)
            if r["exists"]:
                counts["existing"] += 1
                issues.append({"level": "info", "field": "", "message": "Already in the system - details will be updated"})

        r["issues"] = issues
        if r.get("include", True):
            counts["total"] += 1
            counts[kind] += 1
            if any(i["level"] == "error" for i in issues):
                counts["errors"] += 1
            if any(i["level"] == "warning" for i in issues):
                counts["warnings"] += 1
    _flag_shared_pins(records, counts)
    return {"records": records, "summary": dict(counts)}


def _flag_shared_pins(records: list[dict], counts: dict) -> None:
    """Different offices with exactly the same coordinates usually means an approximate (area-level) pin."""
    by_pin: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        lat, lng = _float(r["latitude"]), _float(r["longitude"])
        if r.get("include", True) and r["kind"] == "office" and lat is not None and lng is not None and not r.get("duplicate_of"):
            by_pin[(round(lat, 5), round(lng, 5))].append(r)
    for group in by_pin.values():
        if len({norm_name(office_name(r)) for r in group}) < 2:
            continue
        for r in group:
            others = ", ".join(f"row {o['row']}" for o in group if o is not r)
            had_warning = any(i["level"] == "warning" for i in r["issues"])
            r["issues"].append({"level": "warning", "field": "latitude",
                                "message": f"Same map pin as {others} - check this office's exact spot on the map"})
            if not had_warning:
                counts["warnings"] += 1
    counts["shared_pins"] = sum(len(g) for g in by_pin.values() if len({norm_name(office_name(r)) for r in g}) > 1)
    if not counts["shared_pins"]:
        del counts["shared_pins"]


def _exists(idx: dict, r: dict, kind: str) -> bool:
    if kind in ("district", "local_body", "mandal"):
        lvl = {"district": "district", "local_body": "municipality", "mandal": "mandal"}[kind]
        return (lvl, norm_name(r[kind])) in idx["jur"]
    if kind in ("department", "office"):
        owner = owner_of(r)
        if not owner:
            return False
        lvl = {"district": "district", "local_body": "municipality", "mandal": "mandal"}[owner[0]]
        j = idx["jur"].get((lvl, norm_name(owner[1])))
        d = idx["dept"].get((j.id, norm_name(r["department"]))) if j else None
        if kind == "department":
            return d is not None
        return d is not None and (d.id, norm_name(office_name(r))) in idx["office"]
    return False


def office_name(r: dict) -> str:
    if r.get("office"):
        return r["office"]
    place = r.get("village") or r.get("ward") or r.get("mandal") or r.get("local_body") or r.get("district")
    return f"{r['department']} office" + (f", {place}" if place else "")


# ---------------------------------------------------------------------------- saving
def _code(db: Session, model, base: str) -> str:
    base = re.sub(r"[^A-Z0-9-]", "", base.upper())[:20] or "X"
    code, n = base, 2
    while db.scalar(select(func.count()).select_from(model).where(model.code == code)):
        code, n = f"{base[:17]}{n}", n + 1
    return code


def _abbr(name: str, size: int = 3) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name) if w.lower() not in ("of", "and", "the", "&")]
    if len(words) >= 2:
        return "".join(w[0] for w in words)[:size + 1].upper()
    return (words[0][:size] if words else "X").upper()


class Saver:
    def __init__(self, db: Session):
        self.db = db
        self.idx = _existing_index(db)
        self.stats: dict = defaultdict(int)
        self.need_location: list[str] = []
        self.linked: set[int] = set()

    def jurisdiction(self, level: str, name: str, body_type: str = "", parent: Jurisdiction | None = None) -> Jurisdiction:
        key = (level, norm_name(name))
        j = self.idx["jur"].get(key)
        if j is None:
            if not body_type:
                body_type = {"district": "District", "mandal": "Mandal"}.get(level) or (
                    "Municipal Corporation" if "corporation" in name.lower() else "Municipality")
            suffix = {"district": "-D", "mandal": "-M"}.get(level, "")
            j = Jurisdiction(code=_code(self.db, Jurisdiction, _abbr(name) + suffix), name=name.strip(), body_type=body_type,
                             district=parent.name if parent else (name if level == "district" else ""),
                             parent_id=parent.id if parent else None, source="excel")
            self.db.add(j)
            self.db.flush()
            self.idx["jur"][key] = j
            self.stats[f"{level}_created"] += 1
        else:
            if parent and not j.parent_id and parent.id != j.id:
                j.parent_id = parent.id
            if parent and not j.district:
                j.district = parent.name
            if body_type and j.source == "excel":
                j.body_type = body_type
        return j

    def link_district(self, district: Jurisdiction) -> None:
        """Existing towns already recorded as being in this district (e.g. the seeded municipalities) become part of it,
        so district-level departments and their offices cover them too."""
        if district.id in self.linked:
            return
        self.linked.add(district.id)
        for j in self.db.scalars(select(Jurisdiction).where(Jurisdiction.parent_id.is_(None), Jurisdiction.id != district.id)):
            if level_of(j) != "district" and norm_name(j.district or "") == norm_name(district.name):
                j.parent_id = district.id
                self.stats["linked_to_district"] += 1

    def save(self, r: dict) -> None:
        district = self.jurisdiction("district", r["district"]) if r["district"] else None
        if district is not None:
            self.db.flush()
            self.link_district(district)
        local = self.jurisdiction("municipality", r["local_body"], r["local_body_type"], district) if r["local_body"] else None
        mandal = self.jurisdiction("mandal", r["mandal"], "", district) if r["mandal"] else None
        area = None
        for kind, parent in (("ward", local or mandal), ("village", mandal or local)):
            if r[kind]:
                area = self.area(kind, r[kind], parent)
        if r["kind"] not in ("department", "office"):
            return
        owner = local or district or mandal
        dept = self.department(owner, r)
        if r["kind"] == "office":
            self.office(dept, r, area)

    def area(self, kind: str, name: str, parent: Jurisdiction | None) -> AdminArea:
        q = select(AdminArea).where(AdminArea.kind == kind, func.lower(AdminArea.name) == name.strip().lower())
        q = q.where(AdminArea.jurisdiction_id == parent.id) if parent else q.where(AdminArea.jurisdiction_id.is_(None))
        a = self.db.scalar(q)
        if a is None:
            a = AdminArea(kind=kind, name=name.strip(), jurisdiction_id=parent.id if parent else None, source="excel")
            self.db.add(a)
            self.db.flush()
            self.stats[f"{kind}_created"] += 1
        return a

    def department(self, owner: Jurisdiction, r: dict) -> Department:
        key = (owner.id, norm_name(r["department"]))
        d = self.idx["dept"].get(key)
        category, _ = guess_category(r["department"], r["category"])
        if d is None and norm_name(r["department"]) in GENERIC_DEPARTMENT_NAMES:
            same_type = list({x.id: x for x in self.idx["dept"].values()
                              if x.jurisdiction_id == owner.id and x.category == category}.values())
            if len(same_type) == 1:
                d = self.idx["dept"][key] = same_type[0]
                self.stats["department_matched"] += 1
        if d is None:
            d = Department(jurisdiction_id=owner.id, name=r["department"].strip(), category=category,
                           code=_code(self.db, Department, f"{owner.code}-{_abbr(r['department'], 3)}"), source="excel")
            self.db.add(d)
            self.db.flush()
            self.idx["dept"][key] = d
            self.stats["department_created"] += 1
        elif r["category"]:
            d.category = category
        return d

    def office(self, dept: Department, r: dict, area: AdminArea | None) -> Office:
        name = office_name(r)
        key = (dept.id, norm_name(name))
        o = self.idx["office"].get(key)
        created = o is None
        if created:
            o = Office(department_id=dept.id, name=name.strip(), source="excel")
            self.db.add(o)
            self.idx["office"][key] = o
        for field in ("address", "phone", "email"):
            if r[field]:
                setattr(o, field, r[field][:400])
        if r["office_code"]:
            o.code = r["office_code"][:40]
        if r["notes"]:
            o.notes = r["notes"][:2000]
        if area is not None:
            o.area_id = area.id
        lat, lng = _float(r["latitude"]), _float(r["longitude"])
        if lat is not None and lng is not None and not o.location_verified:
            o.latitude, o.longitude = lat, lng  # from the file; still needs checking on the map
        self.db.flush()
        self.stats["office_created" if created else "office_updated"] += 1
        if o.latitude is None:
            self.need_location.append(o.name)
        return o


def save_records(db: Session, records: list[dict]) -> dict:
    checked = check_records(db, [r for r in records if r.get("include", True)])
    bad = [r for r in checked["records"] if any(i["level"] == "error" for i in r["issues"])]
    if bad:
        rows = ", ".join(f"{r['sheet']} row {r['row']}" for r in bad[:5])
        raise ImportError_(f"{len(bad)} row(s) still have errors ({rows}{'…' if len(bad) > 5 else ''}). "
                           "Fix them or untick them before saving.")
    saver = Saver(db)
    for r in checked["records"]:
        saver.save(r)
    db.commit()
    return {"saved_rows": len(checked["records"]), "created": dict(saver.stats),
            "offices_without_location": sorted(set(saver.need_location))[:200]}


def template_workbook() -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Offices"
    headers = ["District", "Municipality / Corporation", "Local body type", "Mandal", "Ward", "Village",
               "Department", "Category", "Office name", "Office code", "Address", "Phone", "Email", "Latitude", "Longitude", "Notes"]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2563EB")
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(14, len(h) + 4)
    help_ws = wb.create_sheet("How to fill")
    for line in [
        "One row per office. Leave a cell empty if you do not know the value - do not guess coordinates.",
        "Category: roads, water, electricity, sanitation, drainage, construction or other (worked out from the department name if empty).",
        "Latitude / Longitude: decimal degrees, e.g. 16.9891 and 82.2475. Offices without them can be placed on the map later.",
        "Rows with only District / Mandal / Ward / Village create those areas.",
        "Imported offices are not used for routing until their location and service area are checked on the map.",
    ]:
        help_ws.append([line])
    help_ws.column_dimensions["A"].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
