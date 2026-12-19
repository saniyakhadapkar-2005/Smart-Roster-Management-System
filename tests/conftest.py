"""Tests run against a TEMPORARY copy of roster.db - the real database is never touched."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="rosteriq_test_"))
LIVE = TMP / "roster.db"
PRISTINE = TMP / "pristine.db"
ORIGINAL = ROOT / "backups" / "roster_pre_rosteriq_original.db"
shutil.copy(ORIGINAL if ORIGINAL.exists() else ROOT / "roster.db", LIVE)
os.environ["DATABASE_URL"] = f"sqlite:///{LIVE.as_posix()}"
os.environ["AUTH_ENABLED"] = "false"

import pytest  # noqa: E402

from database.db import SessionLocal, engine  # noqa: E402
from database.migrate import migrate  # noqa: E402

migrate()
engine.dispose()
shutil.copy(LIVE, PRISTINE)


@pytest.fixture(autouse=True)
def fresh_db():
    """Every test starts from the migrated-original data."""
    yield
    engine.dispose()
    shutil.copy(PRISTINE, LIVE)


@pytest.fixture()
def db():
    s = SessionLocal()
    yield s
    s.close()
