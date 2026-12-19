import pandas as pd
import streamlit as st

from frontend import ui
from scheduler import roster_ops as ops
from scheduler.context import RosterContext, month_bounds
from scheduler.reconcile import reconcile_month
from scheduler.validation import coverage_report, coverage_summary, detect_conflicts, suggest_alternatives


def render():
    y, m = ui.ym()
    ui.header("Conflict & Coverage Center", f"Every rule violation and staffing gap in {ui.month_label()}", "🧭")
    start, end = month_bounds(y, m)
    with ui.session() as db, st.spinner("Validating roster..."):
        info = ops.period_info(db, y, m)
        ctx = RosterContext(db, start, end)
        conflicts = detect_conflicts(db, y, m, ctx=ctx)
        cov = coverage_report(db, y, m, ctx=ctx)
    if info["entries"] == 0:
        ui.empty(f"No roster for {ui.month_label()}.", "🗓️", "Generate it on the Roster page first.")
        return
    s = coverage_summary(cov)
    gaps = [r for r in cov if r["status"] == "Gap"]
    c = st.columns(4)
    with c[0]: ui.card("Conflicts", len(conflicts), "⚠️", "red" if conflicts else "green", "rule violations")
    with c[1]: ui.card("Coverage gaps", len(gaps), "🕳️", "amber" if gaps else "green", "uncovered process-days")
    with c[2]: ui.card("Coverage", f"{s['coverage_pct']}%", "🎯", "indigo")
    with c[3]: ui.card("Roster status", info["status"], "📌", "purple")
    locked = info["status"] == "Published"
    if locked:
        st.warning("This roster is Published and locked - unpublish it on the Roster page to resolve issues.")

    t1, t2 = st.tabs([f"⚠️ Conflicts ({len(conflicts)})", f"🕳️ Coverage gaps ({len(gaps)})"])
    with t1:
        if not conflicts:
            st.success("No conflicts: every roster entry respects weekly offs, leaves, comp-offs, holidays, closed processes, "
                       "assignments, rest rules and one-brand-per-day.")
        else:
            st.info("Conflicts appear when data changes after a roster was generated (a leave or comp-off approved, a holiday or "
                    "weekly off added, someone deactivated...). **Resolve all** replaces each invalid assignment with an eligible "
                    "employee, or removes it (the day then shows as an explained gap). Nothing is hidden.")
            if ui.can_write() and not locked and st.button("🛠️ Resolve all conflicts (validated)", type="primary"):
                with ui.session() as db:
                    res = reconcile_month(db, y, m, ui.username(), "Conflict Center")
                st.session_state["flash"] = ("success" if res["success"] else "error", res["message"])
                st.rerun()
            types = sorted({c["type"] for c in conflicts})
            ft = st.multiselect("Filter by type", types, default=types)
            rows = [c for c in conflicts if c["type"] in ft]
            ui.table(pd.DataFrame([{"Type": c["type"], "Employee": c["employee"], "Emp ID": c["employee_id"], "Brand": c["brand"],
                                    "Process": c["process"], "Date": c["date"], "Rule violated": c["reason"],
                                    "Root cause": c["root_cause"]} for c in rows]), height=340)
            if rows and ui.can_write() and not locked:
                st.markdown("##### Resolve one conflict")
                lab = {i: f"{c['date']} · {c['employee']} · {c['brand']}/{c['process']} · {c['type']}" for i, c in enumerate(rows)}
                i = st.selectbox("Conflict", list(lab), format_func=lab.get)
                c = rows[i]
                st.error(c["reason"])
                st.caption("Root cause: " + c["root_cause"])
                with ui.session() as db:
                    alts = suggest_alternatives(db, c["process_id"], c["date"], c["employee_id"])
                cols = st.columns([3, 1, 1])
                if alts:
                    amap = {a["employee_id"]: f"{a['employee']} ({a['role']})" for a in alts}
                    new = cols[0].selectbox("Eligible replacement", list(amap), format_func=amap.get)
                    if cols[1].button("Reassign", type="primary"):
                        with ui.session() as db:
                            ui.act(ops.edit_assignment, db, c["entry_id"], new, ui.username(), f"Resolved conflict: {c['type']}")
                else:
                    cols[0].warning("No eligible replacement exists for this date. You can remove the assignment instead.")
                if cols[2].button("Remove assignment"):
                    with ui.session() as db:
                        ui.act(ops.remove_assignment, db, c["entry_id"], ui.username(), f"Removed to resolve: {c['type']}")
    with t2:
        if not gaps:
            st.success("Every open process has its required minimum staff.")
            return
        cause = pd.Series([g["reason_category"] for g in gaps]).value_counts().rename_axis("Why gaps exist").reset_index(name="Gap days")
        st.markdown("##### Why the gaps exist")
        ui.table(cause, height=190)
        st.caption("Gaps are kept honest: they are only filled with employees who are genuinely eligible and available, or Active "
                   "backups. Add and activate trained backups (see **Backup Resources → Recommendations**) to close them.")
        brands = sorted({g["brand"] for g in gaps})
        fb = st.multiselect("Filter by brand", brands, default=brands)
        rows = [g for g in gaps if g["brand"] in fb]
        ui.table(pd.DataFrame([{"Date": g["date"], "Brand": g["brand"], "Process": g["process"], "Required": g["required"],
                                "Assigned": g["assigned"], "Why uncovered": g["root_cause"],
                                "Possible backups": ", ".join(o["employee"] for o in g["backup_options"]) or "-"} for g in rows]), height=340)
        if rows:
            st.markdown("##### Investigate and resolve a gap")
            lab = {i: f"{g['date']} · {g['brand']} / {g['process']}" for i, g in enumerate(rows)}
            i = st.selectbox("Gap", list(lab), format_func=lab.get)
            g = rows[i]
            k = st.columns(4)
            k[0].metric("Required staff", g["required"])
            k[1].metric("Assigned", g["assigned"])
            k[2].metric("Eligible employees", len(g["eligible_employees"]))
            k[3].metric("Trained (Active) backup", "Yes" if g["trained_backup_exists"] else "No")
            st.info(f"**Why not covered:** {g['root_cause']}")
            a, b = st.columns(2)
            with a:
                st.markdown("**Unavailable employees and reasons**")
                ui.table(pd.DataFrame([{"Employee": u["employee"], "Reason": u["reason"]} for u in g["unavailable"]]), height=180)
            with b:
                st.markdown("**Backup employees**")
                bk = [{"Employee": o["employee"], "Result": "✅ Eligible" + (" (reserve)" if o["emergency_reserve"] else "")} for o in g["backup_options"]] + \
                     [{"Employee": o["employee"], "Result": f"⛔ {o['reason']}"} for o in g["unusable_backups"]]
                ui.table(pd.DataFrame(bk), height=180)
            if ui.can_write() and not locked:
                with ui.session() as db:
                    alts = suggest_alternatives(db, g["process_id"], g["date"])
                if alts:
                    amap = {a_["employee_id"]: f"{a_['employee']} ({a_['role']})" for a_ in alts}
                    c = st.columns([3, 1])
                    new = c[0].selectbox("Assign eligible employee", list(amap), format_func=amap.get)
                    if c[1].button("Assign", type="primary"):
                        with ui.session() as db:
                            ui.act(ops.add_assignment, db, new, g["process_id"], g["date"], ui.username(), "Resolved coverage gap")
                else:
                    st.warning("No primary or Active backup employee is eligible on this date, so this gap stays open. "
                               "Train and activate a backup on the Backup Resources page, or adjust leaves/weekly offs.")
