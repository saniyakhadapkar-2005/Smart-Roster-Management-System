import plotly.express as px
import streamlit as st

from frontend import ui
from services import reports as R


def render():
    y, m = ui.ym()
    ui.header("Reports", f"Operational reports for {ui.month_label()} - export to CSV, Excel or PDF", "📈")
    name = st.selectbox("Report", [*R.REPORTS, "Conflicts", "Coverage gaps"])
    with ui.session() as db, st.spinner("Building report..."):
        if name == "Conflicts":
            df = R.conflicts_df(db, y, m)
        elif name == "Coverage gaps":
            df = R.gaps_df(db, y, m)
        else:
            df = R.REPORTS[name](db, y, m)
    ui.table(df, height=460)
    slug = name.lower().replace(" ", "_")
    tag = f"rosteriq_{slug}_{y}-{m:02d}"
    c = st.columns(4)
    c[0].download_button("⬇️ CSV", R.to_csv_bytes(df), f"{tag}.csv", "text/csv", disabled=df.empty, width="stretch")
    c[1].download_button("⬇️ Excel", R.to_excel_bytes({name: df}), f"{tag}.xlsx",
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", disabled=df.empty, width="stretch")
    c[2].download_button("⬇️ PDF", R.to_pdf_bytes(name, df, ui.month_label()), f"{tag}.pdf", "application/pdf",
                         disabled=df.empty, width="stretch")
    if c[3].button("📦 Build full workbook", width="stretch"):
        with ui.session() as db:
            sheets = {k: f(db, y, m) for k, f in R.REPORTS.items()}
            sheets["Conflicts"], sheets["Coverage gaps"] = R.conflicts_df(db, y, m), R.gaps_df(db, y, m)
        st.session_state["wb"] = R.to_excel_bytes(sheets)
    if st.session_state.get("wb"):
        st.download_button("⬇️ Download full workbook (all reports)", st.session_state["wb"],
                           f"rosteriq_all_reports_{y}-{m:02d}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")
    if name in ("Brand-wise", "Process-wise coverage") and not df.empty and "Coverage %" in df:
        label = "Brand" if name == "Brand-wise" else "Process"
        fig = px.bar(df, x=label, y="Coverage %", color="Coverage %", color_continuous_scale=["#F472B6", "#8B5CF6", "#14B8A6"],
                     title="Coverage % (higher is better)")
        fig.update_layout(height=360, plot_bgcolor="white", margin=dict(t=44))
        st.plotly_chart(fig, width="stretch")
