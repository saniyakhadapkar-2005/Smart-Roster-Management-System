"""RosterIQ - Smart Workforce & Roster Management System (Streamlit entry point).

Run from the project root:   streamlit run frontend/app.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="RosterIQ", page_icon="📅", layout="wide", initial_sidebar_state="expanded")

from database.migrate import migrate  # noqa: E402
from frontend import ui  # noqa: E402
from frontend.views import (  # noqa: E402
    availability, backups, brands, conflicts, dashboard, employees, me, pods, reports, roster, settings,
)
from services import auth  # noqa: E402
from services.common import PermissionDenied, ServiceError  # noqa: E402


@st.cache_resource(show_spinner="Preparing database...")
def _init_db():
    return migrate()


def login_screen():
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        st.markdown('<div style="height:2.2rem"></div><p class="rq-brand" style="font-size:2.4rem;text-align:center;line-height:1.25">RosterIQ</p>'
                    '<p class="rq-tag" style="text-align:center">Intelligent Workforce Planning. '
                    'Conflict-Free Scheduling.</p>', unsafe_allow_html=True)
        role = st.selectbox("Role", ["Admin", "Employee"], key="login_role")
        if role == "Employee":
            st.caption("Employees sign in with their name exactly as it appears in the employee list. No password is needed.")
        with st.form("login_form"):
            u = st.text_input("Username" if role == "Admin" else "Your name", key=f"login_user_{role}")
            p = st.text_input("Password", type="password", key=f"login_pw_{role}", disabled=(role == "Employee"),
                              placeholder="Not required for Employee" if role == "Employee" else "")
            email = ""
            if role == "Employee" and st.session_state.get("need_email"):
                st.warning("More than one employee has this name. Enter your registered email to continue.")
                email = st.text_input("Registered email", key="login_email")
            go = st.form_submit_button("Login", type="primary", width="stretch")
        if go:
            with ui.session() as db:
                try:
                    actor = auth.login(db, role, u, p, email)
                except ServiceError as exc:
                    st.session_state["need_email"] = any(d.get("needs_email") for d in exc.details if isinstance(d, dict))
                    if st.session_state["need_email"] and not email:
                        st.rerun()
                    st.error(exc.message)
                    return
            st.session_state.pop("need_email", None)
            st.session_state["user"] = actor
            st.rerun()


_init_db()
ui.inject_css()

user = st.session_state.get("user")
if ui.AUTH_ENABLED and not user:
    auth.set_actor(auth.ANONYMOUS)
    login_screen()
    st.stop()
# register who is acting on EVERY run: the service layer enforces permissions from this, not only the visible pages
auth.set_actor(user if ui.AUTH_ENABLED else {"role": "admin", "username": "anonymous", "employee_id": None})

st.sidebar.markdown('<p class="rq-brand">RosterIQ</p><p class="rq-tag">Intelligent Workforce Planning.<br>'
                    'Conflict-Free Scheduling.</p>', unsafe_allow_html=True)
ui.sidebar_month()

if ui.is_admin():
    pages = [
        st.Page(dashboard.render, title="Dashboard", icon=":material/dashboard:", url_path="dashboard", default=True),
        st.Page(employees.render, title="Employees", icon=":material/groups:", url_path="employees"),
        st.Page(brands.render, title="Brands & Processes", icon=":material/storefront:", url_path="brands"),
        st.Page(pods.render, title="Pods", icon=":material/hub:", url_path="pods"),
        st.Page(availability.render, title="Availability & Leave", icon=":material/event_available:", url_path="availability"),
        st.Page(backups.render, title="Backup Resources", icon=":material/shield_person:", url_path="backups"),
        st.Page(roster.render, title="Roster", icon=":material/calendar_month:", url_path="roster"),
        st.Page(conflicts.render, title="Conflicts & Coverage", icon=":material/rule:", url_path="conflicts"),
        st.Page(reports.render, title="Reports", icon=":material/analytics:", url_path="reports"),
        st.Page(settings.render, title="Settings", icon=":material/settings:", url_path="settings"),
    ]
else:   # Employee: only their own pages exist in the navigation
    pages = [
        st.Page(me.profile, title="My Profile", icon=":material/person:", url_path="my-profile", default=True),
        st.Page(me.roster, title="My Roster", icon=":material/calendar_month:", url_path="my-roster"),
        st.Page(me.leave, title="My Leave", icon=":material/event_busy:", url_path="my-leave"),
    ]
nav = st.navigation(pages)

with st.sidebar:
    st.divider()
    u = ui.user()
    st.caption(f"Signed in as **{u['username']}** ({u['role'].capitalize()})")
    if ui.AUTH_ENABLED and st.button("Sign out", icon=":material/logout:", width="stretch"):
        for k in ("user", "need_email", "wb"):
            st.session_state.pop(k, None)
        st.rerun()

try:
    nav.run()
except PermissionDenied as exc:
    st.error(f"Access denied: {exc.message}")
