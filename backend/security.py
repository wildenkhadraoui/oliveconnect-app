from datetime import datetime, timedelta, timezone
from hashlib import pbkdf2_hmac, sha256
import secrets
from . import config, database
from .basex_identity import BaseXIdentityStore

ROLES = {
    "farmer": "Agriculteur",
    "collection_manager": "Responsable de collecte",
    "team_lead": "Chef d'équipe de récolte",
    "logistics_manager": "Responsable logistique",
    "mill_manager": "Responsable du pressoir",
    "admin": "Administrateur",
}
ITERATIONS = 310_000
SESSION_HOURS = 12
DEMO_EMAIL = "demo-admin@oliveconnect.invalid"
DEMO_NAME = "Compte de démonstration"
_DEMO_CSRF = secrets.token_urlsafe(32)
_DEMO_USER = None


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso_now():
    return utc_now().isoformat()


def password_record(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()
    return digest, salt


def verify_password(password, digest, salt):
    candidate, _ = password_record(password, salt)
    return secrets.compare_digest(candidate, digest)


def token_digest(token):
    return sha256(token.encode("utf-8")).hexdigest()


def ensure_demo_user():
    global _DEMO_USER
    if not config.DEMO_MODE:
        return None
    if _DEMO_USER is not None:
        return dict(_DEMO_USER)
    if config.STORAGE_BACKEND == "basex":
        store = BaseXIdentityStore()
        row = store.user_by_email(DEMO_EMAIL)
        if row and (not row["active"] or row["role"] != "admin"):
            raise RuntimeError("Le compte démo réservé est inactif ou n'a pas le rôle administrateur.")
        if not row:
            digest, salt = password_record(secrets.token_urlsafe(48))
            row = store.create_user(name=DEMO_NAME, email=DEMO_EMAIL, password_hash=digest,
                                    salt=salt, role="admin")
        _DEMO_USER = {key: row[key] for key in ("id", "name", "email", "role", "active")}
        _DEMO_USER["csrf_token"] = _DEMO_CSRF
        return dict(_DEMO_USER)
    with database.connect() as db:
        row = db.execute(
            "SELECT id,name,email,role,active FROM users WHERE lower(email)=lower(?)",
            (DEMO_EMAIL,),
        ).fetchone()
        if row and (not row["active"] or row["role"] != "admin"):
            raise RuntimeError("The reserved local demo account is inactive or has the wrong role.")
        if not row:
            digest, salt = password_record(secrets.token_urlsafe(48))
            cur = db.execute(
                "INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?, 'admin')",
                (DEMO_NAME, DEMO_EMAIL, digest, salt),
            )
            row = db.execute(
                "SELECT id,name,email,role,active FROM users WHERE id=?",
                (cur.lastrowid,),
            ).fetchone()
        _DEMO_USER = {**dict(row), "csrf_token": _DEMO_CSRF}
    return dict(_DEMO_USER)


def issue_session(user_id):
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    expires = (utc_now() + timedelta(hours=SESSION_HOURS)).isoformat()
    if config.STORAGE_BACKEND == "basex":
        BaseXIdentityStore().create_session(token_digest(token), user_id, csrf, expires)
        return token, csrf, expires
    with database.connect() as db:
        db.execute("INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at) VALUES(?,?,?,?)",
                   (token_digest(token), user_id, csrf, expires))
    return token, csrf, expires


def resolve_session(token):
    if config.DEMO_MODE:
        return ensure_demo_user()
    if not token:
        return None
    if config.STORAGE_BACKEND == "basex":
        store = BaseXIdentityStore()
        row = store.session_with_user(token_digest(token))
        if not row or not row["active"]:
            return None
        if datetime.fromisoformat(row["expires_at"]) <= utc_now():
            store.delete_session(token_digest(token))
            return None
        return row
    with database.connect() as db:
        row = db.execute("""
            SELECT u.id,u.name,u.email,u.role,u.active,s.csrf_token,s.expires_at
            FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?
        """, (token_digest(token),)).fetchone()
        if not row or not row["active"]:
            return None
        if datetime.fromisoformat(row["expires_at"]) <= utc_now():
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(token),))
            return None
        return dict(row)


def revoke_session(token):
    if token:
        if config.STORAGE_BACKEND == "basex":
            BaseXIdentityStore().delete_session(token_digest(token))
            return
        with database.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(token),))


def require_user(user):
    if not user:
        raise PermissionError("Authentification requise.")


def require_role(user, *roles):
    require_user(user)
    if user["role"] not in roles:
        raise PermissionError("Votre profil ne permet pas cette action.")


def audit(actor_id, action, entity, entity_id=None, detail=""):
    if config.STORAGE_BACKEND == "basex":
        BaseXIdentityStore().log_audit(actor_id, action, entity, entity_id, detail)
        return
    with database.connect() as db:
        db.execute("INSERT INTO audit_log(actor_id,action,entity,entity_id,detail) VALUES(?,?,?,?,?)",
                   (actor_id, action, entity, entity_id, detail[:500]))
