import csv
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend import routers
from backend.main import app
from database.models import Brand, Employee, Pod, Process, RosterEntry
from services import reports


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def test_health_and_docs(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    for p in ["/employees", "/brands", "/processes", "/pods", "/leaves", "/holidays", "/comp-offs", "/backups",
              "/roster/generate", "/roster/conflicts", "/roster/coverage", "/roster/publish", "/dashboard"]:
        assert p in paths, p


def test_dashboard_numbers_are_real(client, db):
    t = client.get("/dashboard", params={"year": 2027, "month": 1}).json()["totals"]
    assert t["employees"] == db.query(Employee).count() == 30
    assert t["brands"] == db.query(Brand).count() == 10
    assert t["processes"] == db.query(Process).count() == 30
    assert t["pods"] == db.query(Pod).count() == 3
    assert t["roster_assignments_month"] == 719 and t["conflicts"] == 0 and t["coverage_gaps"] == 141
    assert t["coverage_pct"] == 83.6


def test_crud_status_codes(client):
    r = client.post("/employees", json={"name": "Api User", "email": "api.user@example.com", "pod_id": 1})
    assert r.status_code == 201
    eid = r.json()["id"]
    assert client.post("/employees", json={"name": "Api User", "email": "api.user@example.com"}).status_code == 409
    assert client.post("/employees", json={"name": "", "email": "x"}).status_code == 422
    assert client.get(f"/employees/{eid}").status_code == 200
    assert client.get("/employees/99999").status_code == 404
    assert client.put(f"/employees/{eid}", json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert client.delete(f"/employees/{eid}").json()["deleted"] is True
    b = client.post("/brands", json={"name": "ApiBrand"})
    assert b.status_code == 201
    p = client.post("/processes", json={"brand_id": b.json()["id"], "name": "Proc", "minimum_staff": 2})
    assert p.status_code == 201
    assert client.put(f"/processes/{p.json()['id']}/rules", json={"working_days": ["Monday"], "minimum_staff": 3}).status_code == 200
    assert client.post("/pods", json={"name": "Api Pod", "lead_name": "Lead"}).status_code == 201
    lv = client.post("/leaves", json={"employee_id": 1, "start_date": "2027-06-01", "end_date": "2027-06-02"})
    assert lv.status_code == 201
    assert client.post(f"/leaves/{lv.json()['id']}/approve").json()["status"] == "Approved"
    assert client.post("/leaves", json={"employee_id": 1, "start_date": "2027-06-05", "end_date": "2027-06-01"}).status_code == 400
    assert client.post("/holidays", json={"name": "H", "holiday_date": "2027-06-10"}).status_code == 201
    assert client.post("/backups", json={"employee_id": 16, "process_id": 1}).status_code in (201, 409)


def test_roster_endpoints(client):
    g = client.post("/roster/generate", json={"year": 2027, "month": 2})
    assert g.status_code == 200 and g.json()["generated"] > 0
    assert client.post("/roster/generate", json={"year": 2027, "month": 2, "mode": "regenerate"}).status_code == 409
    assert client.get("/roster", params={"year": 2027, "month": 2, "brand_id": 1}).status_code == 200
    assert client.get("/roster/conflicts", params={"year": 2027, "month": 2}).json()["count"] == 0
    assert client.get("/roster/coverage", params={"year": 2027, "month": 2, "only_gaps": True}).json()["summary"]["gaps"] >= 0
    row = client.get("/roster", params={"year": 2027, "month": 2}).json()[0]
    bad = client.put(f"/roster/entries/{row['entry_id']}", json={"employee_id": 99999})
    assert bad.status_code in (404, 409)
    outsider = next(e["id"] for e in client.get("/employees").json() if row["process_id"] not in e["primary_process_ids"])
    r = client.put(f"/roster/entries/{row['entry_id']}", json={"employee_id": outsider})
    assert r.status_code == 409 and r.json()["conflicts"]
    assert client.post("/roster/publish", json={"year": 2027, "month": 2}).status_code == 200
    assert client.post("/roster/publish", json={"year": 2027, "month": 2}).status_code == 409
    assert client.post("/roster/unpublish", json={"year": 2027, "month": 2}).status_code == 200


def test_exports_csv_excel_pdf(client):
    r = client.get("/reports/roster", params={"year": 2027, "month": 1, "format": "csv"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert len(rows) == 719 and {"Date", "Employee", "Brand", "Process"} <= set(rows[0])
    x = client.get("/reports/employee", params={"year": 2027, "month": 1, "format": "xlsx"})
    ws = load_workbook(io.BytesIO(x.content)).active
    assert ws.max_row == 31                      # header + 30 employees
    p = client.get("/reports/brand", params={"year": 2027, "month": 1, "format": "pdf"})
    assert p.content[:4] == b"%PDF"
    assert client.get("/reports/nonsense", params={"year": 2027, "month": 1}).status_code == 404


def test_report_dataframes(db):
    assert len(reports.employee_report(db, 2027, 1)) == 30
    assert len(reports.brand_report(db, 2027, 1)) == 10
    assert len(reports.process_coverage_report(db, 2027, 1)) == 30
    assert len(reports.pod_report(db, 2027, 1)) == 3
    assert len(reports.monthly_roster_report(db, 2027, 1)) == 719
    assert reports.pod_report(db, 2027, 1)["Roster Assignments"].sum() == 719
    g = reports.roster_grid(db, 2027, 1)
    assert g.shape == (30, 32)
