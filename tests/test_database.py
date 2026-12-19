import sqlite3

from conftest import LIVE, ORIGINAL, ROOT
from database.migrate import migrate
from database.models import (
    Assignment, Brand, Employee, Pod, Process, RosterEntry, RosterPeriod,
)


def test_database_connection_and_counts(db):
    assert db.query(Employee).count() == 30
    assert db.query(Brand).count() == 10
    assert db.query(Process).count() == 30
    assert db.query(Pod).count() == 3
    assert db.query(Assignment).count() == 30
    assert db.query(RosterEntry).count() == 719


def test_all_original_records_preserved_exactly():
    """Every original table, every original column: identical to the pre-migration database."""
    src = ORIGINAL if ORIGINAL.exists() else ROOT / "roster.db"
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    b = sqlite3.connect(LIVE)
    tables = [r[0] for r in a.execute("select name from sqlite_master where type='table'")]
    assert len(tables) >= 13
    for t in tables:
        cols = ",".join(r[1] for r in a.execute(f"pragma table_info({t})"))
        q = f"select {cols} from {t} order by 1"
        assert a.execute(q).fetchall() == b.execute(q).fetchall(), f"table {t} changed"


def test_january_2027_roster_intact(db):
    jan = db.query(RosterEntry).filter(RosterEntry.roster_date >= "2027-01-01", RosterEntry.roster_date <= "2027-01-31").count()
    assert jan == 719


def test_migration_is_idempotent():
    r1 = migrate()
    assert r1["changes"] == [] and r1["backup"] is None


def test_new_tables_and_periods_exist(db):
    p = db.query(RosterPeriod).filter_by(year=2027, month=1).one()
    assert p.status == "Draft"
