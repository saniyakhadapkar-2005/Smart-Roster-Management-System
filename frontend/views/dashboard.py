import pandas as pd
import plotly.express as px
import streamlit as st

from frontend import ui
from services import reports


def _bar(data, title, color, horizontal=True, pct=False):
    if not data:
        ui.empty("No data for this chart yet.", "📊")
        return
    df = pd.DataFrame({"name": list(data), "value": list(data.values())}).sort_values("value")
    fig = px.bar(df, x="value", y="name", orientation="h", title=title, color_discrete_sequence=[color])
    fig.update_layout(height=340, margin=dict(l=0, r=10, t=44, b=0), yaxis_title=None,
                      xaxis_title="Coverage %" if pct else None, plot_bgcolor="white", paper_bgcolor="white")
    st.plotly_chart(fig, width="stretch")


def render():
    y, m = ui.ym()
    ui.header("Dashboard", f"Workforce overview for {ui.month_label()}", "📊")
    with ui.session() as db, st.spinner("Calculating coverage and conflicts..."):
        s = reports.dashboard_stats(db, y, m)
    t, per = s["totals"], s["period"]

    has = per["entries"] > 0
    st.markdown(f"Roster status for {ui.month_label()}: {ui.badge(per['status'])} &nbsp; **{per['entries']:,}** entries this month",
                unsafe_allow_html=True)
    c = st.columns(4)
    with c[0]: ui.card("Total employees", t["employees"], "👥", "indigo", "all employee records")
    with c[1]: ui.card("Active employees", t["active_employees"], "✅", "green", "can be scheduled / can log in")
    with c[2]: ui.card("Total brands", t["brands"], "🏷️", "purple", f"{t['active_brands']} active")
    with c[3]: ui.card("Total processes", t["processes"], "⚙️", "teal", f"{t['active_processes']} active")
    c = st.columns(4)
    with c[0]: ui.card("Total pods", t["pods"], "🧩", "blue", "operational pods")
    with c[1]: ui.card("Roster assignments", f"{t['roster_assignments_month']:,}", "🗓️", "indigo", ui.month_label())
    with c[2]: ui.card("Coverage", f"{t['coverage_pct']}%" if has else "-", "🎯", "green" if has and t["coverage_pct"] >= 95 else "amber", "required vs assigned staff")
    with c[3]: ui.card("Conflicts", t["conflicts"], "⚠️", "red" if t["conflicts"] else "green", "rule violations in roster")
    c = st.columns(4)
    with c[0]: ui.card("Coverage gaps", t["coverage_gaps"] if has else "-", "🕳️", "pink", "uncovered process-days")
    with c[1]: ui.card("Active backup employees", t["active_backups"], "🛡️", "teal", f"{t['backup_employees']} with any backup role")
    with c[2]: ui.card("Emergency reserves", t["emergency_reserves"], "🚨", "purple", f"{t['active_emergency_reserves']} active")
    with c[3]: ui.card("Roster entries (all months)", f"{t['roster_assignments_all']:,}", "📚", "blue", "stored in database")

    st.markdown("### Monthly roster summary")
    if not has:
        ui.empty(f"No roster generated for {ui.month_label()}.", "🗓️", "Open the Roster page and click <b>Generate roster</b>.")
        return
    a, b = st.columns(2)
    with a:
        _bar(s["by_brand"], "Assignments by brand", ui.PALETTE[0])
    with b:
        pod = pd.DataFrame({"pod": list(s["by_pod"]), "n": list(s["by_pod"].values())})
        fig = px.pie(pod, names="pod", values="n", hole=.55, title="Assignments by pod", color_discrete_sequence=ui.PALETTE)
        fig.update_layout(height=340, margin=dict(l=0, r=0, t=44, b=0))
        st.plotly_chart(fig, width="stretch")
    a, b = st.columns(2)
    with a:
        day = pd.DataFrame({"date": list(s["by_day"]), "assignments": list(s["by_day"].values())})
        fig = px.area(day, x="date", y="assignments", title="Daily staffing level", color_discrete_sequence=[ui.PALETTE[2]])
        fig.update_layout(height=340, margin=dict(l=0, r=10, t=44, b=0), plot_bgcolor="white")
        st.plotly_chart(fig, width="stretch")
    with b:
        _bar(s["coverage_by_brand"], "Coverage % by brand", ui.PALETTE[1], pct=True)
    a, b = st.columns(2)
    with a:
        _bar(s["gaps_by_brand"], "Coverage gaps by brand", ui.PALETTE[4])
    with b:
        if s["conflicts_by_type"]:
            _bar(s["conflicts_by_type"], "Conflicts by type", ui.PALETTE[5])
        else:
            st.success("No roster conflicts detected for this month.")
