import pandas as pd
import streamlit as st

from frontend import ui
from services import crud, reports


def render():
    y, m = ui.ym()
    ui.header("Pod Management", "Pods, pod leads, members and pod-wise roster", "🧩")
    with ui.session() as db:
        pods = crud.list_pods(db)
        emps = crud.list_employees(db)
    if not pods:
        ui.empty("No pods defined.", "🧩", "Create a pod below.")
    cols = st.columns(max(len(pods), 1))
    colors = ["indigo", "teal", "purple", "blue", "pink", "amber"]
    for i, p in enumerate(pods):
        with cols[i % len(cols)]:
            ui.card(p["name"], p["employee_count"], "🧩", colors[i % len(colors)], f"Lead: {p['lead_name']}")

    if pods:
        pmap = ui.opts(pods)
        pid = st.selectbox("Select pod", list(pmap), format_func=pmap.get)
        pod = next(p for p in pods if p["id"] == pid)
        t1, t2 = st.tabs(["👥 Members", f"🗓️ Pod roster - {ui.month_label()}"])
        with t1:
            st.markdown(f"**Pod lead:** {pod['lead_name']}")
            ui.table(pd.DataFrame([{"Employee": e["name"], "Email": e["email"],
                                    "Status": "Active" if e["is_active"] else "Inactive",
                                    "Primary assignments": "; ".join(e["primary"]) or "-"}
                                   for e in emps if e["pod_id"] == pid]))
        with t2:
            with ui.session() as db:
                grid = reports.roster_grid(db, y, m, pod_id=pid)
            if grid.empty:
                ui.empty(f"No roster for this pod in {ui.month_label()}.", "🗓️")
            else:
                from frontend.views.roster import style_grid
                st.dataframe(style_grid(grid.drop(columns="Pod")), width="stretch")
                st.caption("Cells show the brand worked; OFF = weekly off, LV = approved leave, CO = comp-off.")

    if not ui.need_write_notice():
        with st.expander("➕ Create or edit pods"):
            with st.form("new_pod", clear_on_submit=True):
                c = st.columns(2)
                name, lead = c[0].text_input("Pod name"), c[1].text_input("Pod lead name")
                if st.form_submit_button("Create pod", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.create_pod, db, name, lead, ok=f"Pod '{name}' created.")
            if pods:
                pid2 = st.selectbox("Edit pod", list(pmap), format_func=pmap.get, key="editpod")
                cur = next(p for p in pods if p["id"] == pid2)
                c = st.columns([2, 2, 1])
                nn, nl = c[0].text_input("Name", cur["name"], key=f"pn{pid2}"), c[1].text_input("Lead", cur["lead_name"], key=f"pl{pid2}")
                if c[2].button("Save pod", key=f"ps{pid2}"):
                    with ui.session() as db:
                        ui.act(crud.update_pod, db, pid2, nn, nl, ok="Pod updated.")
                if ui.can_admin() and st.button("Delete this pod", key=f"pdl{pid2}"):
                    with ui.session() as db:
                        ui.act(crud.delete_pod, db, pid2)
