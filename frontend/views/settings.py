import pandas as pd
import streamlit as st
from sqlalchemy import text

from database.db import DATABASE_URL, db_file_path, engine
from database.migrate import snapshot_db
from frontend import ui
from services import auth, crud

HELP = {
    "max_consecutive_days": "Mandatory rest: an employee may not work more than this many days in a row (1-13).",
    "use_backups_in_generation": "Allow the generator to use Active backup employees when primaries are unavailable.",
    "use_emergency_reserve": "Allow emergency reserves as the very last resort.",
    "allow_publish_with_gaps": "Allow publishing a roster that still has unresolved coverage gaps.",
}


def render():
    ui.header("Settings", "Application information, scheduling rules, preferences and database", "⚙️")
    t1, t2, t3, t4, t5 = st.tabs(["ℹ️ Application", "🧮 Scheduling", "🎛️ Preferences", "🗄️ Database", "🔐 Administrators"])
    with t1:
        st.markdown("### RosterIQ\n**Smart Workforce & Roster Management System**\n\n*Intelligent Workforce Planning. Conflict-Free Scheduling.*")
        c = st.columns(3)
        c[0].metric("Version", "1.0.0")
        c[1].metric("Signed in as", ui.username())
        c[2].metric("Role", ui.user()["role"])
        st.caption("Stack: Streamlit · FastAPI · SQLAlchemy · SQLite · Plotly · pandas")
    with t2:
        with ui.session() as db:
            cfg = crud.get_settings(db)
        if not ui.can_admin():
            st.info("Only admins can change scheduling configuration.")
            st.json(cfg)
        else:
            with st.form("cfg"):
                new = {}
                for k, v in cfg.items():
                    if v in ("true", "false"):
                        new[k] = st.toggle(k.replace("_", " ").capitalize(), v == "true", help=HELP.get(k))
                    else:
                        new[k] = st.number_input(k.replace("_", " ").capitalize(), 1, 13, int(v), help=HELP.get(k))
                if st.form_submit_button("Save scheduling configuration", type="primary"):
                    with ui.session() as db:
                        ui.act(crud.update_settings, db, new, ok="Scheduling configuration saved.")
    with t3:
        h = st.slider("Table height (pixels)", 240, 800, st.session_state.get("pref_height", 420), 20)
        st.session_state["pref_height"] = h
        st.caption("Preferences apply to this browser session. The roster month is chosen in the sidebar.")
    with t4:
        path = db_file_path()
        st.markdown(f"**Database URL:** `{DATABASE_URL.split('@')[-1]}`")
        if path and path.exists():
            st.markdown(f"**File:** `{path.name}` · {path.stat().st_size / 1024:,.0f} KB")
        with engine.connect() as con:
            names = [r[0] for r in con.execute(text("select name from sqlite_master where type='table' order by 1"))]
            counts = [{"Table": n, "Rows": con.execute(text(f'select count(*) from "{n}"')).scalar()} for n in names]
        ui.table(pd.DataFrame(counts), height=360)
        if ui.can_write() and st.button("Create database backup now"):
            p = snapshot_db("manual")
            st.success(f"Backup created: {p.name}" if p else "Backups are only supported for SQLite.")
        if path:
            folder = path.parent / "backups"
            if folder.exists():
                st.caption("Backups: " + ", ".join(sorted(f.name for f in folder.glob("*.db"))[-5:]))
    with t5:
        st.markdown("Only these accounts may sign in as **Admin**. Employees sign in with their own name and cannot become Admin.")
        with ui.session() as db:
            ui.table(pd.DataFrame(auth.list_admins(db)).rename(columns=str.title), height=160)
        st.caption("Passwords are stored as salted PBKDF2 hashes and are never shown.")
