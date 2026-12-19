import pandas as pd
import streamlit as st

from frontend import ui
from services import crud
from services.common import WEEKDAYS


def render():
    ui.header("Brand & Process Management", "Brands, processes, minimum staffing, working days and holiday rules", "🏷️")
    with ui.session() as db:
        brands = crud.list_brands(db)
        procs = crud.list_processes(db)
    bmap = ui.opts(brands)
    t1, t2, t3 = st.tabs(["🏷️ Brands", "⚙️ Processes", "🛠️ Configure a process"])

    with t1:
        ui.table(pd.DataFrame([{"ID": b["id"], "Brand": b["name"], "Status": "Active" if b["is_active"] else "Closed",
                                "Processes": b["process_count"], "Primary employees": b["employee_count"]} for b in brands]))
        if not ui.need_write_notice():
            with st.form("new_brand", clear_on_submit=True):
                name = st.text_input("New brand name")
                if st.form_submit_button("Create brand", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.create_brand, db, name, ok=f"Brand '{name}' created.")
            if brands:
                st.markdown("##### Edit a brand")
                bid = st.selectbox("Brand", list(bmap), format_func=bmap.get, key="edit_brand")
                cur = next(b for b in brands if b["id"] == bid)
                c = st.columns([3, 1, 1])
                nn = c[0].text_input("Name", cur["name"], key=f"bn{bid}")
                active = c[1].toggle("Active", cur["is_active"], key=f"ba{bid}")
                if c[2].button("Save brand", key=f"bs{bid}"):
                    with ui.session() as db:
                        ui.act(crud.update_brand, db, bid, nn, active, ok="Brand updated.")
                if ui.can_admin():
                    with st.expander("🗑️ Delete brand"):
                        st.warning("Brands with roster history are closed instead of deleted.")
                        if st.checkbox("I understand", key=f"bd{bid}") and st.button("Delete brand", key=f"bdel{bid}"):
                            with ui.session() as db:
                                ui.act(crud.delete_brand, db, bid)

    with t2:
        f = st.selectbox("Filter by brand", [None, *bmap], format_func=lambda i: "All brands" if i is None else bmap[i])
        rows = [p for p in procs if f is None or p["brand_id"] == f]
        ui.table(pd.DataFrame([{"ID": p["id"], "Brand": p["brand"], "Process": p["name"],
                                "Status": "Active" if p["is_active"] else "Closed",
                                "Working days": ", ".join(d[:3] for d in p["working_days"]),
                                "Min staff": p["max_minimum_staff"],
                                "Works public holidays": "Yes" if p["works_public_holiday"] else "No"} for p in rows]))
        if not ui.need_write_notice() and brands:
            with st.form("new_proc", clear_on_submit=True):
                st.markdown("##### Create a process")
                c = st.columns(3)
                bid = c[0].selectbox("Brand", list(bmap), format_func=bmap.get)
                name = c[1].text_input("Process name")
                ms = c[2].number_input("Minimum staff per day", 0, 50, 1)
                days = st.multiselect("Working days", WEEKDAYS, default=WEEKDAYS[:6])
                hol = st.checkbox("Works on public holidays")
                if st.form_submit_button("Create process", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.create_process, db, bid, name, days, int(ms), hol, ok=f"Process '{name}' created.")

    with t3:
        if not procs:
            ui.empty("No processes yet.", "⚙️")
            return
        pmap = {p["id"]: f"{p['brand']} / {p['name']}" for p in procs}
        pid = st.selectbox("Process", list(pmap), format_func=pmap.get)
        with ui.session() as db:
            rules = crud.get_process_rules(db, pid)
        cur = next(p for p in procs if p["id"] == pid)
        if ui.need_write_notice():
            st.json(rules)
            return
        with st.form(f"rules_{pid}"):
            days = st.multiselect("Working days", WEEKDAYS, default=rules["working_days"])
            per_day = st.toggle("Different minimum staff per weekday", value=len(set(rules["minimum_staff"].values())) > 1)
            base = max(rules["minimum_staff"].values() or [1])
            if per_day:
                cols = st.columns(7)
                mins = {d: int(cols[i].number_input(d[:3], 0, 50, int(rules["minimum_staff"].get(d, base)), key=f"m{pid}{d}"))
                        for i, d in enumerate(WEEKDAYS)}
            else:
                mins = int(st.number_input("Minimum staff per working day", 0, 50, int(base)))
            hol = st.checkbox("Works on public holidays", rules["works_public_holiday"])
            active = st.toggle("Process is active (turn off to close it)", cur["is_active"])
            if st.form_submit_button("Save configuration", type="primary"):
                with ui.session() as db:
                    try:
                        crud.set_process_rules(db, pid, days, mins, hol)
                        crud.update_process(db, pid, is_active=active)
                        st.session_state["flash"] = ("success", "Process configuration saved.")
                        st.rerun()
                    except crud.ServiceError as exc:
                        db.rollback()
                        st.error(exc.message)
        if ui.can_admin():
            with st.expander("🗑️ Delete process"):
                st.warning("Processes with roster history are closed instead of deleted.")
                if st.checkbox("I understand", key=f"pd{pid}") and st.button("Delete process", key=f"pdel{pid}"):
                    with ui.session() as db:
                        ui.act(crud.delete_process, db, pid)
