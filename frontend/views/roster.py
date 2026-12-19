import pandas as pd
import streamlit as st

from frontend import ui
from scheduler import roster_ops as ops
from scheduler.reconcile import reconcile_month
from scheduler.roster_generator import generate_monthly_roster
from scheduler.validation import coverage_report, coverage_summary, suggest_alternatives, validate_assignment
from services import crud, reports


def style_grid(df):
    def cell(v):
        if v == "OFF":
            return "background-color:#FEE2E2;color:#991B1B;font-weight:600;text-align:center"
        if v == "LV":
            return "background-color:#FEF3C7;color:#92400E;font-weight:600;text-align:center"
        if v == "CO":
            return "background-color:#F3E8FF;color:#6B21A8;font-weight:600;text-align:center"
        if v:
            return "background-color:#E0E7FF;color:#3730A3;text-align:center"
        return "background-color:#F9FAFB;color:#9CA3AF;text-align:center"
    return df.style.map(cell)


def render():
    y, m = ui.ym()
    with ui.session() as db:
        info = ops.period_info(db, y, m)
        brands = ui.opts(crud.list_brands(db))
        procs = crud.list_processes(db)
        pods = ui.opts(crud.list_pods(db))
        emps = crud.list_employees(db)
    ui.header("Roster Management", f"{ui.month_label()}", "🗓️")
    st.markdown(f"Status: {ui.badge(info['status'])} &nbsp; **{info['entries']:,}** entries"
                + (f" &nbsp; · published by {info['published_by']}" if info["published_by"] else ""), unsafe_allow_html=True)
    published = info["status"] == "Published"

    # ---------- actions ----------
    if ui.can_write():
        with st.expander("⚡ Generate / publish roster", expanded=not published):
            c = st.columns([2, 2, 1, 1])
            mode = c[0].radio("Generation mode", ["Fill missing coverage (safe)", "Regenerate auto-generated entries"],
                              help="Fill never removes anything. Regenerate removes auto-generated entries of a Draft month "
                                   "(manual edits are kept) after taking a database snapshot.")
            confirm = False
            if mode.startswith("Regenerate"):
                confirm = c[1].checkbox("I confirm regeneration (a DB snapshot is taken first)")
            if c[2].button("Generate roster", type="primary", disabled=published):
                with ui.session() as db:
                    res = generate_monthly_roster(db, y, m, "regenerate" if mode.startswith("Regenerate") else "fill", confirm, ui.username())
                st.session_state["flash"] = ("success" if res["success"] else "error", res["message"])
                st.rerun()
            if published:
                if ui.can_admin() and c[3].button("Unpublish"):
                    with ui.session() as db:
                        ui.act(ops.unpublish_roster, db, y, m, ui.username())
                c[2].caption("Published rosters are locked.")
            elif c[3].button("Resolve conflicts", help="Replace/remove entries that no longer satisfy leaves, offs, holidays, rest rules..."):
                with ui.session() as db:
                    res = reconcile_month(db, y, m, ui.username(), "Roster page")
                st.session_state["flash"] = ("success" if res["success"] else "error", res["message"])
                st.rerun()
            if not published and c[3].button("Publish", disabled=info["entries"] == 0):
                with ui.session() as db:
                    ui.act(ops.publish_roster, db, y, m, ui.username())
    else:
        ui.need_write_notice()

    if info["entries"] == 0:
        ui.empty(f"No roster for {ui.month_label()} yet.", "🗓️", "Use <b>Generate roster</b> above.")
        return

    # ---------- filters ----------
    c = st.columns(4)
    fb = c[0].selectbox("Brand", [None, *brands], format_func=lambda i: "All brands" if i is None else brands[i])
    pl = {p["id"]: p["name"] for p in procs if fb is None or p["brand_id"] == fb}
    fp = c[1].selectbox("Process", [None, *pl], format_func=lambda i: "All processes" if i is None else pl[i])
    fpod = c[2].selectbox("Pod", [None, *pods], format_func=lambda i: "All pods" if i is None else pods[i])
    el = {e["id"]: e["name"] for e in emps}
    fe = c[3].selectbox("Employee", [None, *el], format_func=lambda i: "All employees" if i is None else el[i])
    flt = dict(employee_id=fe, brand_id=fb, process_id=fp, pod_id=fpod)

    t_cal, t_list, t_day, t_edit, t_cov, t_aud = st.tabs(
        ["📅 Calendar", "📋 Roster list", "👥 Daily view", "✏️ Edit assignments", "🎯 Coverage", "🧾 Audit history"])

    with t_cal:
        with ui.session() as db:
            grid = reports.roster_grid(db, y, m, fe, fb, fp, fpod)
        if grid.empty:
            ui.empty("No assignments match these filters.", "🔍")
        else:
            st.dataframe(style_grid(grid.drop(columns="Pod")), width="stretch", height=min(760, 60 + 36 * len(grid)))
            st.caption("Brand code = assigned · **OFF** weekly off · **LV** approved leave · **CO** comp-off · blank = available, unassigned")

    with t_list:
        with ui.session() as db:
            df = reports.monthly_roster_report(db, y, m, **flt)
        st.caption(f"{len(df):,} assignment(s)")
        ui.table(df, height=480)

    with t_day:
        d = st.date_input("Date", value=pd.Timestamp(y, m, 1).date(), min_value=pd.Timestamp(y, m, 1).date(),
                          max_value=pd.Timestamp(y, m, 1).to_period("M").end_time.date(), key="daydate")
        with ui.session() as db:
            on, off = reports.assigned_vs_unassigned(db, y, m, d)
            day_rows = ops.get_roster(db, y, m, date_from=d, date_to=d, **flt)
        a, b = st.columns(2)
        a.markdown(f"##### ✅ Assigned ({len(on)})")
        a.write(", ".join(on) or "-")
        b.markdown(f"##### ⬜ Not assigned ({len(off)})")
        b.write(", ".join(off) or "-")
        ui.table(pd.DataFrame([{"Brand": r["brand"], "Process": r["process"], "Employee": r["employee"], "Source": r["source"]} for r in day_rows]), height=300)

    with t_edit:
        if not ui.can_write():
            ui.need_write_notice()
        elif published:
            st.warning("This roster is Published and locked. An admin can unpublish it to allow edits.")
        else:
            d = st.date_input("Day to edit", value=pd.Timestamp(y, m, 1).date(), min_value=pd.Timestamp(y, m, 1).date(),
                              max_value=pd.Timestamp(y, m, 1).to_period("M").end_time.date(), key="editdate")
            with ui.session() as db:
                day_rows = ops.get_roster(db, y, m, date_from=d, date_to=d, **{k: v for k, v in flt.items() if k != "pod_id" or v})
            if day_rows:
                lab = {r["entry_id"]: f"{r['brand']} / {r['process']} - {r['employee']} [{r['source']}]" for r in day_rows}
                eid = st.selectbox("Assignment", list(lab), format_func=lab.get)
                cur = next(r for r in day_rows if r["entry_id"] == eid)
                with ui.session() as db:
                    alts = {a["employee_id"] for a in suggest_alternatives(db, cur["process_id"], d, cur["employee_id"])}
                cand = [i for i in el if i != cur["employee_id"] and emps[[e["id"] for e in emps].index(i)]["is_active"]]
                cand.sort(key=lambda i: (i not in alts, i))
                new = st.selectbox("Replace with", cand, format_func=lambda i: ("✅ " if i in alts else "⚠️ ") + el[i],
                                   help="✅ = passes all rules for this date. ⚠️ = will be rejected if it creates a conflict.")
                c = st.columns(3)
                if c[0].button("Check validity"):
                    with ui.session() as db:
                        v = validate_assignment(db, new, cur["process_id"], d, ignore_entry_id=eid)
                    if v["valid"]:
                        st.success(f"Valid: {el[new]} can work this process on {d} ({v['role']}).")
                    else:
                        for i in v["issues"]:
                            st.error(f"**{i['type']}** - {i['reason']}")
                if c[1].button("Save change", type="primary"):
                    with ui.session() as db:
                        ui.act(ops.edit_assignment, db, eid, new, ui.username(), "Manual edit from Roster page")
                if c[2].button("Remove assignment"):
                    with ui.session() as db:
                        ui.act(ops.remove_assignment, db, eid, ui.username())
            else:
                st.info("No assignments on this day for the current filters.")
            with st.expander("➕ Add an assignment"):
                pl_all = {p["id"]: f"{p['brand']} / {p['name']}" for p in procs}
                c = st.columns(3)
                ap = c[0].selectbox("Process", list(pl_all), format_func=pl_all.get, key="addproc")
                ae = c[1].selectbox("Employee", list(el), format_func=el.get, key="addemp")
                if c[2].button("Add assignment", type="primary"):
                    with ui.session() as db:
                        ui.act(ops.add_assignment, db, ae, ap, d, ui.username(), "Manual add from Roster page")

    with t_cov:
        with ui.session() as db:
            cov = coverage_report(db, y, m)
        s = coverage_summary(cov)
        a, b, c = st.columns(3)
        a.metric("Coverage", f"{s['coverage_pct']}%")
        b.metric("Open process-days", s["process_days"])
        c.metric("Unresolved gaps", s["gaps"])
        gaps = [r for r in cov if r["status"] == "Gap"]
        ui.table(pd.DataFrame([{"Date": g["date"], "Brand": g["brand"], "Process": g["process"], "Required": g["required"],
                                "Assigned": g["assigned"], "Why uncovered": g["explanation"]} for g in gaps]), height=380)
        st.caption("Resolve gaps in the Conflicts & Coverage page.")

    with t_aud:
        with ui.session() as db:
            log = ops.audit_log(db, y, m)
        ui.table(pd.DataFrame([{"When": a["when"], "Action": a["action"], "By": a["by"], "Date": a["date"], "Employee": a["employee"],
                                "Previous": a["previous_employee"], "Process": a["process"], "Details": a["details"]} for a in log]), height=380)
