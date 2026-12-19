"""Geo helpers: distance, photo EXIF GPS, optional reverse geocoding."""
import io
import logging
import math
from datetime import datetime

import httpx
from PIL import ExifTags, Image

from ..config import get_settings

log = logging.getLogger(__name__)
settings = get_settings()
EARTH_RADIUS_M = 6_371_000


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def bounding_box(lat: float, lng: float, radius_m: float) -> tuple[float, float, float, float]:
    dlat = radius_m / 111_320
    dlng = radius_m / (111_320 * max(math.cos(math.radians(lat)), 0.01))
    return lat - dlat, lat + dlat, lng - dlng, lng + dlng


def valid_coords(lat: float | None, lng: float | None) -> bool:
    return lat is not None and lng is not None and -90 <= lat <= 90 and -180 <= lng <= 180 and not (lat == 0 and lng == 0)


def _to_degrees(value) -> float:
    d, mnt, s = (float(x) for x in value)
    return d + mnt / 60 + s / 3600


def read_exif(data: bytes) -> dict:
    """Return {'lat','lng','captured_at'} from a photo's EXIF block when present."""
    out: dict = {}
    try:
        img = Image.open(io.BytesIO(data))
        exif = img.getexif()
        if not exif:
            return out
        gps = exif.get_ifd(0x8825)
        if gps and 2 in gps and 4 in gps:
            lat = _to_degrees(gps[2]) * (-1 if gps.get(1) in ("S", b"S") else 1)
            lng = _to_degrees(gps[4]) * (-1 if gps.get(3) in ("W", b"W") else 1)
            if valid_coords(lat, lng):
                out["lat"], out["lng"] = round(lat, 7), round(lng, 7)
        sub = exif.get_ifd(0x8769)
        raw_dt = sub.get(ExifTags.Base.DateTimeOriginal) or exif.get(ExifTags.Base.DateTime)
        if raw_dt:
            try:
                out["captured_at"] = datetime.strptime(str(raw_dt), "%Y:%m:%d %H:%M:%S")
            except ValueError:
                pass
    except Exception as exc:  # corrupt or unsupported EXIF must never block a complaint
        log.debug("EXIF read failed: %s", exc)
    return out


def reverse_geocode(lat: float, lng: float) -> str:
    """Best-effort address lookup. Disabled unless GEOCODING_PROVIDER=nominatim."""
    if settings.geocoding_provider != "nominatim":
        return ""
    try:
        resp = httpx.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lng, "format": "jsonv2", "zoom": 17},
            headers={"User-Agent": settings.nominatim_user_agent},
            timeout=8,
        )
        resp.raise_for_status()
        return str(resp.json().get("display_name", ""))[:300]
    except Exception as exc:
        log.warning("Reverse geocoding failed: %s", exc)
        return ""


# ---- boundaries (GeoJSON, coordinates are [lng, lat]) -----------------------------
class BoundaryError(ValueError):
    pass


def _polygons(geom: dict | None) -> list[list[list[list[float]]]]:
    """Every polygon of a Polygon / MultiPolygon geometry, each as [outer ring, *holes]."""
    if not geom:
        return []
    if geom.get("type") == "Polygon":
        return [geom.get("coordinates") or []]
    if geom.get("type") == "MultiPolygon":
        return list(geom.get("coordinates") or [])
    return []


def _in_ring(lng: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi:
            inside = not inside
        j = i
    return inside


def point_in_boundary(lat: float, lng: float, geom: dict | None) -> bool:
    for poly in _polygons(geom):
        if poly and _in_ring(lng, lat, poly[0]) and not any(_in_ring(lng, lat, hole) for hole in poly[1:]):
            return True
    return False


def boundary_area(geom: dict | None) -> float:
    """Approximate area in km² (good enough to prefer the most specific of two overlapping areas)."""
    total = 0.0
    for poly in _polygons(geom):
        for k, ring in enumerate(poly):
            if len(ring) < 3:
                continue
            lat0 = math.radians(sum(p[1] for p in ring) / len(ring))
            kx, ky = 111.32 * math.cos(lat0), 110.57
            a = sum((ring[i][0] * kx) * (ring[i + 1][1] * ky) - (ring[i + 1][0] * kx) * (ring[i][1] * ky)
                    for i in range(len(ring) - 1))
            total += abs(a) / 2 * (1 if k == 0 else -1)
    return max(total, 0.0)


def boundary_center(geom: dict | None) -> tuple[float, float] | None:
    pts = [p for poly in _polygons(geom) for p in (poly[0] if poly else [])]
    if not pts:
        return None
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def _clean_ring(ring) -> list[list[float]]:
    if not isinstance(ring, list):
        raise BoundaryError("A boundary ring must be a list of points")
    pts: list[list[float]] = []
    for p in ring:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise BoundaryError("Each boundary point needs a longitude and a latitude")
        lng, lat = float(p[0]), float(p[1])
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            raise BoundaryError(f"Point ({lng}, {lat}) is not a valid longitude/latitude")
        pts.append([round(lng, 7), round(lat, 7)])
    if len(pts) >= 2 and pts[0] != pts[-1]:
        pts.append(pts[0])
    if len(pts) < 4:
        raise BoundaryError("A boundary needs at least 3 different points")
    if len(pts) <= 600 and _self_intersects(pts):  # hand-drawn shapes; large official files are trusted
        raise BoundaryError("The boundary lines cross each other. Redraw it by clicking the corners in order around the area.")
    return pts


def _segments_cross(a, b, c, d) -> bool:
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (v > 1e-15) - (v < -1e-15)
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def _self_intersects(ring: list[list[float]]) -> bool:
    """True when two non-neighbouring edges of a closed ring cross (a 'bow-tie' shape)."""
    n = len(ring) - 1  # number of edges
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue  # first and last edges share the closing point
            if _segments_cross(ring[i], ring[i + 1], ring[j], ring[j + 1]):
                return True
    return False


def normalize_boundary(obj: dict | None) -> dict | None:
    """Accept a GeoJSON Polygon, MultiPolygon, Feature or FeatureCollection; return a Polygon or MultiPolygon."""
    if obj is None:
        return None
    if not isinstance(obj, dict):
        raise BoundaryError("Boundary must be GeoJSON")
    kind = obj.get("type")
    if kind == "Feature":
        return normalize_boundary(obj.get("geometry"))
    if kind == "FeatureCollection":
        polys = []
        for f in obj.get("features") or []:
            g = normalize_boundary((f or {}).get("geometry"))
            if g:
                polys.extend(_polygons(g))
        if not polys:
            raise BoundaryError("The file has no polygon shapes")
        return {"type": "Polygon", "coordinates": polys[0]} if len(polys) == 1 else {"type": "MultiPolygon", "coordinates": polys}
    if kind == "GeometryCollection":
        return normalize_boundary({"type": "FeatureCollection", "features": [{"geometry": g} for g in obj.get("geometries") or []]})
    if kind == "Polygon":
        rings = obj.get("coordinates") or []
        if not rings:
            raise BoundaryError("Polygon has no points")
        return {"type": "Polygon", "coordinates": [_clean_ring(r) for r in rings]}
    if kind == "MultiPolygon":
        polys = [[_clean_ring(r) for r in poly] for poly in obj.get("coordinates") or [] if poly]
        if not polys:
            raise BoundaryError("MultiPolygon has no points")
        return {"type": "MultiPolygon", "coordinates": polys}
    raise BoundaryError(f"Unsupported shape '{kind}'. Draw an area or upload a polygon (GeoJSON or KML).")
