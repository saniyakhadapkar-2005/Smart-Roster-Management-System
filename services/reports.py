"""Dashboard statistics, reports and exports. Every number is computed from the DB."""
import io
from collections import Counter, defaultdict
from datetime import timedelta

import pandas as pd
from sqlalchemy import func

from database.models import (
    Assignment, BackupAssignment, Brand, Employee, Pod, Process, RosterEntry,
)
from scheduler import context as C
from scheduler.context import RosterContext, month_bounds
from scheduler.roster_ops import get_roster, period_info
from scheduler.validation import coverage_report, coverage_summary, detect_conflicts
from services.auth import require_admin
from services.common import WEEKDAYS


@require_admin
def dashboard_stats(db, year, month):
    start, end = month_bounds(year, month)
    ctx = RosterContext(db, start, end)
    cov = coverage_report(db, year, month, ctx=ctx)
    summ = coverage_summary(cov)
    conflicts = detect_conflicts(db, year, month, ctx=ctx)
    roster = get_roster(db, year, month)
    gaps = [r for r in cov if r["status"] == "Gap"]
    bk = db.query(BackupAssignment).all()
    return {
        "period": period_info(db, year, month),
        "totals": {
            "employees": db.query(Employee).count(),
            "active_employees": db.query(Employee).filter(Employee.is_active == True).count(),  # noqa: E712
            "brands": db.query(Brand).count(),
            "active_brands": db.query(Brand).filter(Brand.is_active == True).count(),  # noqa: E712
            "processes": db.query(Process).count(),
            "active_processes": db.query(Process).filter(Process.is_active == True).count(),  # noqa: E712
            "pods": db.query(Pod).count(),
            "roster_assignments_month": len(roster),
            "roster_assignments_all": db.query(RosterEntry).count(),
            "coverage_pct": summ["coverage_pct"] if roster else None,
            "conflicts": len(conflicts),
            "coverage_gaps": len(gaps) if roster else None,
            "backup_employees": len({b.employee_id for b in bk}),
            "active_emergency_reserves": len({b.employee_id for b in bk if b.is_emergency_reserve and b.status == "Active"}),
            "active_backups": len({b.employee_id for b in bk if b.status == "Active"}),
            "emergency_reserves": len({b.employee_id for b in bk if b.is_emergency_reserve}),
        },
        "by_brand": dict(Counter(r["brand"] for r in roster)),
        "by_pod": dict(Counter(r["pod"] or "No pod" for r in roster)),
        "by_day": dict(sorted(Counter(r["date"] for r in roster).items())),
        "gaps_by_brand": dict(Counter(r["brand"] for r in gaps)),
        "conflicts_by_type": dict(Counter(c["type"] for c in conflicts)),
        "coverage_by_brand": _coverage_by_brand(cov),
    }


def _coverage_by_brand(cov):
    tot, gap = Counter(), Counter()
    for r in cov:
        tot[r["brand"]] += 1
        gap[r["brand"]] += r["status"] == "Gap"
    return {b: round(100 * (tot[b] - gap[b]) / tot[b], 1) for b in tot}


# ---------------- tabular reports (DataFrames) ----------------
@require_admin
def employee_report(db, year, month):
    start, end = month_bounds(year, month)
    ctx = RosterContext(db, start, end)
    pods = {p.id: p.name for p in db.query(Pod).all()}
    rows = []
    for e in ctx.employees.values():
        mine = [x for x in ctx.entries.values() if x.employee_id == e.id and start <= x.roster_date <= end]
        leave_days = sum(1 for d in _days(start, end) for s, en, _t, _i in ctx.leaves.get(e.id, []) if s <= d <= en)
        rows.append({
            "Employee": e.name, "Email": e.email, "Pod": pods.get(e.pod_id, "-"),
            "Active": "Yes" if e.is_active else "No",
            "Days Worked": len({x.roster_date for x in mine}), "Assignments": len(mine),
            "Brands": ", ".join(sorted({ctx.brands[x.brand_id].name for x in mine})) or "-",
            "Processes": len({x.process_id for x in mine}),
            "Weekly Offs": ", ".join(d for d in WEEKDAYS if ctx.weekly_off.get((e.id, d))) or "-",
            "Approved Leave Days": leave_days,
            "Approved Comp-offs": sum(1 for (i, d) in ctx.comp_offs if i == e.id and start <= d <= end),
            "Backup Roles": sum(1 for (i, _) in ctx.backups if i == e.id),
        })
    return pd.DataFrame(rows)


def _days(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


@require_admin
def process_coverage_report(db, year, month):
    cov = coverage_report(db, year, month, explain=False)
    agg = defaultdict(lambda: {"req": 0, "covered": 0, "gap": 0, "brand": ""})
    for r in cov:
        a = agg[(r["brand"], r["process"])]
        a["req"] += 1
        a["covered"] += r["status"] == "Covered"
        a["gap"] += r["status"] == "Gap"
    rows = [{"Brand": k[0], "Process": k[1], "Open Days": v["req"], "Covered Days": v["covered"],
             "Gap Days": v["gap"], "Coverage %": round(100 * v["covered"] / v["req"], 1) if v["req"] else 100.0}
            for k, v in sorted(agg.items())]
    return pd.DataFrame(rows)


@require_admin
def brand_report(db, year, month):
    pc = process_coverage_report(db, year, month)
    roster = pd.DataFrame(get_roster(db, year, month))
    rows = []
    for b in db.query(Brand).order_by(Brand.id).all():
        sub = pc[pc["Brand"] == b.name] if not pc.empty else pc
        open_days, gap = (int(sub["Open Days"].sum()), int(sub["Gap Days"].sum())) if len(sub) else (0, 0)
        rows.append({
            "Brand": b.name, "Active": "Yes" if b.is_active else "No",
            "Processes": db.query(Process).filter_by(brand_id=b.id).count(),
            "Primary Employees": db.query(func.count(func.distinct(Assignment.employee_id))).filter(Assignment.brand_id == b.id).scalar(),
            "Roster Assignments": int((roster["brand"] == b.name).sum()) if not roster.empty else 0,
            "Open Process-Days": open_days, "Gap Days": gap,
            "Coverage %": round(100 * (open_days - gap) / open_days, 1) if open_days else 100.0,
        })
    return pd.DataFrame(rows)


@require_admin
def pod_report(db, year, month):
    roster = pd.DataFrame(get_roster(db, year, month))
    rows = []
    for p in db.query(Pod).order_by(Pod.id).all():
        emps = db.query(Employee).filter_by(pod_id=p.id).count()
        sub = roster[roster["pod_id"] == p.id] if not roster.empty else roster
        rows.append({"Pod": p.name, "Lead": p.lead_name, "Employees": emps,
                     "Roster Assignments": len(sub),
                     "Employee-Days Worked": int(sub.groupby(["employee_id", "date"]).ngroups) if len(sub) else 0})
    return pd.DataFrame(rows)


@require_admin
def monthly_roster_report(db, year, month, **filters):
    rows = get_roster(db, year, month, **filters)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df[["date", "weekday", "employee", "pod", "brand", "process", "source", "status"]].rename(columns={
        "date": "Date", "weekday": "Day", "employee": "Employee", "pod": "Pod", "brand": "Brand",
        "process": "Process", "source": "Source", "status": "Status"})


@require_admin
def conflicts_df(db, year, month):
    df = pd.DataFrame(detect_conflicts(db, year, month))
    if df.empty:
        return df
    return df[["type", "employee", "employee_id", "brand", "process", "date", "reason", "root_cause"]].rename(
        columns={"type": "Type", "employee": "Employee", "employee_id": "Employee ID", "brand": "Brand", "process": "Process",
                 "date": "Date", "reason": "Rule violated", "root_cause": "Root cause"})


@require_admin
def gaps_df(db, year, month):
    rows = [r for r in coverage_report(db, year, month) if r["status"] == "Gap"]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["unavail"] = df["unavailable"].apply(lambda x: "; ".join(f"{u['employee']}: {u['reason']}" for u in x) or "-")
    df["backups"] = df["backup_options"].apply(lambda x: ", ".join(o["employee"] for o in x) or "-")
    df["eligible"] = df["eligible_employees"].apply(lambda x: ", ".join(x) or "none")
    df["available"] = df["available_employees"].apply(lambda x: ", ".join(x) or "none")
    df["trained"] = df["trained_backup_exists"].map({True: "Yes", False: "No"})
    return df[["date", "brand", "process", "required", "assigned", "eligible", "available", "unavail", "trained",
               "backup_summary", "root_cause"]].rename(columns={
        "date": "Date", "brand": "Brand", "process": "Process", "required": "Required staff", "assigned": "Assigned",
        "eligible": "Eligible employees", "available": "Available employees", "unavail": "Unavailable (reasons)",
        "trained": "Trained backup exists", "backup_summary": "Backup status", "root_cause": "Why not covered"})


REPORTS = {
    "Employee-wise": employee_report, "Brand-wise": brand_report,
    "Process-wise coverage": process_coverage_report, "Pod-wise": pod_report,
    "Monthly roster": monthly_roster_report,
}


# ---------------- roster calendar grid ----------------
@require_admin
def roster_grid(db, year, month, employee_id=None, brand_id=None, process_id=None, pod_id=None):
    """Employees x days. Cell = brand short code, or OFF / LV / CO / HOL / '' markers."""
    start, end = month_bounds(year, month)
    ctx = RosterContext(db, start, end)
    pods = {p.id: p.name for p in db.query(Pod).all()}
    emps = [e for e in ctx.employees.values() if e.is_active or any(
        x.employee_id == e.id for x in ctx.entries.values())]
    if employee_id:
        emps = [e for e in emps if e.id == employee_id]
    if pod_id:
        emps = [e for e in emps if e.pod_id == pod_id]
    if brand_id or process_id:
        keep = {x.employee_id for x in ctx.entries.values()
                if start <= x.roster_date <= end and (not brand_id or x.brand_id == brand_id)
                and (not process_id or x.process_id == process_id)}
        emps = [e for e in emps if e.id in keep]
    data = {}
    for e in sorted(emps, key=lambda x: x.id):
        row = {"Pod": pods.get(e.pod_id, "-")}
        for d in _days(start, end):
            es = [x for x in ctx.by_emp_date.get((e.id, d), [])
                  if (not brand_id or x.brand_id == brand_id) and (not process_id or x.process_id == process_id)]
            if es:
                row[f"{d.day:02d} {d:%a}"] = "/".join(sorted({ctx.brands[x.brand_id].name[:4] for x in es}))
                continue
            codes = [c for c, _ in ctx.personal_blockers(e.id, d)]
            row[f"{d.day:02d} {d:%a}"] = ("OFF" if C.WEEKLY_OFF in codes else "LV" if C.LEAVE in codes
                                          else "CO" if C.COMP_OFF in codes else "")
        data[e.name] = row
    return pd.DataFrame.from_dict(data, orient="index")


@require_admin
def assigned_vs_unassigned(db, year, month, day):
    """Employees assigned / not assigned on a given date."""
    ctx = RosterContext(db, day, day)
    on = {e for (e, d), lst in ctx.by_emp_date.items() if d == day and lst}
    emps = [e for e in ctx.employees.values() if e.is_active]
    return ([e.name for e in emps if e.id in on], [e.name for e in emps if e.id not in on])


# ---------------- exports ----------------
def to_csv_bytes(df):
    return df.to_csv(index=False).encode("utf-8-sig")


def to_excel_bytes(sheets):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            (df if not df.empty else pd.DataFrame({"info": ["No data"]})).to_excel(
                xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(
                    45, max(len(str(c.value)) if c.value is not None else 0 for c in col) + 2)
    return buf.getvalue()


def to_pdf_bytes(title, df, subtitle=""):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=28, bottomMargin=24)
    st = getSampleStyleSheet()
    story = [Paragraph(f"<b>RosterIQ</b> - {title}", st["Title"])]
    if subtitle:
        story += [Paragraph(subtitle, st["Normal"]), Spacer(1, 8)]
    if df.empty:
        story.append(Paragraph("No data for this selection.", st["Normal"]))
    else:
        data = [list(map(str, df.columns))] + [[str(v) for v in r] for r in df.itertuples(index=False)]
        t = Table(data, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4F46E5")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FF")]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D6DAF0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(t)
    doc.build(story)
    return buf.getvalue()
