import pandas as pd
import streamlit as st

from frontend import ui
from scheduler.validation import backup_recommendations
from services import crud
from services.common import BACKUP_STATUSES


def render():
    ui.header("Backup Resource Management", "Trained backups are kept separate from primary assignments", "🛡️")
    with ui.session() as db:
        rows = crud.list_backups(db)
        emps = crud.list_employees(db, active=True)
        procs = crud.list_processes(db, active=True)
    c = st.columns(4)
    with c[0]: ui.card("Backup assignments", len(rows), "🛡️", "indigo")
    with c[1]: ui.card("Active", sum(r["status"] == "Active" for r in rows), "✅", "green", "usable by the scheduler")
    with c[2]: ui.card("Pending training", sum(r["status"] == "Pending Training" for r in rows), "🎓", "amber", "never auto-activated")
    with c[3]: ui.card("Emergency reserves", sum(r["emergency_reserve"] for r in rows), "🚨", "purple", "last-resort pool")
    st.caption("Only **Active** backups are used by the roster generator; emergency reserves are used only after regular backups.")

    t1, t2, t3, t4 = st.tabs(["📋 All backups", "🚨 Emergency reserves", "➕ Add / manage", "💡 Recommendations"])
    with t1:
        f = st.selectbox("Status filter", ["All", *BACKUP_STATUSES])
        view = [r for r in rows if f == "All" or r["status"] == f]
        ui.table(pd.DataFrame([{"ID": r["id"], "Employee": r["employee"], "Brand": r["brand"], "Process": r["process"],
                                "Status": r["status"], "Emergency reserve": "Yes" if r["emergency_reserve"] else "No"} for r in view]))
        if not rows:
            ui.empty("No backup resources assigned yet.", "🛡️", "Use <b>Add / manage</b> to add one. New backups start as <i>Pending Training</i>.")
    with t2:
        res = [r for r in rows if r["emergency_reserve"]]
        if not res:
            ui.empty("No emergency reserve employees.", "🚨", "Mark a backup assignment as an emergency reserve in <b>Add / manage</b>.")
        else:
            ui.table(pd.DataFrame([{"Employee": r["employee"], "Brand": r["brand"], "Process": r["process"], "Status": r["status"]} for r in res]))
    with t3:
        if ui.need_write_notice():
            return
        pl = {p["id"]: f"{p['brand']} / {p['name']}" for p in procs}
        el = {e["id"]: f"{e['name']} (#{e['id']})" for e in emps}
        with st.form("add_backup", clear_on_submit=True):
            st.markdown("##### Assign a backup resource")
            c = st.columns(4)
            eid = c[0].selectbox("Employee", list(el), format_func=el.get) if el else None
            pid = c[1].selectbox("Brand / process", list(pl), format_func=pl.get) if pl else None
            status = c[2].selectbox("Initial status", BACKUP_STATUSES, help="Untrained backups should start as Pending Training")
            res = c[3].checkbox("Emergency reserve")
            if st.form_submit_button("Add backup", type="primary") and eid and pid:
                with ui.session() as db:
                    ui.act(crud.create_backup, db, eid, pid, status, res)
        if rows:
            st.markdown("##### Update an existing backup")
            lab = {r["id"]: f"{r['employee']} → {r['brand']} / {r['process']} [{r['status']}]" for r in rows}
            bid = st.selectbox("Backup assignment", list(lab), format_func=lab.get)
            cur = next(r for r in rows if r["id"] == bid)
            c = st.columns(4)
            ns = c[0].selectbox("Training status", BACKUP_STATUSES, index=BACKUP_STATUSES.index(cur["status"]), key=f"st{bid}")
            if c[0].button("Update status", type="primary"):
                with ui.session() as db:
                    ui.act(crud.set_backup_status, db, bid, ns)
            if c[1].button("Deactivate" if cur["status"] == "Active" else "Activate", key=f"tg{bid}"):
                with ui.session() as db:
                    ui.act(crud.set_backup_status, db, bid, "Inactive" if cur["status"] == "Active" else "Active")
            if c[2].button("Remove from reserve" if cur["emergency_reserve"] else "Make emergency reserve", key=f"rs{bid}"):
                with ui.session() as db:
                    ui.act(crud.set_backup_reserve, db, bid, not cur["emergency_reserve"], ok="Reserve flag updated.")
            if c[3].button("Delete assignment", key=f"dl{bid}"):
                with ui.session() as db:
                    ui.act(crud.delete_backup, db, bid)

    with t4:
        y, m = ui.ym()
        st.caption(f"Employees who could genuinely cover the open gaps of {ui.month_label()}. These are suggestions only - "
                   "nothing is created or activated automatically. Adding one creates a *Pending Training* backup.")
        with ui.session() as db:
            recs = backup_recommendations(db, y, m)
        if not recs:
            ui.empty("No recommendations.", "💡", "Either there are no gaps this month or no unassigned employee is available on those days.")
            return
        ui.table(pd.DataFrame([{"Brand": r["brand"], "Process": r["process"], "Employee": r["employee"],
                                "Gap days they could cover": r["gap_days_coverable"], "Total gap days": r["total_gap_days"]} for r in recs]), height=320)
        if ui.can_write():
            lab = {i: f"{r['brand']} / {r['process']} ← {r['employee']} ({r['gap_days_coverable']}/{r['total_gap_days']} gap days)" for i, r in enumerate(recs)}
            i = st.selectbox("Recommendation", list(lab), format_func=lab.get)
            if st.button("Add as backup (Pending Training)", type="primary"):
                with ui.session() as db:
                    ui.act(crud.create_backup, db, recs[i]["employee_id"], recs[i]["process_id"], "Pending Training", False)
