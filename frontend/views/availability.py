import pandas as pd
import streamlit as st

from frontend import ui
from services import crud
from services.common import WEEKDAYS


def _leave_label(r):
    return f"{r['leave_type']}: {r['start_date']} to {r['end_date']} ({r['days']} day(s))"


def _comp_label(r):
    return f"worked {r['earned_on']} → off on {r['comp_off_date']} ({r['reason']})"


def render():
    ui.header("Availability & Leave Management", "Weekly availability, leaves, public holidays and comp-offs", "🗓️")
    with ui.session() as db:
        emps = crud.list_employees(db)
        brands = ui.opts(crud.list_brands(db))
    enames = {e["id"]: f"{e['name']} (#{e['id']})" for e in emps}
    t1, t2, t3, t4 = st.tabs(["📅 Weekly availability", "🌴 Leaves", "🎉 Public holidays", "🔁 Comp-offs"])

    with t1:
        with ui.session() as db:
            mat = crud.availability_matrix(db)
        df = pd.DataFrame(mat).drop(columns="employee_id")
        sty = df.style.map(lambda v: "background-color:#FEE2E2;color:#991B1B;font-weight:600" if v == "OFF"
                           else "background-color:#ECFDF5;color:#065F46" if v == "Available" else "")
        st.dataframe(sty, hide_index=True, width="stretch", height=430)
        if not ui.need_write_notice() and emps:
            st.markdown("##### Change weekly offs")
            eid = st.selectbox("Employee", list(enames), format_func=enames.get, key="avail_emp")
            with ui.session() as db:
                cur = crud.get_availability(db, eid)
            offs = st.multiselect("Weekly off days", WEEKDAYS, default=[d for d, ok in cur.items() if not ok], key=f"offs{eid}")
            if st.button("Save weekly offs", type="primary"):
                with ui.session() as db:
                    ui.act(crud.set_weekly_offs, db, eid, offs, ok="Weekly offs updated. Check the Conflict Center for roster impact.")

    with t2:
        with ui.session() as db:
            leaves = crud.list_leaves(db)
        pend = [l for l in leaves if l["status"] == "Pending"]
        st.markdown(f"##### Pending approvals ({len(pend)})")
        if not pend:
            st.success("No leave requests are waiting for approval.")
        elif ui.can_write():
            for r in pend:
                c = st.columns([4, 1, 1])
                c[0].markdown(f"**{r['employee']}** - {_leave_label(r)}")
                if c[1].button("Approve", key=f"la{r['id']}", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.set_leave_status, db, r["id"], "Approved")
                if c[2].button("Reject", key=f"lr{r['id']}"):
                    with ui.session() as db:
                        ui.act(crud.set_leave_status, db, r["id"], "Rejected")
        else:
            ui.need_write_notice()
        if ui.can_write() and emps:
            with st.form("leave_form", clear_on_submit=True):
                st.markdown("##### Apply planned leave")
                c = st.columns(4)
                eid = c[0].selectbox("Employee", list(enames), format_func=enames.get)
                s = c[1].date_input("From")
                e = c[2].date_input("To")
                kind = c[3].selectbox("Type", ["Planned Leave", "Sick Leave", "Casual Leave", "Emergency Leave"])
                if st.form_submit_button("Submit leave request", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.create_leave, db, eid, s, e, kind)
        st.markdown("##### All leave requests")
        ui.table(pd.DataFrame([{"Employee": l["employee"], "Type": l["leave_type"], "From": l["start_date"],
                                "To": l["end_date"], "Days": l["days"], "Status": l["status"]} for l in leaves]), height=300)

    with t3:
        with ui.session() as db:
            hol = crud.list_holidays(db)
        ui.table(pd.DataFrame([{"Date": h["holiday_date"], "Day": h["holiday_date"].strftime("%A"), "Holiday": h["name"],
                                "Applies to": h["brand"]} for h in hol]), height=300)
        if ui.can_write():
            with st.form("hol_form", clear_on_submit=True):
                st.markdown("##### Add public holiday")
                c = st.columns(4)
                name = c[0].text_input("Holiday name")
                d = c[1].date_input("Date", key="hol_date")
                allb = c[2].checkbox("Applies to all brands", True)
                b = c[3].selectbox("Brand (if not all)", [None, *brands], format_func=lambda i: "-" if i is None else brands[i])
                if st.form_submit_button("Add holiday", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.create_holiday, db, name, d, allb, b)
            if hol:
                hmap = {h["id"]: f"{h['holiday_date']} - {h['name']} ({h['brand']})" for h in hol}
                hid = st.selectbox("Remove a holiday", list(hmap), format_func=hmap.get)
                if st.button("Delete holiday"):
                    with ui.session() as db:
                        ui.act(crud.delete_holiday, db, hid)

    with t4:
        with ui.session() as db:
            cos = crud.list_comp_offs(db)
        pend = [c for c in cos if c["status"] == "Pending"]
        st.markdown(f"##### Pending approvals ({len(pend)})")
        if not pend:
            st.success("No comp-off requests are waiting for approval.")
        elif ui.can_write():
            for r in pend:
                c = st.columns([4, 1, 1])
                c[0].markdown(f"**{r['employee']}** - {_comp_label(r)}")
                if c[1].button("Approve", key=f"ca{r['id']}", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.set_comp_off_status, db, r["id"], "Approved")
                if c[2].button("Reject", key=f"cr{r['id']}"):
                    with ui.session() as db:
                        ui.act(crud.set_comp_off_status, db, r["id"], "Rejected")
        if ui.can_write() and emps:
            with st.form("co_form", clear_on_submit=True):
                st.markdown("##### Request comp-off")
                c = st.columns(4)
                eid = c[0].selectbox("Employee", list(enames), format_func=enames.get, key="co_emp")
                earned = c[1].date_input("Extra work done on")
                off = c[2].date_input("Comp-off date", key="co_off")
                reason = c[3].text_input("Reason")
                if st.form_submit_button("Submit comp-off request", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.create_comp_off, db, eid, earned, off, reason)
        ui.table(pd.DataFrame([{"Employee": c["employee"], "Worked on": c["earned_on"], "Comp-off date": c["comp_off_date"],
                                "Reason": c["reason"], "Status": c["status"]} for c in cos]), height=260)
