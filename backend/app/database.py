"""SQLAlchemy engine/session setup. Works with Supabase Postgres (production) or SQLite (local dev)."""
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

settings = get_settings()


def _engine_kwargs() -> dict:
    url = settings.sqlalchemy_url
    if settings.is_sqlite:
        return {"connect_args": {"check_same_thread": False}}
    connect_args: dict = {}
    # Supabase's transaction pooler (port 6543) does not support prepared statements.
    if ":6543" in url or "pgbouncer=true" in url:
        connect_args["prepare_threshold"] = None
    if "supabase" in url and "sslmode" not in url:
        connect_args["sslmode"] = "require"
    return {"connect_args": connect_args, "pool_pre_ping": True, "pool_size": 5, "max_overflow": 5}


engine = create_engine(settings.sqlalchemy_url.replace("?pgbouncer=true", "").replace("&pgbouncer=true", ""), **_engine_kwargs())

if settings.is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_fk(dbapi_conn, _):  # enforce foreign keys in SQLite too
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create tables if missing. On Postgres (Supabase) also enable Row Level Security on every
    table so they are NOT readable through Supabase's public Data API with the anon key; the
    backend connects as the database owner, which bypasses RLS."""
    from . import models  # noqa: F401  (register models)

    Base.metadata.create_all(bind=engine)
    if not settings.is_sqlite:
        with engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                conn.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))
