"""Evidence storage: Cloudinary, Supabase Storage, or the local disk (dev fallback)."""
import io
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps

from ..config import get_settings

log = logging.getLogger(__name__)
settings = get_settings()

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
DOCUMENT_TYPES = {"application/pdf"}
MAX_IMAGE_SIDE = 1600


@dataclass
class StoredFile:
    url: str
    provider: str
    key: str
    filename: str
    content_type: str
    size_bytes: int
    data: bytes  # processed bytes, kept in memory so the AI agents can analyse them without re-downloading


def active_provider() -> str:
    p = settings.storage_provider.lower()
    if p != "auto":
        return p
    if settings.cloudinary_cloud_name and settings.cloudinary_api_key and settings.cloudinary_api_secret:
        return "cloudinary"
    if settings.supabase_api_url and settings.supabase_service_role_key:
        return "supabase"
    return "local"


async def read_upload(upload: UploadFile, allowed: set[str]) -> tuple[bytes, str]:
    content_type = (upload.content_type or "").lower()
    if content_type not in allowed:
        raise HTTPException(400, f"Unsupported file type '{content_type}' for {upload.filename}. Allowed: {', '.join(sorted(allowed))}")
    data = await upload.read()
    if not data:
        raise HTTPException(400, f"{upload.filename} is empty")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"{upload.filename} is larger than {settings.max_upload_mb} MB")
    return data, content_type


def normalize_image(data: bytes) -> bytes:
    """Validate the image, fix orientation, downscale and re-encode as JPEG (also strips EXIF/GPS metadata
    from the public copy; EXIF is read separately before this step)."""
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()
    except Exception:
        raise HTTPException(400, "One of the photos could not be read as an image")


def store_bytes(data: bytes, filename: str, content_type: str, folder: str) -> StoredFile:
    provider = active_provider()
    ext = ".jpg" if content_type.startswith("image/") else Path(filename).suffix.lower() or ".bin"
    key = f"{folder}/{uuid.uuid4().hex}{ext}"
    try:
        if provider == "cloudinary":
            import cloudinary
            import cloudinary.uploader

            cloudinary.config(
                cloud_name=settings.cloudinary_cloud_name,
                api_key=settings.cloudinary_api_key,
                api_secret=settings.cloudinary_api_secret,
                secure=True,
            )
            res = cloudinary.uploader.upload(
                data, folder=f"grievance/{folder}", resource_type="image" if content_type.startswith("image/") else "raw"
            )
            return StoredFile(res["secure_url"], "cloudinary", res["public_id"], filename, content_type, len(data), data)

        if provider == "supabase":
            bucket = settings.supabase_storage_bucket
            base = settings.supabase_api_url
            resp = httpx.post(
                f"{base}/storage/v1/object/{bucket}/{key}",
                content=data,
                headers={
                    "Authorization": f"Bearer {settings.supabase_service_role_key}",
                    "apikey": settings.supabase_service_role_key,
                    "Content-Type": content_type,
                    "x-upsert": "false",
                },
                timeout=30,
            )
            resp.raise_for_status()
            return StoredFile(f"{base}/storage/v1/object/public/{bucket}/{key}", "supabase", key, filename, content_type, len(data), data)
    except HTTPException:
        raise
    except Exception as exc:
        # Never lose a citizen's complaint because cloud storage is misconfigured (wrong URL, missing bucket):
        # keep the file on this server and log loudly so the administrator fixes the setting.
        log.error("Upload to %s failed (%s); saved on the server's disk instead. Check the storage settings in .env.",
                  provider, str(exc)[:200])

    # local fallback
    path = Path(settings.local_upload_dir) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    url = f"{settings.public_base_url.rstrip('/')}/uploads/{key}"
    return StoredFile(url, "local", key, filename, content_type, len(data), data)


def load_bytes(provider: str, key: str, url: str) -> bytes | None:
    """Fetch stored bytes back (used when re-running analysis on an existing complaint)."""
    try:
        if provider == "local":
            p = Path(settings.local_upload_dir) / key
            return p.read_bytes() if p.exists() else None
        resp = httpx.get(url, timeout=30)
        resp.raise_for_status()
        return resp.content
    except Exception as exc:
        log.warning("Could not load evidence %s: %s", key, exc)
        return None
