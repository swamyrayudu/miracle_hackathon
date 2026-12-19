import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .database import SessionLocal, init_db
from .routers import auth, complaints, dashboard, geo_admin, org, public, tasks, users_admin
from .routers.agents_sla_notifications import agents_router, notifications_router, sla_router
from .services.sla import run_sla_check

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("grievance")
settings = get_settings()


def _sla_tick() -> None:
    with SessionLocal() as db:
        result = run_sla_check(db)
        log.info("SLA monitoring agent: %s", result)


async def _sla_loop() -> None:
    while True:
        await asyncio.sleep(max(settings.sla_check_interval_minutes, 1) * 60)
        try:
            await asyncio.to_thread(_sla_tick)
        except Exception:
            log.exception("SLA monitoring run failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    log.info("Database ready (%s). LLM: %s, vision: %s", "SQLite dev file" if settings.is_sqlite else "PostgreSQL",
             settings.llm_model or "off (heuristic mode)", settings.vision_model or "off")
    task = asyncio.create_task(_sla_loop())
    yield
    task.cancel()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    errors = exc.errors()
    first = errors[0] if errors else {}
    field = ".".join(str(x) for x in first.get("loc", [])[1:]) or "request"
    return JSONResponse(status_code=422, content={"detail": f"{field}: {first.get('msg', 'invalid value')}", "errors": [
        {"loc": e.get("loc"), "msg": e.get("msg")} for e in errors]})


@app.exception_handler(Exception)
async def unhandled_handler(_: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error. Please try again."})


for r in (public.router, auth.router, complaints.router, tasks.router, dashboard.router, org.router, geo_admin.router, users_admin.router,
          agents_router, sla_router, notifications_router):
    app.include_router(r)

upload_dir = Path(settings.local_upload_dir)
upload_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=upload_dir), name="uploads")


@app.get("/api/health")
def health():
    return {"status": "ok", "database": "sqlite" if settings.is_sqlite else "postgres",
            "llm": settings.llm_enabled, "vision": settings.vision_enabled}
