from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config.config import settings

_IS_SQLITE = settings.DATABASE_URL.startswith("sqlite")
_IS_MEMORY_SQLITE = _IS_SQLITE and (":memory:" in settings.DATABASE_URL)

if _IS_MEMORY_SQLITE:
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
elif _IS_SQLITE:
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args={"check_same_thread": False, "timeout": 30.0},
        pool_size=30,
        max_overflow=70,
        pool_timeout=30,
        pool_pre_ping=True,
        pool_recycle=1800,
    )
else:
    engine = create_engine(
        settings.DATABASE_URL,
        pool_size=50,
        max_overflow=100,
        pool_timeout=30,
        pool_pre_ping=True,
        pool_recycle=1800,
    )


if _IS_SQLITE and not _IS_MEMORY_SQLITE:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.execute("PRAGMA cache_size=-64000")
            cursor.execute("PRAGMA temp_store=MEMORY")
            cursor.execute("PRAGMA mmap_size=268435456")
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def ensure_schema_migrations():
    """Safely add new columns to existing SQLite tables without data loss."""
    if not _IS_SQLITE:
        return
    with engine.begin() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(analysis_sessions)")).fetchall()]
        if cols and "owner_token" not in cols:
            conn.execute(text("ALTER TABLE analysis_sessions ADD COLUMN owner_token VARCHAR"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
