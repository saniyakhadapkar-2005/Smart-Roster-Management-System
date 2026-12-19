"""Shared Streamlit helpers: theme/CSS, cards, session, action runner, role checks."""
import os
from contextlib import contextmanager
from datetime import date

import pandas as pd
import streamlit as st

from database.db import SessionLocal
from database.models import RosterPeriod
from services.common import ServiceError

AUTH_ENABLED = os.getenv("AUTH_ENABLED", "true").lower() in ("1", "true", "yes")
PALETTE = ["#4F46E5", "#8B5CF6", "#14B8A6", "#3B82F6", "#EC4899", "#F59E0B", "#10B981", "#6366F1"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]

CSS = """
<style>
html, body, [class*="css"] { font-family: 'Inter','Segoe UI',system-ui,sans-serif; }
.stApp { background:#FFFFFF; }
.block-container { padding-top:1.4rem; max-width:1500px; }
section[data-testid="stSidebar"] { background:#FAFAFF; border-right:1px solid #E6E8F5; }
h1,h2,h3 { color:#1F2544; letter-spacing:-.01em; }
.rq-brand { font-size:1.55rem; font-weight:800; background:linear-gradient(90deg,#4F46E5,#8B5CF6,#14B8A6);
  -webkit-background-clip:text; -webkit-text-fill-color:transparent; margin:0; }
.rq-tag { color:#6B7099; font-size:.74rem; margin:0 0 .6rem 0; }
.rq-header { display:flex; align-items:center; gap:14px; margin-bottom:.4rem; }
.rq-header .ico { width:46px; height:46px; border-radius:14px; display:flex; align-items:center;
  justify-content:center; font-size:1.5rem; background:linear-gradient(135deg,#EEF0FF,#E6FBF7); }
.rq-header h1 { margin:0; font-size:1.7rem; }
.rq-header p { margin:0; color:#6B7099; font-size:.92rem; }
.rq-card { border-radius:18px; padding:18px 20px; color:#fff; min-height:112px; position:relative;
  box-shadow:0 8px 22px rgba(79,70,229,.14); margin-bottom:.6rem; overflow:hidden; }
.rq-card .l { font-size:.82rem; opacity:.92; font-weight:500; }
.rq-card .v { font-size:2.05rem; font-weight:800; line-height:1.15; margin-top:2px; }
.rq-card .s { font-size:.75rem; opacity:.85; margin-top:2px; }
.rq-card .i { position:absolute; right:16px; top:12px; font-size:1.7rem; opacity:.35; }
.c-indigo{background:linear-gradient(135deg,#4F46E5,#6366F1);} .c-purple{background:linear-gradient(135deg,#7C3AED,#A78BFA);}
.c-teal{background:linear-gradient(135deg,#0D9488,#2DD4BF);} .c-blue{background:linear-gradient(135deg,#2563EB,#60A5FA);}
.c-pink{background:linear-gradient(135deg,#DB2777,#F472B6);} .c-amber{background:linear-gradient(135deg,#D97706,#FBBF24);}
.c-green{background:linear-gradient(135deg,#059669,#34D399);} .c-red{background:linear-gradient(135deg,#DC2626,#F87171);}
.rq-badge { display:inline-block; padding:3px 12px; border-radius:999px; font-size:.78rem; font-weight:600; }
.b-draft{background:#FEF3C7;color:#92400E;} .b-pub{background:#D1FAE5;color:#065F46;} .b-none{background:#E5E7EB;color:#374151;}
.rq-empty { text-align:center; padding:38px 10px; border:2px dashed #D6DAF0; border-radius:18px; color:#6B7099;
  background:#FAFAFF; }
.rq-empty .e { font-size:2.2rem; }
div[data-testid="stMetric"] { background:#F5F7FF; border:1px solid #E6E8F5; border-radius:14px; padding:10px 14px; }
.stTabs [data-baseweb="tab-list"] { gap:6px; }
.stTabs [data-baseweb="tab"] { border-radius:10px 10px 0 0; padding:8px 16px; }
button[kind="primary"] { border-radius:10px; font-weight:600; }
button[kind="secondary"] { border-radius:10px; }
div[data-testid="stDataFrame"] { border:1px solid #E6E8F5; border-radius:12px; overflow:hidden; }
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


@contextmanager
def session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------- identity / roles ----------
def user():
    return st.session_state.get("user") or {"username": "anonymous", "role": "admin"}


def username():
    return user()["username"]


def is_admin():
    return user()["role"] == "admin"


def can_write():          # only two roles exist; every change is an Admin action
    return is_admin()


def can_admin():
    return is_admin()


def need_write_notice():
    if not can_write():
        st.info("This action is available to administrators only.")
        return True
    return False


# ---------- layout ----------
def header(title, subtitle="", icon="📅"):
    st.markdown(f'<div class="rq-header"><div class="ico">{icon}</div><div><h1>{title}</h1>'
                f'<p>{subtitle}</p></div></div>', unsafe_allow_html=True)
    flash()


def card(label, value, icon="", color="indigo", sub=""):
    st.markdown(f'<div class="rq-card c-{color}"><div class="i">{icon}</div><div class="l">{label}</div>'
                f'<div class="v">{value}</div><div class="s">{sub}</div></div>', unsafe_allow_html=True)


def badge(status):
    cls = {"Published": "b-pub", "Draft": "b-draft"}.get(status, "b-none")
    return f'<span class="rq-badge {cls}">{status}</span>'


def empty(message, icon="🗂️", hint=""):
    st.markdown(f'<div class="rq-empty"><div class="e">{icon}</div><b>{message}</b><br>{hint}</div>',
                unsafe_allow_html=True)


def table(df, height=None, **kw):
    if df is None or len(df) == 0:
        empty("Nothing to show here yet.", "📭")
        return
    st.dataframe(df, hide_index=kw.pop("hide_index", True), width="stretch",
                 height=height or st.session_state.get("pref_height", 420), **kw)


# ---------- feedback ----------
def flash():
    msg = st.session_state.pop("flash", None)
    if msg:
        kind, text = msg
        {"success": st.success, "warning": st.warning, "error": st.error}[kind](text)


def act(fn, *args, ok=None, rerun=True, **kwargs):
    """Run a service call; show a clear message for business-rule errors."""
    try:
        with st.spinner("Working..."):
            res = fn(*args, **kwargs)
    except ServiceError as exc:
        st.error(exc.message)
        for d in exc.details:
            if isinstance(d, dict):
                st.warning(f"**{d.get('type', 'Issue')}** - {d.get('reason') or d}")
            else:
                st.warning(str(d))
        return None
    except Exception as exc:  # unexpected - never show a stack trace to users
        st.error(f"Unexpected error: {exc}")
        return None
    msg = ok or (res.get("message") if isinstance(res, dict) else None) or "Done."
    st.session_state["flash"] = ("warning" if "Warning" in msg else "success", msg)
    if rerun:
        st.rerun()
    return res if res is not None else True


# ---------- month selection ----------
def default_month():
    with session() as db:
        p = db.query(RosterPeriod).order_by(RosterPeriod.year.desc(), RosterPeriod.month.desc()).first()
    return (p.year, p.month) if p else (date.today().year, date.today().month)


def sidebar_month():
    if "sel_year" not in st.session_state:
        st.session_state["sel_year"], st.session_state["sel_month"] = default_month()
    st.sidebar.markdown("**Roster month**")
    c1, c2 = st.sidebar.columns([3, 2])
    c1.selectbox("Month", range(1, 13), format_func=lambda m: MONTHS[m - 1], key="sel_month",
                 label_visibility="collapsed")
    c2.number_input("Year", 2020, 2100, key="sel_year", label_visibility="collapsed")
    return st.session_state["sel_year"], st.session_state["sel_month"]


def ym():
    return st.session_state["sel_year"], st.session_state["sel_month"]


def month_label():
    y, m = ym()
    return f"{MONTHS[m - 1]} {y}"


def opts(rows, label_key="name"):
    """[{'id':1,'name':'x'}] -> ({1:'x'}) for selectboxes"""
    return {r["id"]: r[label_key] for r in rows}
