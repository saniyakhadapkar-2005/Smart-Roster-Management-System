"""Database engine/session setup.

The DB location comes from DATABASE_URL (see .env.example). By default the
existing SQLite file ``roster.db`` next to the project root is used.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{(ROOT / 'roster.db').as_posix()}"
IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_conn, _record):
    if IS_SQLITE:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def db_file_path():
    """Filesystem path of the SQLite DB (None for non-SQLite URLs)."""
    if not IS_SQLITE:
        return None
    return Path(engine.url.database).resolve()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
