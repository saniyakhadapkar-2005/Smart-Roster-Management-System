import pandas as pd
import streamlit as st

from frontend import ui
from services import crud
from services.common import WEEKDAYS


def render():
    ui.header("Employee Management", "Add, edit and review employees, pods and assignments", "👥")
    with ui.session() as db:
        pods = ui.opts(crud.list_pods(db))
        brands = ui.opts(crud.list_brands(db))
        procs = crud.list_processes(db)
    proc_label = {p["id"]: f"{p['brand']} / {p['name']}" for p in procs}
    tab_list, tab_add, tab_edit = st.tabs(["📋 All employees", "➕ Add employee", "✏️ Details & edit"])

    with tab_list:
        c = st.columns([3, 2, 2, 2])
        q = c[0].text_input("Search", placeholder="Name or email", label_visibility="collapsed")
        pod = c[1].selectbox("Pod", [None, *pods], format_func=lambda i: "All pods" if i is None else pods[i])
        br = c[2].selectbox("Brand", [None, *brands], format_func=lambda i: "All brands" if i is None else brands[i])
        act_f = c[3].selectbox("Status", ["All", "Active", "Inactive"])
        with ui.session() as db:
            rows = crud.list_employees(db, q or None, pod, br, {"All": None, "Active": True, "Inactive": False}[act_f])
        st.caption(f"{len(rows)} employee(s)")
        df = pd.DataFrame([{"ID": r["id"], "Name": r["name"], "Email": r["email"], "Pod": r["pod"] or "-",
                            "Status": "Active" if r["is_active"] else "Inactive",
                            "Primary assignments": "; ".join(r["primary"]) or "-",
                            "Backup roles": "; ".join(r["backup"]) or "-",
                            "Weekly off": ", ".join(r["weekly_offs"]) or "-"} for r in rows])
        ui.table(df)

    with tab_add:
        if ui.need_write_notice():
            pass
        else:
            with st.form("add_emp", clear_on_submit=True):
                c = st.columns(2)
                name = c[0].text_input("Full name *")
                email = c[1].text_input("Email *")
                pod_id = c[0].selectbox("Pod", [None, *pods], format_func=lambda i: "No pod" if i is None else pods[i])
                offs = c[1].multiselect("Weekly off days", WEEKDAYS)
                pids = st.multiselect("Primary processes", list(proc_label), format_func=proc_label.get)
                if st.form_submit_button("Add employee", type="primary"):
                    if not name.strip() or "@" not in email:
                        st.error("Name and a valid email are required.")
                    else:
                        with ui.session() as db:
                            ui.act(crud.create_employee, db, name, email, pod_id, pids, offs, ok=f"Employee '{name}' added.")

    with tab_edit:
        with ui.session() as db:
            allemp = crud.list_employees(db)
        if not allemp:
            ui.empty("No employees yet.", "👥", "Add the first employee in the previous tab.")
            return
        names = {e["id"]: f"{e['name']} (#{e['id']})" for e in allemp}
        eid = st.selectbox("Select employee", list(names), format_func=names.get)
        e = next(x for x in allemp if x["id"] == eid)
        a, b, c = st.columns(3)
        a.metric("Pod", e["pod"] or "-")
        b.metric("Primary processes", len(e["primary"]))
        c.metric("Backup roles", len(e["backup"]))
        st.markdown("**Primary:** " + ("; ".join(e["primary"]) or "none") + "  \n**Backup:** " + ("; ".join(e["backup"]) or "none")
                    + "  \n**Weekly off:** " + (", ".join(e["weekly_offs"]) or "none"))
        if ui.need_write_notice():
            return
        with st.form(f"edit_{eid}"):
            c = st.columns(2)
            name = c[0].text_input("Name", e["name"])
            email = c[1].text_input("Email", e["email"])
            pod_keys = [None, *pods]
            pod_id = c[0].selectbox("Pod", pod_keys, index=pod_keys.index(e["pod_id"]) if e["pod_id"] in pod_keys else 0,
                                    format_func=lambda i: "No pod" if i is None else pods[i])
            active = c[1].toggle("Active", e["is_active"])
            offs = st.multiselect("Weekly off days", WEEKDAYS, default=e["weekly_offs"])
            pids = st.multiselect("Primary processes", list(proc_label), default=e["primary_process_ids"], format_func=proc_label.get)
            if st.form_submit_button("Save changes", type="primary"):
                with ui.session() as db:
                    try:
                        crud.update_employee(db, eid, name, email, pod_id, active, clear_pod=pod_id is None)
                        crud.set_primary_assignments(db, eid, pids)
                        crud.set_weekly_offs(db, eid, offs)
                        st.session_state["flash"] = ("success", f"{name} updated.")
                        st.rerun()
                    except crud.ServiceError as exc:
                        db.rollback()
                        st.error(exc.message)
        if ui.can_admin():
            with st.expander("🗑️ Delete employee"):
                st.warning("Employees with roster history are deactivated instead of deleted, so history is preserved.")
                sure = st.checkbox(f"Yes, delete {e['name']}", key=f"del_{eid}")
                if st.button("Delete employee", disabled=not sure, type="primary"):
                    with ui.session() as db:
                        ui.act(crud.delete_employee, db, eid)
