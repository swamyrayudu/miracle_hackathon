"""Application settings, loaded from environment variables / backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Citizen Grievance AI"
    environment: str = "development"

    # --- Database (Supabase Postgres connection string) -----------------------
    # e.g. postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
    # Empty -> local SQLite file (development only).
    database_url: str = ""

    # --- Auth -----------------------------------------------------------------
    jwt_secret: str = "change-me-in-production"
    jwt_expire_minutes: int = 60 * 12

    # --- CORS / public URLs ---------------------------------------------------
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    public_base_url: str = "http://localhost:8000"

    # --- LLM (any OpenAI-compatible endpoint: Groq, OpenRouter, Together, Ollama, vLLM, HF router) ---
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""          # text reasoning model, e.g. llama-3.3-70b-versatile
    vision_model: str = ""       # open-source vision model, e.g. meta-llama/llama-4-scout-17b-16e-instruct or qwen2.5vl:7b
    llm_timeout_seconds: float = 60.0

    # Optional embeddings endpoint (OpenAI-compatible /embeddings). Empty -> built-in local hashing embeddings.
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = ""

    # --- Vector store (Chroma) ------------------------------------------------
    chroma_dir: str = str(BASE_DIR / "data" / "chroma")

    # --- Image / document storage --------------------------------------------
    # "auto" picks cloudinary -> supabase -> local, depending on which credentials are present.
    storage_provider: str = "auto"
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "complaint-evidence"
    local_upload_dir: str = str(BASE_DIR / "data" / "uploads")
    max_upload_mb: int = 10

    # --- Geocoding (optional reverse geocoding for the address line) ----------
    geocoding_provider: str = "none"   # none | nominatim
    nominatim_user_agent: str = "citizen-grievance-ai/1.0"
    # Place search on the admin map (Location & Department Management). none = only search saved places.
    map_search_provider: str = "nominatim"   # none | nominatim

    # --- SLA monitoring -------------------------------------------------------
    sla_check_interval_minutes: int = 15
    duplicate_radius_meters: int = 150

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url.strip()
        if not url:
            data_dir = BASE_DIR / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{(data_dir / 'grievance.db').as_posix()}"
        url = _encode_password(url)
        # Supabase gives postgres:// or postgresql:// URLs; use the psycopg3 driver.
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @property
    def supabase_api_url(self) -> str:
        """https://<project>.supabase.co. If SUPABASE_URL holds something else (e.g. a key pasted into the wrong
        line), work it out from the database address; empty when that is not possible."""
        import re as _re

        url = self.supabase_url.strip().rstrip("/")
        if _re.match(r"^https?://", url):
            return url
        if _re.fullmatch(r"[a-z0-9]{15,30}\.supabase\.co", url):
            return "https://" + url
        db = self.database_url
        m = _re.search(r"@db\.([a-z0-9]{15,30})\.supabase\.co", db) or _re.search(r"//postgres\.([a-z0-9]{15,30})[:@]", db)
        return f"https://{m.group(1)}.supabase.co" if m else ""

    @property
    def is_sqlite(self) -> bool:
        return self.sqlalchemy_url.startswith("sqlite")

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)

    @property
    def vision_enabled(self) -> bool:
        return bool(self.llm_base_url and self.vision_model)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def _encode_password(url: str) -> str:
    """Supabase passwords may contain '@', ':' or '/'. Pasted raw into the URL they break it
    ("failed to resolve host '...@db.xxx.supabase.co'"); percent-encode the password part."""
    from urllib.parse import quote, unquote

    scheme, sep, rest = url.partition("://")
    if not sep:
        return url
    host_start = rest.rfind("@", 0, rest.find("/", rest.rfind("@")) if "/" in rest[rest.rfind("@"):] else len(rest))
    if host_start <= 0:
        return url
    userinfo, hostpart = rest[:host_start], rest[host_start + 1:]
    user, colon, password = userinfo.partition(":")
    if not colon:
        return url
    if "@" not in password and "/" not in password and ":" not in password and "#" not in password and "?" not in password:
        return url  # already safe (or already encoded)
    return f"{scheme}://{user}:{quote(unquote(password), safe='')}@{hostpart}"
