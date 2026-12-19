"""Employee self-service pages. Everything here uses the logged-in employee only."""
from datetime import date

import pandas as pd
import streamlit as st

from frontend import ui
from services import self_service as ss

STATUS_STYLE = {
    "Working": "background-color:#E0E7FF;color:#3730A3;font-weight:600",
    "Weekly off": "background-color:#FEE2E2;color:#991B1B",
    "Approved leave": "background-color:#FEF3C7;color:#92400E;font-weight:600",
    "Comp-off": "background-color:#F3E8FF;color:#6B21A8",
    "Public holiday": "background-color:#D1FAE5;color:#065F46",
}


def profile():
    ui.header("My Profile", "Your details, assignments and notifications", "🙋")
    with ui.session() as db:
        p = ss.my_profile(db)
        notes = ss.my_notifications(db)
    c = st.columns(3)
    with c[0]: ui.card("Employee", p["name"], "🙋", "indigo", p["email"])
    with c[1]: ui.card("Pod", p["pod"] or "-", "🧩", "teal", "your team")
    with c[2]: ui.card("Weekly off", ", ".join(p["weekly_offs"]) or "-", "🛌", "purple", "set by your administrator")
    st.markdown("##### Your assignments")
    st.write("**Primary:** " + ("; ".join(p["primary"]) or "none") + "  \n**Backup roles:** " + ("; ".join(p["backup"]) or "none"))
    st.markdown("##### Approved leave and comp-offs")
    rows = [{"Type": l["leave_type"], "From": l["start_date"], "To": l["end_date"], "Days": l["days"]} for l in p["approved_leaves"]]
    rows += [{"Type": "Comp-off", "From": c["date"], "To": c["date"], "Days": 1} for c in p["approved_comp_offs"]]
    ui.table(pd.DataFrame(rows), height=200)
    st.markdown("##### Notifications")
    if not notes:
        st.info("No notifications yet.")
    for n in notes:
        st.info(n["message"])


def roster():
    y, m = ui.ym()
    ui.header("My Roster", f"Your schedule for {ui.month_label()}", "🗓️")
    with ui.session() as db:
        r = ss.my_roster(db, y, m)
    if r["period_status"] == "Not generated":
        ui.empty(f"No roster has been generated for {ui.month_label()} yet.", "🗓️")
        return
    st.markdown(f"Roster status: {ui.badge(r['period_status'])}", unsafe_allow_html=True)
    if r["period_status"] == "Draft":
        st.caption("This roster is still a draft and may change before it is published.")
    s = r["summary"]
    c = st.columns(4)
    with c[0]: ui.card("Working days", s["Working"], "💼", "indigo")
    with c[1]: ui.card("Weekly offs", s["Weekly off"], "🛌", "pink")
    with c[2]: ui.card("Approved leave", s["Approved leave"], "🌴", "amber")
    with c[3]: ui.card("Comp-off / holidays", s["Comp-off"] + s["Public holiday"], "🎉", "teal")
    df = pd.DataFrame([{"Date": d["date"], "Day": d["weekday"], "Status": d["status"], "Assignment / note": d["detail"]} for d in r["days"]])
    st.dataframe(df.style.map(lambda v: STATUS_STYLE.get(v, ""), subset=["Status"]), hide_index=True, width="stretch", height=560)


def leave():
    ui.header("My Leave", "Request leave and track its status", "🌴")
    with st.form("my_leave", clear_on_submit=True):
        c = st.columns(4)
        s = c[0].date_input("From", min_value=date.today())
        e = c[1].date_input("To", min_value=date.today())
        kind = c[2].selectbox("Type", ["Planned Leave", "Sick Leave", "Casual Leave", "Emergency Leave"])
        c[3].write("")
        if st.form_submit_button("Submit leave request", type="primary"):
            with ui.session() as db:
                ui.act(ss.submit_my_leave, db, s, e, kind)
    st.caption("Your request starts as Pending. Only an administrator can approve or reject it.")
    with ui.session() as db:
        rows = ss.my_leaves(db)
    ui.table(pd.DataFrame([{"From": l["start_date"], "To": l["end_date"], "Days": l["days"], "Type": l["leave_type"],
                            "Status": l["status"]} for l in rows]), height=360)
