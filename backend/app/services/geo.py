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
