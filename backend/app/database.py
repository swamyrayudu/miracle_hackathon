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
    upgrade_schema()
    if not settings.is_sqlite:
        with engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                conn.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))


# ---- in-place schema upgrades ---------------------------------------------------
# create_all() only creates missing tables. These steps bring an existing database up to the current
# models without losing data: add missing columns, allow empty town centres, and drop the old
# "one department per category" rule.

def _missing_columns(conn, table) -> list:
    from sqlalchemy import inspect

    existing = {c["name"] for c in inspect(conn).get_columns(table.name)}
    return [c for c in table.columns if c.name not in existing]


def _column_ddl(col, dialect) -> str:
    ddl = f'"{col.name}" {col.type.compile(dialect=dialect)}'
    default = col.default.arg if col.default is not None and not callable(col.default.arg) else None
    if isinstance(default, bool):
        ddl += f" DEFAULT {'true' if default else 'false'}" if dialect.name == "postgresql" else f" DEFAULT {int(default)}"
    elif isinstance(default, (int, float)):
        ddl += f" DEFAULT {default}"
    elif isinstance(default, str):
        ddl += " DEFAULT '" + default.replace("'", "''") + "'"
    elif col.type.__class__.__name__ in ("JSON", "JSONB") and col.default is not None:
        ddl += " DEFAULT '{}'"
    for fk in col.foreign_keys:
        ddl += f' REFERENCES "{fk.column.table.name}" ("{fk.column.name}")'
        if fk.ondelete:
            ddl += f" ON DELETE {fk.ondelete}"
    return ddl


def _sqlite_rebuild(table) -> None:
    """SQLite cannot drop a constraint or a NOT NULL: copy the table into a fresh one built from the model."""
    from sqlalchemy.schema import CreateIndex, CreateTable

    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        old = f"_old_{table.name}"
        cols = [r[1] for r in cur.execute(f'PRAGMA table_info("{table.name}")').fetchall()]
        keep = ", ".join(f'"{c}"' for c in cols if c in table.columns)
        cur.execute("PRAGMA foreign_keys=OFF")
        cur.execute("PRAGMA legacy_alter_table=ON")  # keep other tables' references pointing at the new table
        cur.execute("BEGIN")
        for (name,) in cur.execute(f"SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='{table.name}' AND sql IS NOT NULL").fetchall():
            cur.execute(f'DROP INDEX "{name}"')
        cur.execute(f'ALTER TABLE "{table.name}" RENAME TO "{old}"')
        cur.execute(str(CreateTable(table).compile(engine)))
        for idx in table.indexes:
            cur.execute(str(CreateIndex(idx).compile(engine)))
        cur.execute(f'INSERT INTO "{table.name}" ({keep}) SELECT {keep} FROM "{old}"')
        cur.execute(f'DROP TABLE "{old}"')
        cur.execute("COMMIT")
        cur.execute("PRAGMA legacy_alter_table=OFF")
        cur.execute("PRAGMA foreign_keys=ON")
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def upgrade_schema() -> None:
    from . import models

    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            for col in _missing_columns(conn, table):
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN {_column_ddl(col, engine.dialect)}'))
        if not settings.is_sqlite:
            conn.execute(text('ALTER TABLE departments DROP CONSTRAINT IF EXISTS uq_department_jurisdiction_category'))
            conn.execute(text('ALTER TABLE jurisdictions ALTER COLUMN center_lat DROP NOT NULL'))
            conn.execute(text('ALTER TABLE jurisdictions ALTER COLUMN center_lng DROP NOT NULL'))
            return

    with engine.connect() as conn:
        dept_unique = any(r[2] for r in conn.exec_driver_sql('PRAGMA index_list("departments")').fetchall()
                          if r[3] == "u")
        center_notnull = any(r[1] == "center_lat" and r[3] for r in conn.exec_driver_sql('PRAGMA table_info("jurisdictions")').fetchall())
    if dept_unique:
        _sqlite_rebuild(models.Department.__table__)
    if center_notnull:
        _sqlite_rebuild(models.Jurisdiction.__table__)
