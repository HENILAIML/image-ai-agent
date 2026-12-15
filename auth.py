"""User authentication (MongoDB/SQL local & admin/user roles + Google OAuth 2.0 + Bearer tokens)."""
from functools import wraps
import json
import os
import re
import secrets
import ssl
import threading
import time
import urllib.parse
import urllib.request

import certifi
from flask import g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

import config
import db

_auth_lock = threading.Lock()
_tokens: dict[str, str] = {}
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def get_secret_key() -> str:
    """Return a persistent Flask secret key from env or disk."""
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key
    key_path = config.SECRET_KEY_FILE
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():
        stored = key_path.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_hex(32)
    key_path.write_text(generated, encoding="utf-8")
    return generated


def ensure_seed_accounts() -> None:
    """Ensure .env configured admin and standard user accounts exist with proper roles."""
    now = int(time.time())
    admin_user = (os.environ.get("ADMIN_USERNAME", config.ADMIN_USERNAME) or "").strip()
    admin_pass = os.environ.get("ADMIN_PASSWORD", config.ADMIN_PASSWORD) or ""
    if admin_user and admin_pass:
        db.upsert_seed_user(
            username_key=admin_user.lower(),
            username=admin_user,
            password_hash=generate_password_hash(admin_pass),
            role="admin",
            created_at=now,
        )

    demo_user = (os.environ.get("USER_USERNAME", config.USER_USERNAME) or "").strip()
    demo_pass = os.environ.get("USER_PASSWORD", config.USER_PASSWORD) or ""
    if demo_user and demo_pass and demo_user.lower() != admin_user.lower():
        db.upsert_seed_user(
            username_key=demo_user.lower(),
            username=demo_user,
            password_hash=generate_password_hash(demo_pass),
            role="user",
            created_at=now,
        )


def _migrate_legacy_users_if_needed() -> None:
    """Import legacy users.json entries into DB once if no users exist yet."""
    path = config.USERS_FILE
    if not path.is_file():
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not raw:
            return
    except (ValueError, OSError):
        return

    if db.has_any_users():
        return
    for key, rec in raw.items():
        if not isinstance(rec, dict) or not rec.get("password_hash"):
            continue
        uname = (rec.get("username") or key).strip()
        ukey = uname.lower()
        if db.get_user_by_username(ukey) is None:
            db.create_user(
                username_key=ukey,
                username=uname,
                password_hash=rec["password_hash"],
                role="user",
                auth_provider="local",
                created_at=int(rec.get("created_at") or time.time()),
            )


def register_user(username: str, password: str) -> tuple[bool, str]:
    """Register a new standard user account. Returns (ok, error_message)."""
    username = (username or "").strip()
    if not _USERNAME_RE.match(username):
        return False, "Username must be 3-32 characters (letters, numbers, ., _, -)."
    if password is None or len(password) < 4:
        return False, "Password must be at least 4 characters."
    if len(password) > 128:
        return False, "Password is too long."

    _migrate_legacy_users_if_needed()
    key = username.lower()
    if db.get_user_by_username(key) is not None:
        return False, "That username is already taken."

    db.create_user(
        username_key=key,
        username=username,
        password_hash=generate_password_hash(password),
        role="user",
        auth_provider="local",
        created_at=int(time.time()),
    )
    return True, ""


def authenticate_user_info(username: str, password: str) -> dict | None:
    """Verify local credentials and return {'username', 'role'}, or None."""
    username = (username or "").strip()
    if not username or not password:
        return None
    _migrate_legacy_users_if_needed()
    user = db.get_user_by_username(username.lower())
    if user is None or not user.get("password_hash"):
        return None
    if not check_password_hash(user["password_hash"], password):
        return None
    return {"username": user["username"], "role": user.get("role", "user") or "user"}


def authenticate_user(username: str, password: str) -> str | None:
    """Verify local credentials and return canonical username, or None."""
    info = authenticate_user_info(username, password)
    return info["username"] if info else None


def get_user_role(username: str) -> str:
    """Look up the role ('admin' or 'user') for a username."""
    if not username:
        return "user"
    rec = db.get_user_by_username(username.strip().lower())
    if rec:
        return rec.get("role", "user") or "user"
    return "user"


# ---------------- GOOGLE OAUTH 2.0 ----------------

def google_is_configured() -> bool:
    """Return True when Google OAuth client credentials are configured."""
    return bool((config.GOOGLE_CLIENT_ID or "").strip() and (config.GOOGLE_CLIENT_SECRET or "").strip())


def resolve_google_redirect_uri(root_url: str) -> str:
    """Use explicit GOOGLE_REDIRECT_URI or derive callback URL from request host."""
    explicit = (config.GOOGLE_REDIRECT_URI or "").strip()
    if explicit:
        return explicit
    return root_url.rstrip("/") + "/auth/google/callback"


def build_google_auth_url(redirect_uri: str, state: str) -> str:
    """Build the Google OAuth 2.0 authorization URL."""
    params = urllib.parse.urlencode({
        "client_id": config.GOOGLE_CLIENT_ID.strip(),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    })
    return f"{GOOGLE_AUTH_URL}?{params}"


def fetch_google_userinfo(code: str, redirect_uri: str) -> dict:
    """Exchange OAuth authorization code for Google userinfo."""
    payload = urllib.parse.urlencode({
        "code": code,
        "client_id": config.GOOGLE_CLIENT_ID.strip(),
        "client_secret": config.GOOGLE_CLIENT_SECRET.strip(),
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode("utf-8")

    ssl_ctx = ssl.create_default_context(cafile=certifi.where())

    token_req = urllib.request.Request(
        GOOGLE_TOKEN_URL,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(token_req, timeout=15, context=ssl_ctx) as resp:
        token_data = json.loads(resp.read().decode("utf-8"))

    access_token = token_data.get("access_token")
    if not access_token:
        raise ValueError("Google did not return an access token.")

    info_req = urllib.request.Request(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        method="GET",
    )
    with urllib.request.urlopen(info_req, timeout=15, context=ssl_ctx) as resp:
        info = json.loads(resp.read().decode("utf-8"))

    if not info.get("sub") or not info.get("email"):
        raise ValueError("Google account did not provide an email identity.")
    if info.get("email_verified") is False:
        raise ValueError("Google email address is not verified.")
    return info


def get_or_create_google_user(userinfo: dict) -> str:
    """Find or create a user record for a verified Google OAuth identity."""
    sub = str(userinfo["sub"]).strip()
    email = str(userinfo["email"]).strip().lower()
    raw_name = str(userinfo.get("name") or email.split("@")[0]).strip()
    clean_base = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_name).strip("._-") or "google_user"
    clean_base = clean_base[:24]
    if len(clean_base) < 3:
        clean_base = (clean_base + "_user")[:12]

    user = db.get_user_by_google_sub(sub)
    if user is not None:
        return user["username"]

    by_email = db.get_user_by_email(email)
    if by_email is not None:
        db.link_google_sub(by_email["username_key"], sub)
        return by_email["username"]

    candidate = clean_base
    suffix = 2
    while db.get_user_by_username(candidate.lower()) is not None:
        candidate = f"{clean_base[:20]}_{suffix}"
        suffix += 1

    db.create_user(
        username_key=candidate.lower(),
        username=candidate,
        password_hash=None,
        email=email,
        role="user",
        auth_provider="google",
        google_sub=sub,
        created_at=int(time.time()),
    )
    return candidate


# ---------------- SESSION / BEARER ----------------

def issue_token(username: str) -> str:
    """Create and store a bearer token for the user."""
    token = secrets.token_urlsafe(32)
    with _auth_lock:
        _tokens[token] = username
    return token


def revoke_token(token: str | None) -> None:
    """Invalidate a bearer token if present."""
    if not token:
        return
    with _auth_lock:
        _tokens.pop(token, None)


def _extract_bearer_token() -> str | None:
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        return header[7:].strip() or None
    return None


def get_current_user() -> str | None:
    """Return the authenticated username from session cookie or Bearer token."""
    user = session.get("username")
    if user:
        return user
    token = _extract_bearer_token()
    if token:
        with _auth_lock:
            return _tokens.get(token)
    return None


def login_required(fn):
    """Require an authenticated user for API routes."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        g.current_user = user
        g.current_role = get_user_role(user)
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    """Require an authenticated administrator for admin/RAG upload routes."""
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if getattr(g, "current_role", "user") != "admin":
            return jsonify({"error": "Administrator permissions required."}), 403
        return fn(*args, **kwargs)
    return wrapper
