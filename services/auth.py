"""Authentication, the two roles (Admin / Employee) and actor-based authorisation.

* Admin    : only the usernames in AUTHORIZED_ADMIN_HASHES can ever log in as Admin (password hashes only - no plaintext).
* Employee : signs in with their own NAME, matched against an existing ACTIVE employee record. The session is linked to the
             real employee id and can never receive Admin rights.
* Every service function that changes or exposes data checks the *current actor* (set by the UI / API per request), so
  permissions are enforced in the backend even if a page or endpoint were reached directly.
  Code that runs with no actor (scripts, tests, start-up migration) is treated as trusted system code.
"""
import base64
import contextvars
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from functools import wraps

from database.models import Employee, User
from services.common import PermissionDenied, ROLES, ServiceError, Unauthorized

SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)  # set SECRET_KEY in .env for stable API tokens
TOKEN_TTL = int(os.getenv("TOKEN_TTL_SECONDS", "28800"))
RANK = {r: i for i, r in enumerate(ROLES)}

# The ONLY accounts allowed to log in as Admin. Stored as PBKDF2 hashes (never plaintext).
AUTHORIZED_ADMIN_HASHES = {
    "sani": "pbkdf2$6c858b7dbbf0f8d10c4dc97752b20e4f$d1849a3bf25e191afbbaceab0b9890e590c21d3799412d6f99afca1a7627ee86",
    "yatin": "pbkdf2$52d9f2139789ccb94bcafda8ee97f6aa$e2d40258c144c201c5b13d6bb756073c61c149008d21bf5ac3e4af01ed5da6cf",
}

_DUMMY_HASH = AUTHORIZED_ADMIN_HASHES["sani"]


# ---------------- password hashing ----------------
def hash_password(password):
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(password, stored):
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return hmac.compare_digest(dk.hex(), digest)


# ---------------- admin provisioning (idempotent) ----------------
def ensure_authorized_admins(db):
    """Make sure the two authorised admin accounts exist, are active, are admins and have the right password.

    Safe to run on every start-up: no duplicates, nothing deleted. Any other account is deactivated (kept for history)
    because only the authorised usernames may be Admin.
    """
    changes = {"created": [], "updated": [], "deactivated": []}
    for username, pw_hash in AUTHORIZED_ADMIN_HASHES.items():
        rows = db.query(User).filter(User.username.ilike(username)).order_by(User.id).all()
        if not rows:
            db.add(User(username=username, password_hash=pw_hash, role="admin", is_active=True))
            changes["created"].append(username)
            continue
        u = rows[0]
        changed = False
        if u.username != username:
            u.username, changed = username, True
        if u.role != "admin":
            u.role, changed = "admin", True
        if not u.is_active:
            u.is_active, changed = True, True
        if u.password_hash != pw_hash:      # reconcile password; identical hash => no write on later start-ups
            u.password_hash, changed = pw_hash, True
        for dup in rows[1:]:               # defensive: never keep duplicate usernames active
            if dup.is_active:
                dup.is_active, changed = False, True
        if changed:
            changes["updated"].append(username)
    for u in db.query(User).filter(User.is_active == True).all():  # noqa: E712
        if u.username.lower() not in AUTHORIZED_ADMIN_HASHES:
            u.is_active = False
            changes["deactivated"].append(u.username)
    db.commit()
    return changes


def admins_in_sync(db):
    users = db.query(User).all()
    for name, h in AUTHORIZED_ADMIN_HASHES.items():
        mine = [u for u in users if u.username.lower() == name]
        if len(mine) != 1 or mine[0].username != name or not mine[0].is_active or mine[0].role != "admin" or mine[0].password_hash != h:
            return False
    return not [u for u in users if u.is_active and u.username.lower() not in AUTHORIZED_ADMIN_HASHES]


def list_admins(db):
    return [{"username": u.username, "role": u.role, "is_active": u.is_active}
            for u in db.query(User).order_by(User.id).all()]


# ---------------- login ----------------
def _norm(name):
    return re.sub(r"\s+", " ", (name or "").strip()).casefold()


def actor_for_admin(user):
    return {"role": "admin", "username": user.username, "employee_id": None}


def authenticate_admin(db, username, password):
    uname = (username or "").strip().lower()
    u = db.query(User).filter(User.username.ilike(uname)).first() if uname in AUTHORIZED_ADMIN_HASHES else None
    if u is None or not u.is_active or u.role != "admin":
        verify_password(password or "", _DUMMY_HASH)        # keep timing similar for unknown users
        raise Unauthorized("Invalid username or password.")
    if not verify_password(password or "", u.password_hash):
        raise Unauthorized("Invalid username or password.")
    return actor_for_admin(u)


def authenticate_employee(db, name, email=None):
    """Employee login by name. Ambiguous names must also supply the registered email."""
    n = _norm(name)
    if not n:
        raise Unauthorized("Please enter your name.")
    matches = [e for e in db.query(Employee).all() if _norm(e.name) == n]
    if not matches:
        raise Unauthorized("No employee with this name was found. Check the spelling or contact an administrator.")
    if len(matches) > 1:
        if not (email or "").strip():
            raise Unauthorized("More than one employee has this name. Please also enter your registered email.",
                               details=[{"needs_email": True}])
        matches = [e for e in matches if (e.email or "").strip().lower() == email.strip().lower()]
        if len(matches) != 1:
            raise Unauthorized("The name and email do not match an employee record.", details=[{"needs_email": True}])
    emp = matches[0]
    if not emp.is_active:
        raise Unauthorized("This employee account is inactive. Please contact an administrator.")
    return {"role": "employee", "username": emp.name, "employee_id": emp.id}


def login(db, role, username, password=None, email=None):
    """Validate the chosen role against the real account. The dropdown alone never grants anything."""
    role = (role or "").strip().lower()
    if role == "admin":
        return authenticate_admin(db, username, password)
    if role == "employee":
        return authenticate_employee(db, username, email)
    raise Unauthorized("Choose a role: Admin or Employee.")


# ---------------- tokens (API) ----------------
def make_token(actor):
    body = base64.urlsafe_b64encode(json.dumps(
        {"u": actor["username"], "r": actor["role"], "e": actor.get("employee_id"),
         "exp": int(time.time()) + TOKEN_TTL}).encode()).decode()
    sig = hmac.new(SECRET_KEY.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def read_token(token):
    try:
        body, sig = token.rsplit(".", 1)
        good = hmac.new(SECRET_KEY.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
        if data["exp"] <= time.time() or data["r"] not in ROLES:
            return None
        return {"role": data["r"], "username": data["u"], "employee_id": data.get("e")}
    except Exception:
        return None


def role_allows(role, needed):
    return RANK.get(role, -1) >= RANK[needed]


# ---------------- current actor & guards ----------------
ANONYMOUS = {"role": "anonymous", "username": "anonymous", "employee_id": None}
_ACTOR = contextvars.ContextVar("rosteriq_actor", default=None)


def set_actor(actor):
    """Called once per UI run / API request. None = trusted internal code."""
    return _ACTOR.set(actor)


def get_actor():
    return _ACTOR.get()


@contextmanager
def acting_as(actor):
    token = _ACTOR.set(actor)
    try:
        yield
    finally:
        _ACTOR.reset(token)


def actor_name(default="system"):
    a = get_actor()
    return a["username"] if a else default


def check_admin():
    a = get_actor()
    if a is not None and a.get("role") != "admin":
        raise PermissionDenied("This action is restricted to administrators.")


def require_admin(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        check_admin()
        return fn(*args, **kwargs)
    return wrapper


def check_self_or_admin(employee_id):
    a = get_actor()
    if a is None or a.get("role") == "admin":
        return
    if a.get("role") == "employee" and a.get("employee_id") == employee_id:
        return
    raise PermissionDenied("You can only access your own records.")


def require_employee():
    """For self-service functions: returns the employee id of the logged-in employee."""
    a = get_actor()
    if a is None or a.get("role") != "employee" or not a.get("employee_id"):
        raise PermissionDenied("This page is only available to a logged-in employee.")
    return a["employee_id"]
